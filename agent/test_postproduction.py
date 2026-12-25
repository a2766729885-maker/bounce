"""Offline timeline integration. Check decoded pixels and audio, not just metadata."""

from array import array
import base64
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import loop  # project runtime and bundled dependencies
from bridge import config, connect
from project import Image, VIDEO, PICTURES, src
with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    from server import tvc_web
import imageio_ffmpeg


def decode(path, *args):
    return subprocess.check_output(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-i", str(path),
         *args, "pipe:1"], timeout=15, creationflags=subprocess.CREATE_NO_WINDOW
    )


def rms(samples, t):
    start = round(t*48000)
    part = samples[start:start+2400]
    return math.sqrt(sum(x*x for x in part) / len(part))


class Timeline(unittest.IsolatedAsyncioTestCase):
    async def test_layers_and_sound(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            assets = root / "assets"
            assets.mkdir()
            Image.new("RGB", (320, 180), "black").save(assets / "base.png")
            mark = Image.new("RGBA", (40, 40))
            mark.paste("lime", (0, 0, 20, 40))
            mark.save(assets / "mark.png")
            with wave.open(str(root / "tone.wav"), "wb") as out:
                out.setparams((1, 2, 48000, 0, "NONE", "NONE"))
                data = array("h", (int(8000 * math.sin(i*math.tau*660/48000))
                                    if i >= 12000 else 0 for i in range(36000)))
                out.writeframes(data.tobytes())
            imported = []
            paths = [str(root / "tone.wav")]
            for ext in ("mp3", "m4a"):
                paths.append(str(root / f"tone.{ext}"))
                subprocess.run(
                    [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin",
                     "-i", paths[0], paths[-1]], check=True, timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            content = loop.attach(root, "剪入音乐", paths, imported=imported)
            self.assertEqual(loop.reference.configure("15 秒 TVC", imported)["assets"], [])
            for name in imported:
                self.assertIn(name, content)
                with self.assertRaises(ValueError):
                    src(root, name, VIDEO | PICTURES)
                self.assertIsNone(tvc_web.path_for(root, name, video_input=True))
            async with connect(root, {"studio": config()["studio"]}) as reg:
                name = "mcp__studio__edit_timeline"
                tools = {tool["name"]: tool for tool in reg.tools}
                params = tools[name]["parameters"]
                self.assertEqual(set(params["required"]), {"clips", "out"})
                self.assertTrue({"layers", "audio"} <= params["properties"].keys())

                async def cut(file, out, **kwargs):
                    data, _ = await reg.call(name, dict(clips=[dict(file=file, seconds=2)],
                                                        out=out, width=320, height=180, fps=20, **kwargs))
                    self.assertNotIn("error", data, data)
                    return data

                base = await cut("assets/base.png", "base.mp4", audio=[dict(tone=440)])
                self.assertTrue(base["audio"])
                self.assertEqual(base["animated_layers"], 0)
                video = await cut(base["file"], "fx.mp4", layers=[
                    dict(shape="rect", color="red", width=180, height=80, x=10, y=30,
                         start=0.2, end=1.5),
                    dict(file="assets/mark.png", x=20, y=40, opacity=0,
                         keyframes=[dict(t=0.25, opacity=1),
                                    dict(t=1, x=100, scale=1.5)], end=1.5),
                    dict(shape="ellipse", color="#0000ff", x=200, y=60, width=40, height=40),
                    dict(text="测试", x=10, y=130, size=20, color="#ffffff", start=1)
                ], audio=[
                    dict(source="original", start=0.35, end=1.5, gain=0),
                    dict(file="assets/tone.wav", start=0.65, end=1.15, offset=0.25,
                         gain=0.5, fade_in=0.2, fade_out=0.12),
                    dict(source="original", start=1.5, end=1.75, gain=0.25)
                ])
                self.assertEqual([video[k] for k in ("layers", "animated_layers", "audio_cues")],
                                 [4, 1, 3])
                self.assertAlmostEqual(video["seconds"], 2, delta=0.025)
                movie = root / video["file"]
                rgb = decode(movie, "-an", "-pix_fmt", "rgb24", "-f", "rawvideo")
                step = 320 * 180 * 3
                self.assertEqual(len(rgb), 40 * step)

                def frame(i):
                    return Image.frombytes("RGB", (320, 180), rgb[i*step:(i+1)*step])

                self.assertLess(max(frame(0).getpixel((30, 70))), 10)
                self.assertGreater(frame(10).getpixel((72, 70))[1], 200)
                self.assertGreater(frame(10).getpixel((96, 70))[0], 200)  # transparent half
                self.assertGreater(frame(20).getpixel((124, 90))[1], 200)  # scale 1.5
                self.assertLess(max(frame(30).getpixel((125, 90))), 10)
                self.assertGreater(frame(0).getpixel((220, 80))[2], 200)
                self.assertGreater(frame(30).crop((10, 130, 80, 170)).getextrema()[0][1], 180)
                samples = array("h", decode(movie, "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le"))
                level = rms(samples, 0.1)
                self.assertGreater(level, 800)
                self.assertLess(rms(samples, 0.45), 30)
                self.assertGreater(rms(samples, 0.90), 1000)
                self.assertLess(rms(samples, 0.65), rms(samples, 0.90)/3)
                self.assertLess(rms(samples, 1.3), 30)
                self.assertAlmostEqual(rms(samples, 1.55) / level, 0.25, delta=0.04)
                self.assertAlmostEqual(rms(samples, 1.85) / level, 1, delta=0.08)

                remix = await cut("assets/base.png", "remix.mp4", audio=[
                    dict(file=imported[1], start=0, end=0.65),
                    dict(file=imported[2], start=0.75, end=1.4),
                    dict(file=video["file"], start=1.5, end=2),
                ])
                sound = array("h", decode(root / remix["file"], "-vn", "-ac", "1",
                                           "-ar", "48000", "-f", "s16le"))
                for t in (0.4, 1.15, 1.6):
                    self.assertGreater(rms(sound, t), 800)

                title = await cut("assets/base.png", "title.mp4", layers=[
                    dict(text="ABC", x=-18, y=8, keyframes=[dict(t=1, x=40)])])
                self.assertEqual(title["animated_layers"], 1)
                self.assertFalse(title["audio"])

                for bad in (
                    dict(layers=[dict(file="../mark.png")]),
                    dict(layers=[dict(text="A", keyframes=[dict(t=3, x=20)])]),
                    dict(audio=[dict(file="../tone.wav")]),
                    dict(audio=[dict(file=imported[0], offset=10)]),
                    dict(audio=[dict(tone="440;arbitrary-filter")]),
                ):
                    result, _ = await reg.call(name, dict(
                        clips=[dict(file="assets/base.png", seconds=0.1)], width=320, height=180,
                        out="bad.mp4", **bad))
                    self.assertIn("error", result)
                    self.assertFalse((root / "output/bad.mp4").exists())

    async def test_upload_support_only_for_director_and_normal_feedback(self):
        web = tvc_web
        key = "a"*32
        with tempfile.TemporaryDirectory() as d, patch.multiple(
            web, APP=Path(d), JOBS={key: dict(session="local")}
        ):
            root = web.root_for(key)
            root.mkdir(parents=True)
            path = root / "state.json"
            path.write_text(json.dumps(dict(status="answered", answer="ok", turn=1)), "utf8")
            encoded = base64.b64encode(b"local").decode()
            files = [f"{mime},{encoded}" for mime in web.AUDIO_SUFFIXES]
            job = dict(id=key, action="message", text="用这段声音", images=files,
                       stamp=web.state_stamp(root))
            args = web.command(key, job)
            self.assertIn("--reply=用这段声音", args)
            with patch.object(web.subprocess, "Popen") as process:
                process.return_value.__enter__.return_value.wait.return_value = 0
                web.worker(key, args, files)
                passed = process.call_args.args[0]
                self.assertEqual([Path(passed[i+1]).suffix for i, v in enumerate(passed)
                                  if v == "--asset"], [".wav", ".mp3", ".m4a"])
            with patch.object(web, "PORT", 2029), self.assertRaises(ValueError):
                web.command(key, job)
            for extra in (dict(material_gap=dict(kind="product")), dict(pending_video={"turn": 1})):
                path.write_text(json.dumps(dict(status="answered", turn=1, **extra)), "utf8")
                with self.assertRaises(ValueError):
                    web.command(key, dict(job, stamp=web.state_stamp(root)))
