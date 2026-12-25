"""Offline validation plus actual WebGL → MP4 → edit → frame readback through studio MCP."""

import tempfile
import unittest
from pathlib import Path

import loop  # Project import paths
from bridge import config, connect
from project import picture, src
from three_render import render


class ThreeRender(unittest.IsolatedAsyncioTestCase):
    async def test_reject_unsafe_or_oversized_before_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            request = dict(out="three.mp4", seconds=1.0, objects=[dict(shape="sphere")])
            for change in [
                dict(out="../unsafe.mp4"),
                dict(out="bad.html"),
                dict(objects=[dict(shape="box", url="https://example.invalid/")]),
                dict(objects=[dict(shape="sphere", keys=[dict(t=1, script="bad")])]),
                dict(objects=[dict(shape="box", position=[0, float("nan"), 1])]),
                dict(camera=dict(target=[0, 0])),
                dict(lights=[dict(type="constructor")]),
                dict(background="javascript:alert(1)"),
                dict(seconds=15, width=1920, height=1080),
            ]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    await render(root, **{**request, **change})
            self.assertFalse(list(root.rglob("*.mp4")))

    async def test_three_clip_in_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            async with connect(root, {"studio": config()["studio"]}) as reg:
                async def call(name, **args):
                    data, _ = await reg.call("mcp__studio__" + name, args)
                    self.assertNotIn("error", data, data)
                    return data

                clip = await call(
                    "render_three", out="torus.mp4", seconds=1, width=320, height=180, fps=12,
                    background="#101820",
                    objects=[dict(shape="torus", color="#f56e27", roughness=0.4,
                                  position=[-1.2, 0, 0], scale=[2, 2, 2], keys=[
                                      dict(t=0.45, rotation=[0, 65, 30]),
                                      dict(t=1, position=[1.2, 0, 0], rotation=[0, 160, 45])])],
                    camera=dict(position=[0, 0, 5], keys=[dict(t=1, fov=36)]),
                    lights=[dict(position=[0, 0, 4], keys=[dict(t=1, intensity=4)])],
                )
                self.assertEqual(clip["renderer"], "Three.js r188")
                self.assertEqual((clip["seconds"], clip["frames"], clip["audio"]), (1, 12, False))
                edit = await call("edit_timeline", out="edit.mp4", clips=[dict(file=clip["file"], seconds=1)],
                                  width=320, height=180, fps=12)
                for i, sec in enumerate((0, 0.83)):
                    sample = await call("extract_frame", file=edit["file"], second=sec, out=f"frame-{i}.png")
                    im = picture(src(root, sample["file"]))
                    # The orange torus crosses from left to right. A blank or static render fails.
                    left, right = [sum(im.crop(box).getchannel(0).histogram()[125:])
                                   for box in [(0, 0, 160, 180), (160, 0, 320, 180)]]
                    self.assertGreater((right-left) if i else (left-right), 200)
