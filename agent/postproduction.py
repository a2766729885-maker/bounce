"""Local overlays and sound cues. Timeline times are in output seconds."""

import math

from project import AUDIO, Image, VIDEO, picture, src
from PIL import ImageColor, ImageDraw

RATE = 48000


def number(value, low, high):
    value = float(value)
    if not low <= value <= high:
        raise ValueError(f"数值应在 {low:g} 至 {high:g} 之间")
    return value


def span(item, duration):
    start = number(item.get("start", 0), 0, duration)
    end = number(item.get("end", duration), start, duration)
    if start == end:
        raise ValueError("结束时间必须晚于开始时间")
    return start, end


def sprite(root, layer, font):
    """Rasterize only local validated images, plain text or simple geometry."""
    if sum(k in layer for k in ("file", "text", "shape")) > 1:
        raise ValueError("一个图层只能选 file、text 或 shape 中的一种")
    if "file" in layer:
        pic = picture(src(root, layer["file"]))
        w = int(number(layer.get("width", pic.width), 1, 4096))
        h = int(number(max(1, round(pic.height * w / pic.width)), 1, 4096))
        return pic.resize((w, h), Image.Resampling.LANCZOS)
    color = ImageColor.getcolor(layer.get("color", "#FFFFFF"), "RGBA")
    if "text" in layer:
        text = str(layer["text"])
        if not text.strip() or len(text) > 600:
            raise ValueError("文字图层需包含 1 至 600 字")
        face = font(int(layer.get("size", 48)), bool(layer.get("bold", True)))
        a, b, r, d = ImageDraw.Draw(Image.new("L", (1, 1))).multiline_textbbox(
            (0, 0), text, font=face
        )
        pic = Image.new("RGBA", (int(number(r-a, 1, 4096)), int(number(d-b, 1, 4096))))
        ImageDraw.Draw(pic).multiline_text((-a, -b), text, font=face, fill=color)
        return pic
    w, h = (int(number(layer[k], 1, 4096)) for k in ("width", "height"))
    if layer.get("shape", "rect") == "rect":
        return Image.new("RGBA", (w, h), color)
    if layer["shape"] != "ellipse":
        raise ValueError("图形仅支持 rect、ellipse")
    pic = Image.new("RGBA", (w, h))
    ImageDraw.Draw(pic).ellipse((0, 0, w-1, h-1), fill=color)
    return pic


def interpolate(points, t):
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t < t1:
            return v0 + (v1-v0) * (t-t0) / (t1-t0)
    return points[-1][1]


def poses(layer, pic, frames, fps, width, height):
    start, end = span(layer, frames / fps)
    limits = {"x": (-8192, 8192), "y": (-8192, 8192),
              "scale": (0, min(8, 4096 / max(pic.size))), "opacity": (0, 1)}
    tracks = {k: [(start, number(layer.get(k, 0 if k in ("x", "y") else 1), *bounds))]
              for k, bounds in limits.items()}
    keys = layer.get("keyframes", [])
    if not isinstance(keys, list) or len(keys) > 64:
        raise ValueError("每层 keyframes 应是至多 64 项的数组")
    previous = -1
    for key in keys:
        if not isinstance(key, dict) or len(key) < 2 or "t" not in key or set(key) - {"t", *tracks}:
            raise ValueError("关键帧需要绝对秒 t 及 x、y、scale、opacity 中的变化项")
        t = number(key["t"], start, end)
        if t <= previous:
            raise ValueError("图层关键帧需按时间递增")
        previous = t
        for prop in tracks:
            if prop in key:
                value = number(key[prop], *limits[prop])
                if t == start:
                    tracks[prop].clear()
                tracks[prop].append((t, value))
    result = {}
    for i in range(math.ceil(start*fps-1e-9), math.ceil(end*fps-1e-9)):
        x, y, scale, opacity = (interpolate(points, i/fps) for points in tracks.values())
        x, y = round(x), round(y)
        w, h = round(pic.width * scale), round(pic.height * scale)
        alpha = round(opacity * 255)
        if w and h and alpha and x < width and y < height and x+w > 0 and y+h > 0:
            result[i] = (x, y, w, h, alpha)
    if not result:
        raise ValueError("图层在成片中没有可见帧，请检查位置、透明度与起止时间")
    return result


def overlay(root, layers, font, frames, fps, width, height):
    """Stream one cropped RGBA plane, independent of the number of layers."""
    items = []
    pixels = animated = 0
    left, top, right, bottom = width, height, 0, 0
    for layer in layers:
        pic = sprite(root, layer, font)
        pixels += pic.width * pic.height
        if pixels > 32_000_000:
            raise ValueError("图层总面积超过 3200 万像素，请先缩小素材")
        track = poses(layer, pic, frames, fps, width, height)
        animated += len(set(track.values())) > 1
        items.append((pic, track))
        for x, y, w, h, _ in track.values():
            left, top = min(left, x), min(top, y)
            right, bottom = max(right, x+w), max(bottom, y+h)
    # Chroma-subsampled output needs an even origin. Cache still spans.
    x0, y0 = max(left, 0) & ~1, max(top, 0) & ~1
    w0, h0 = min(width, right+1) & ~1, min(height, bottom+1) & ~1
    size = (w0-x0, h0-y0)

    def stream():
        previous = None
        for i in range(frames):
            current = [track.get(i) for _, track in items]
            if previous != current:
                canvas = Image.new("RGBA", size)
                for (pic, _), pose in zip(items, current):
                    if not pose:
                        continue
                    x, y, w, h, a = pose
                    image = pic if pic.size == (w, h) else pic.resize((w, h), Image.Resampling.LANCZOS)
                    if a < 255:
                        if image is pic:
                            image = pic.copy()
                        image.putalpha(image.getchannel("A").point(lambda v: v * a / 255))
                    canvas.alpha_composite(image, (x-x0, y-y0))
                data = canvas.tobytes()
                previous = current
            yield data

    args = ["-f", "rawvideo", "-pix_fmt", "rgba", "-video_size", f"{size[0]}x{size[1]}",
            "-framerate", fps, "-i", "pipe:0"]
    filters = f"[0:v]setpts=N/({fps}*TB)[base];[base][1:v]overlay={x0}:{y0}:eof_action=pass[v]"
    return args, filters, stream(), animated


def pcm(path):
    return ["-f", "s16le", "-ar", RATE, "-ac", 2, "-i", path]


def mix(root, audio, soundtrack, has_sound, duration, ff):
    """Use fixed sample offsets. Original-only gain never mutes added cues."""
    inputs = pcm(soundtrack)
    filters, gains, intervals = [], [], []
    count = 1
    for item in audio:
        if sum(k in item for k in ("file", "tone", "source")) != 1:
            raise ValueError("音轨需指定 file、tone 或 source=original 其中一项")
        begin, end = span(item, duration)
        at, stop = round(begin * RATE), round(end * RATE)
        n = stop - at
        if n <= 0:
            raise ValueError("音轨区间短于一个采样点")
        gain = number(item.get("gain", 1), 0, 8)
        if "source" in item:
            if item["source"] != "original" or not has_sound:
                raise ValueError("source 仅支持 original，且需要原音轨")
            if any(a < stop and at < b for a, b in intervals):
                raise ValueError("原声音量区间不可重叠")
            intervals.append((at, stop))
            gains.append(f"*if(between(n,{at},{stop-1}),{gain},1)")
            continue
        if "file" in item:
            path = src(root, item["file"], AUDIO | VIDEO)
            offset = number(item.get("offset", 0), 0, 36000)
            # A seek past EOF can otherwise yield a successful mix with a missing cue.
            # Measure the actual trimmed samples so a short effect fades at its own end.
            part = soundtrack.with_name(f"cue-{count}.pcm")
            ff("-ss", offset, "-protocol_whitelist", "file", "-format_whitelist",
               "mov,matroska,webm,wav,mp3", "-threads", "2", "-i", path,
               "-map", "0:a:0", "-vn", "-t", f"{n/RATE:.9f}",
               "-ar", RATE, "-ac", 2, "-f", "s16le", part)
            n = min(n, part.stat().st_size // 4)
            if not n:
                raise ValueError("音频片段为空，请检查文件与 offset 起点")
            inputs += pcm(part)
        else:
            hz = number(item["tone"], 20, 20000)
            inputs += ["-f", "lavfi", "-i", f"sine=f={hz}:r={RATE}:d={n/RATE:.9f}"]
        attack, release = (round(number(item.get(k, 0), 0, n/RATE + 1/RATE) * RATE)
                           for k in ("fade_in", "fade_out"))
        if attack+release > n:
            raise ValueError("淡入淡出不能长于音效区间")
        f = (f"[{count}:a:0]aformat=sample_rates={RATE}:channel_layouts=stereo,"
             f"atrim=end_sample={n},asetpts=N/SR/TB,volume={gain}")
        if attack:
            f += f",afade=t=in:ns={attack}"
        if release:
            f += f",afade=t=out:ss={n-release}:ns={release}"
        filters.append(f + f",adelay={at}S:all=1[s{count}]")
        count += 1
    controls = "aeval='val(ch)" + "".join(gains) + "':c=same" if gains else "anull"
    filters.insert(0, "[0:a]" + controls + "[s0]")
    tracks = "".join(f"[s{i}]" for i in range(count))
    filters.append(tracks + f"amix=inputs={count}:duration=first:normalize=0,"
                   "alimiter=limit=0.97:level=0:latency=1[mix]")
    mixed = soundtrack.with_name("mix.pcm")
    ff(*inputs, "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
       "-map", "[mix]", "-ar", RATE, "-ac", 2, "-f", "s16le", mixed)
    return mixed
