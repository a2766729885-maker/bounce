"""Project-scoped production tools, independent of the model and agent framework."""

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from mcp.server.mcpserver import MCPServer
from project import DOCS, TEXT, VIDEO, PICTURES, Image, ImageOps, dest, picture, src
import postproduction as post
from PIL import ImageColor, ImageDraw, ImageFont
import imageio_ffmpeg
import quickjs

root = Path(sys.argv[1]).resolve()
server = MCPServer("studio", log_level="WARNING")
tool = server.tool
fontdir = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"


def label(p):
    return p.relative_to(root).as_posix()


def save(im, out):
    p = dest(root, out, {".png"})
    with p.open("xb") as f:
        im.save(f, "PNG")
    return {"file": label(p), "size": list(im.size), "show": [label(p)]}


def bounded(n, lo, hi):
    if not lo <= n <= hi:
        raise ValueError(f"数值范围为 {lo} 至 {hi}")
    return n


def font(size, bold=True):
    return ImageFont.truetype(
        str(fontdir / ("msyhbd.ttc" if bold else "msyh.ttc")), bounded(size, 8, 500)
    )


@tool()
def list_assets() -> dict:
    """列出用户素材 assets/、已生成图片和 output/ 交付文件。所有工具以项目相对路径读取，输出请给新文件名。"""
    result = {}
    for pat in ("assets/*", "image-0?.png", "output/*"):
        for p in root.glob(pat):
            try:
                result[label(p)] = (
                    src(root, label(p), DOCS | VIDEO | PICTURES | post.AUDIO).stat().st_size
                )
            except (OSError, ValueError):
                pass
            if len(result) >= 200:
                return {"bytes": result, "truncated": True}
    return {"bytes": result}


@tool()
def read_document(file: str, page: int = 1, offset: int = 0) -> dict:
    """读取用户素材或项目文本。PDF、PPTX 按页（从1开始），DOCX 和纯文本按字符偏移，每次最多8000字。"""
    p = src(root, file, DOCS)
    bounded(page, 1, 10000)
    bounded(offset, 0, 20_000_000)
    suffix = p.suffix.lower()
    pages = 1
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(p)
        pages = len(reader.pages)
        text = reader.pages[page - 1].extract_text() or ""
    elif suffix in {".docx", ".pptx"}:
        with zipfile.ZipFile(p) as z:
            pages = (
                sum(
                    bool(re.fullmatch("ppt/slides/slide[0-9]+.xml", x))
                    for x in z.namelist()
                )
                or 1
            )
            part = z.getinfo(
                "word/document.xml"
                if suffix == ".docx"
                else f"ppt/slides/slide{page}.xml"
            )
            bounded(part.file_size, 0, 16_000_000)
            data = z.read(part)
            if b"<!DOCTYPE" in data:
                raise ValueError("不支持的文档")
            text = " ".join(
                t.text or ""
                for t in ElementTree.fromstring(data).iter()
                if t.tag.endswith("}t")
            )
    else:
        text = p.read_text("utf-8-sig")
    return {
        "pages": pages,
        "characters": len(text),
        "text": text[offset : offset + 8000],
    }


@tool()
def render_pdf_page(file: str, page: int, out: str) -> dict:
    """按页查看 PDF 品牌规范、扫描文档和版式，页码从 1 开始。输出 PNG。"""
    import pypdfium2 as pdf

    with pdf.PdfDocument(src(root, file, {".pdf"})) as doc:
        sheet = doc[bounded(page, 1, len(doc)) - 1]
        scale = 1600 / max(sheet.get_size())
        image = sheet.render(scale=scale).to_pil().copy()
        return save(image, out)


@tool()
def write_document(out: str, content: str) -> dict:
    """另存 Markdown、TXT、CSV、SRT 或 JSON，如 shotlist.md。保留原文件。"""
    p = dest(root, out, TEXT)
    bounded(len(content), 1, 150000)
    if p.suffix.lower() == ".json":
        json.loads(content)
    with p.open("x", encoding="utf8") as f:
        f.write(content)
    return {"file": label(p)}


@tool()
def javascript(code: str) -> dict:
    """运行纯 JavaScript 表达式，可用 IIFE 做排版计算、时间码、数据变换。只返回 JSON 值，无文件、网络或 Node API。"""
    bounded(len(code), 1, 16000)
    c = quickjs.Context()
    c.set_memory_limit(16 * 1024 * 1024)
    c.set_time_limit(0.4)
    text = c.eval("JSON.stringify((" + code + "\n))")
    if not isinstance(text, str) or len(text) > 16000:
        raise ValueError("请返回简短可序列化的值")
    return {"result": json.loads(text)}


@tool()
def inspect_image(file: str) -> dict:
    """查看原图尺寸、透明通道、缩略图主色与实际画面。"""
    im = picture(src(root, file))
    thumb = im.copy()
    thumb.thumbnail((160, 160))
    rgb = thumb.convert("RGB").quantize(colors=6).convert("RGB")
    colors = sorted(rgb.getcolors() or [], reverse=True)
    return {
        "size": list(im.size),
        "alpha": im.getextrema()[3][0] < 255,
        "palette": ["#%02x%02x%02x" % color for n, color in colors],
        "show": [file],
    }


@tool()
def crop_image(
    file: str, out: str, left: int, top: int, width: int, height: int
) -> dict:
    """像素坐标裁剪放大检查局部，输出新 PNG，不能越界。"""
    im = picture(src(root, file))
    bounded(left, 0, im.width - 1)
    bounded(top, 0, im.height - 1)
    bounded(width, 1, im.width - left)
    bounded(height, 1, im.height - top)
    return save(im.crop((left, top, left + width, top + height)), out)


@tool()
def resize_image(
    file: str, out: str, width: int, height: int, cover: bool = False
) -> dict:
    """等比适配新尺寸，默认留透明边，cover=true 居中裁切铺满。输出 PNG。"""
    im = picture(src(root, file))
    size = (bounded(width, 1, 4096), bounded(height, 1, 4096))
    return save(
        (ImageOps.fit if cover else ImageOps.pad)(
            im, size, method=Image.Resampling.LANCZOS
        ),
        out,
    )


@tool()
def contact_sheet(files: list[str], out: str, columns: int = 3) -> dict:
    """把 1 至 16 张图片按顺序编号同屏查看，适合核对构图、跨镜人物、产品和色调。输出新 PNG。"""
    bounded(len(files), 1, 16)
    columns = min(len(files), bounded(columns, 1, 5))
    board = Image.new(
        "RGB", (columns * 480, math.ceil(len(files) / columns) * 320), "#1b1d20"
    )
    draw = ImageDraw.Draw(board)
    for i, file in enumerate(files):
        im = picture(src(root, file))
        im.thumbnail((468, 278))
        x, y = i % columns * 480, i // columns * 320
        board.paste(im, (x + (480 - im.width) // 2, y + (278 - im.height) // 2), im)
        draw.text(
            (x + 10, y + 284),
            f"{i + 1:02}  {Path(file).name[:21]}",
            font=font(15),
            fill="white",
        )
    return save(board, out)


@tool()
def compose(
    out: str, width: int, height: int, layers: list[dict], background: str = "#FFFFFF"
) -> dict:
    """精确排版合成 PNG。layers 按绘制顺序，每项有 x,y 左上角像素。图片加 file,width（等比，支持透明标识），文字加 text,size,color,bold，色块加 width,height,color。不得越界。"""
    canvas = Image.new(
        "RGBA",
        (bounded(width, 1, 4096), bounded(height, 1, 4096)),
        ImageColor.getcolor(background, "RGBA"),
    )
    bounded(len(layers), 0, 48)
    for layer in layers:
        x = bounded(int(layer["x"]), 0, width - 1)
        y = bounded(int(layer["y"]), 0, height - 1)
        color = ImageColor.getcolor(layer.get("color", "#000000"), "RGBA")
        if "file" in layer:
            base = picture(src(root, layer["file"]))
            w = bounded(int(layer.get("width", base.width)), 1, width - x)
            h = bounded(max(1, round(base.height * w / base.width)), 1, height - y)
            item = base.resize((w, h), Image.Resampling.LANCZOS)
        elif "text" in layer:
            text = str(layer["text"])
            bounded(len(text), 1, 600)
            face = font(int(layer.get("size", 48)), bool(layer.get("bold", True)))
            a, b, r, d = ImageDraw.Draw(canvas).multiline_textbbox(
                (0, 0), text, font=face
            )
            item = Image.new(
                "RGBA", (bounded(r - a, 1, width - x), bounded(d - b, 1, height - y))
            )
            ImageDraw.Draw(item).multiline_text((-a, -b), text, font=face, fill=color)
        else:
            item = Image.new(
                "RGBA",
                (
                    bounded(int(layer["width"]), 1, width - x),
                    bounded(int(layer["height"]), 1, height - y),
                ),
                color,
            )
        canvas.alpha_composite(item, (x, y))
    return save(canvas, out)


def ff(*args, limit=55, frames=None):
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner",
               "-nostats", "-n", *map(str, args)]
    if frames is None:
        proc = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=limit, creationflags=subprocess.CREATE_NO_WINDOW)
        text = proc.stderr.decode("utf8", "replace")
    else:
        # Feed only transient RGBA overlays. Never write uncompressed frame sequences.
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            timer = threading.Timer(limit, proc.kill)
            timer.start()
            try:
                with proc.stdin:
                    for frame in frames:
                        proc.stdin.write(frame)
                proc.wait()
            except BrokenPipeError:
                proc.wait()
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        text = ""
    if proc.returncode:
        raise ValueError("媒体读取或导出失败，检查格式、时间和素材是否损坏")
    return text


def movie(p):
    return [
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,matroska,webm",
        "-threads",
        "2",
        "-i",
        p,
    ]


@tool()
def inspect_video(file: str) -> dict:
    """读取 MP4、MOV 或 WebM 实际时长、尺寸、帧率及有无音轨。"""
    p = src(root, file, VIDEO)
    info = ff(*movie(p), "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-", limit=15)
    stream = next(line for line in info.splitlines() if "Video:" in line)
    duration = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", stream)
    fps = re.search(r"([\d.]+) fps", stream)
    return {
        "file": file,
        "seconds": round(
            sum(float(n) * m for m, n in zip((3600, 60, 1), duration.groups())), 3
        )
        if duration
        else None,
        "size": list(map(int, size.groups())) if size else None,
        "fps": float(fps[1]) if fps else None,
        "audio": "Audio:" in info,
    }


from three_render import register_three

register_three(tool, root, inspect_video)


@tool()
def extract_frame(file: str, second: float, out: str) -> dict:
    """按秒从视频抽帧回看，最长边限制 1920，输出新 PNG。"""
    p = src(root, file, VIDEO)
    target = dest(root, out, {".png"})
    ff(
        "-ss",
        bounded(second, 0, 36000),
        *movie(p),
        "-frames:v",
        "1",
        "-vf",
        "scale=w='min(iw,1920)':h='min(ih,1920)':force_original_aspect_ratio=decrease",
        target,
    )
    if not target.exists():
        raise ValueError("该时刻没有帧")
    return {"file": label(target), "show": [label(target)]}


@tool()
def video_overview(file: str, out: str, count: int = 6) -> dict:
    """等间距抽帧做带时间码的参考片或样片总览 PNG，便于分析节奏和连续性。"""
    bounded(count, 2, 12)
    p = src(root, file, VIDEO)
    info = inspect_video(file)
    length = info.get("seconds")
    if not length:
        raise ValueError("未知时长，请指定时间单独抽帧")
    cols = min(count, 3)
    board = Image.new("RGB", (cols * 480, math.ceil(count / cols) * 310), "#17191c")
    draw = ImageDraw.Draw(board)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        for i in range(count):
            sec = max(
                0, min(length * (i + 0.5) / count, length - 1 / (info.get("fps") or 12))
            )
            path = Path(tmp) / f"{i}.png"
            ff(
                "-ss",
                sec,
                *movie(p),
                "-frames:v",
                "1",
                "-vf",
                "scale=472:270:force_original_aspect_ratio=decrease",
                path,
            )
            x, y = i % cols * 480, i // cols * 310
            im = picture(path)
            board.paste(im, (x + (480 - im.width) // 2, y + (270 - im.height) // 2))
            draw.text((x + 10, y + 273), f"{sec:.2f} s", font=font(16), fill="white")
    return {**save(board, out), "video": info}


@tool()
def video_view(
    file: str, out: str, start: float = 0, end: float = 0, fps: float = 1.0
) -> dict:
    """按时间窗口采样项目视频并返回带秒数的画面。只分析画面。out 为新 PNG 文件名，start/end 为秒，end=0 到结尾。每页至多 12 帧，按 next_start 继续。"""
    bounded(fps, 0.02, 30)
    p = src(root, file, VIDEO)
    info = inspect_video(file)
    bound = info.get("seconds") or 0
    end = end or bound
    bounded(end, 0.001, min(bound, 36000))
    bounded(start, 0, end - 0.0001)
    actual = min(fps, info["fps"] or fps)
    count = min(12, math.ceil((end - start) * actual - 1e-9))
    times = [start + i / actual for i in range(count)]
    next_time = start + len(times) / actual
    return {
        **sheet(p, times, out),
        "next_start": round(next_time, 6) if next_time < end - 1e-6 else None,
        "sample_fps": actual,
        "video": info,
    }


def sheet(p, times, out):
    cols = min(3, len(times))
    w, h = (480, 304) if len(times) > 1 else (900, 740)
    board = Image.new("RGB", (w * cols, h * math.ceil(len(times) / cols)), "#181920")
    draw = ImageDraw.Draw(board)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        for i, sec in enumerate(times):
            path = Path(tmp) / f"{i}.png"
            ff(
                "-ss",
                max(0, sec),
                *movie(p),
                "-map",
                "0:v:0",
                "-an",
                "-frames:v",
                "1",
                "-vf",
                f"scale={w - 6}:{h - 34}:force_original_aspect_ratio=decrease",
                path,
                limit=9,
            )
            if not path.exists():
                raise ValueError("该时刻没有画面，请将结束时间向前移一帧")
            x, y = i % cols * w, i // cols * h
            im = picture(path)
            board.paste(im, (x + (w - im.width) // 2, y + (h - 34 - im.height) // 2))
            draw.text((x + 10, y + h - 29), f"{sec:.3f} s", font=font(15), fill="white")
    return {
        **save(board, out),
        "samples_seconds": [round(t, 5) for t in times],
        "scope": "定时采样画面，未听取声音",
    }


@tool()
def detect_cuts(
    file: str, out: str, start: float = 0, end: float = 0, threshold: float = 0
) -> dict:
    """自动检测参考片硬切，返回时间、镜头长度和各段代表帧。最多分析 90 秒，预览前 12 段。渐变或快速动作可能误判，需 video_view 复看。"""
    info = inspect_video(file)
    p = src(root, file, VIDEO)
    duration = info.get("seconds") or 0
    end = end or min(start + 90, duration)
    bounded(start, 0, duration)
    bounded(end, start + 0.04, min(duration, start + 90))
    if threshold:
        bounded(threshold, 0.001, 0.95)
    logs = ff(
        "-ss",
        start,
        "-t",
        round(end - start, 6),
        *movie(p),
        "-an",
        "-vf",
        "scale=320:-2,select='gte(scene,0)',metadata=mode=print:key=lavfi.scene_score",
        "-f",
        "null",
        "-",
        limit=35,
    )
    values = re.findall(
        r"\bpts_time:([0-9.]+)[^\n]*\n[^\n]*?lavfi\.scene_score=([0-9.]+)", logs
    )
    if not values:
        raise ValueError("没有取得可分析的视频帧")
    if not threshold:
        still_fraction = sum(float(score) < 0.001 for _, score in values) / len(values)
        threshold = 0.007 if still_fraction > 0.85 else 0.20
    points = [start]
    for t, score in values:
        if float(score) <= threshold:
            continue
        time = round(start + float(t), 5)
        if points[-1] + 0.075 < time < end - 0.04:
            points.append(time)
    points.append(end)
    shots = [
        dict(start=a, end=b, seconds=round(b - a, 5))
        for a, b in zip(points, points[1:])
    ]
    times = [(shot["start"] + shot["end"]) / 2 for shot in shots[:12]]
    return {
        **sheet(p, times, out),
        "threshold": threshold,
        "candidates": shots[:120],
        "count": len(shots),
        "more_from": shots[12]["start"] if len(shots) > 12 else None,
        "video": info,
    }


@tool()
def edit_timeline(
    clips: list[dict], out: str, width: int = 1280, height: int = 720, fps: int = 25,
    layers: list[dict] | None = None, audio: list[dict] | None = None,
) -> dict:
    """顺序剪成 MP4，最长60秒。clips 每项 file、seconds，视频可加源 start 秒。保留原声，无声段补静音。可选 layers、audio 的 start,end 均为成片绝对秒，默认全片。layers 按顺序叠加，选 file,width（透明图等比）或 text,size,color,bold 或 shape=rect/ellipse,width,height,color。x,y 左上角像素，scale 倍率，opacity 0–1。keyframes 按绝对秒 t 递增，仅写变化项，线性插值，如 [{"t":1,"x":80,"opacity":1}]。audio 每项选 file（项目 WAV/MP3/M4A 或视频，可加源 offset 秒）或 tone 频率 Hz，可加 fade_in,fade_out 秒；source=original 单独调原声。gain=1 原音量，0 静音。"""
    layers, audio = layers or [], audio or []
    bounded(len(layers), 0, 16)
    bounded(len(audio), 0, 24)
    bounded(len(clips), 1, 24)
    bounded(fps, 12, 60)
    if bounded(width, 64, 1920) % 2 or bounded(height, 64, 1920) % 2:
        raise ValueError("尺寸需为偶数")
    target = dest(root, out, {".mp4"})
    lengths = [round(bounded(float(c["seconds"]), 1 / fps, 60) * fps) for c in clips]
    bounded(sum(lengths), 1, 60 * fps)
    animated = 0
    visual = []
    frames = None
    encoding = ["-c:v", "copy"]
    if layers:
        visual, filters, frames, animated = post.overlay(root, layers, font, sum(lengths), fps, width, height)
        encoding = ["-filter_complex_threads", "2", "-filter_complex", filters, "-map", "[v]",
                    "-c:v", "libx264", "-threads", "4", "-preset", "veryfast", "-crf", 17,
                    "-pix_fmt", "yuv420p"]
    vf = f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
    with tempfile.TemporaryDirectory(dir=root) as work:
        tmp = Path(work)
        parts = []
        soundtrack = tmp / "audio.pcm"
        has_sound = False
        cursor = 0
        for i, (clip, n) in enumerate(zip(clips, lengths)):
            p = src(root, clip["file"], VIDEO | PICTURES)
            end = cursor + n
            samples = round(end * 48000 / fps) - round(cursor * 48000 / fps)
            cursor = end
            pcm = b""
            if p.suffix.lower() in VIDEO:
                start = bounded(float(clip.get("start", 0)), 0, 36000)
                params = ["-ss", start, *movie(p)]
                if inspect_video(clip["file"])["audio"]:
                    # Trim in sample space to avoid adding one AAC priming delay per cut.
                    sound = tmp / f"{i}.pcm"
                    ff(*params, "-map", "0:a:0", "-vn", "-t", n / fps,
                       "-ar", 48000, "-ac", 2, "-f", "s16le", sound)
                    pcm = sound.read_bytes()[:samples*4]
                    has_sound = has_sound or bool(pcm)
            else:
                pic = tmp / f"{i}.png"
                picture(p).convert("RGB").save(pic)
                params = ["-loop", "1", "-framerate", fps, "-i", pic]
            with soundtrack.open("ab") as stream:
                stream.write(pcm.ljust(samples*4, b"\0"))
            part = tmp / f"{i}.mp4"
            ff(
                *params,
                "-map",
                "0:v:0",
                "-an",
                "-vf",
                vf,
                "-frames:v",
                n,
                "-c:v",
                "libx264",
                "-threads",
                "4",
                "-preset",
                "veryfast",
                "-crf",
                17,
                part,
            )
            parts.append(f"file '{part.name}'")
        manifest = tmp / "cut.txt"
        manifest.write_text("\n".join(parts), encoding="ascii")
        export = tmp / "movie.mp4"
        if audio:
            soundtrack = post.mix(root, audio, soundtrack, has_sound, sum(lengths) / fps, ff)
            has_sound = True
        ff(
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            manifest,
            *visual,
            *(post.pcm(soundtrack) if has_sound else []),
            *encoding,
            *([] if layers else ["-map", "0:v:0"]),
            *(["-map", "2:a:0" if layers else "1:a:0", "-c:a", "aac", "-b:a", "192k"] if has_sound else ["-an"]),
            "-movflags",
            "+faststart",
            export,
            frames=frames,
        )
        export.rename(target)
    actual = inspect_video(label(target))
    actual["planned_seconds"] = sum(lengths) / fps
    actual.update(layers=len(layers), animated_layers=animated, audio_cues=len(audio))
    if abs((actual["seconds"] or 0) - actual["planned_seconds"]) > 0.51 / fps:
        actual["warning"] = "素材长度不足或时长不符，请调整后另存"
    return actual


if __name__ == "__main__":
    server.run(transport="stdio")
