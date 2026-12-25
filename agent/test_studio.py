"""Offline integration tests. Real MCP processes, real file operations, fake model turns."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import actions
from bridge import connect, config
from project import add_asset, src, Image
from test_loop import answer


class Studio(unittest.IsolatedAsyncioTestCase):
    async def test_crop_field_casing_and_ambiguous_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            registry=AsyncMock()
            registry.call.return_value=({"file":"output/Set.png"}, [])
            args=dict(File="image-03.png",Left=603,Top=0,Width=677,Height=720,Out="Set.png")
            calls=[dict(name="mcp__studio__crop_image",arguments=json.dumps(a))
                   for a in (args,dict(args,file="image-01.png"))]
            results=await loop.batch(Path(d),dict(turn=24,used=3),calls,registry,staged={})
            expected={k.lower():v for k,v in args.items()}
            registry.call.assert_awaited_once_with("mcp__studio__crop_image",expected)
            self.assertEqual(json.loads(calls[0]["arguments"]),expected)
            self.assertEqual(results[0][0]["file"],"output/Set.png")
            self.assertTrue(results[1][0]["not_sent"])

    async def test_offline_production(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / "user"
            source.mkdir()
            text = source / "品牌.md"
            text.write_text("测试文本", "utf8")
            add_asset(root, text)
            async with connect(root) as reg:

                async def run(name, **args):
                    result, images = await reg.call("mcp__studio__" + name, args)
                    self.assertNotIn("error", result)
                    if "show" in result:
                        self.assertTrue(images)
                        hydrated = loop.hydrate([{"_visuals": images}], root)
                        self.assertTrue(
                            hydrated[0]["content"][2]["image_url"].startswith(
                                "data:image/"
                            )
                        )
                    return result

                self.assertIn("mcp__studio__javascript", reg.routes)
                self.assertFalse(any("jsx" in k for k in reg.routes))
                self.assertEqual((await run("javascript", code="15*25"))["result"], 375)
                self.assertEqual(
                    (await run("javascript", code="typeof process"))["result"],
                    "undefined",
                )
                self.assertEqual(
                    (await run("read_document", file="assets/品牌.md"))["text"],
                    "测试文本",
                )
                await run("write_document", out="plan.md", content="0-1\n1-2")
                self.assertIn("output/plan.md", (await run("list_assets"))["bytes"])
                files = []
                for n, color in enumerate(("#ed2030", "#204eca")):
                    item = await run(
                        "compose",
                        out=f"卡{n}.png",
                        width=320,
                        height=180,
                        layers=[
                            dict(x=18, y=22, text=f"测试 {n}", size=26, color="#ffffff")
                        ],
                        background=color,
                    )
                    files.append(item["file"])
                with Image.open(src(root, files[0])) as pic:
                    pic.convert("RGB").save(source / "case.pdf")
                add_asset(root, source / "case.pdf")
                await run(
                    "render_pdf_page", file="assets/case.pdf", page=1, out="page.png"
                )
                await run(
                    "crop_image",
                    file=files[0],
                    out="detail.png",
                    left=0,
                    top=0,
                    width=120,
                    height=80,
                )
                await run(
                    "resize_image", file=files[0], out="pad.png", width=200, height=200
                )
                await run(
                    "compose",
                    out="stack.png",
                    width=320,
                    height=180,
                    layers=[dict(file=files[1], width=160, x=25, y=12)],
                )
                await run("contact_sheet", files=files, out="board.png")
                await run("inspect_image", file=files[0])
                clip = await run(
                    "edit_timeline",
                    clips=[dict(file=f, seconds=1) for f in files],
                    out="cut.mp4",
                    width=320,
                    height=180,
                )
                self.assertEqual(clip["seconds"], 2)
                self.assertFalse(clip["audio"])
                video = clip["file"]
                detected = await run("detect_cuts", file=video, out="cuts.png")
                self.assertEqual([x["start"] for x in detected["candidates"]], [0, 1])
                viewed = await run(
                    "video_view", file=video, out="frames.png", start=0, end=2, fps=10
                )
                self.assertEqual(len(viewed["samples_seconds"]), 12)
                self.assertAlmostEqual(viewed["next_start"], 1.2)
                last = await run(
                    "video_view",
                    file=video,
                    out="last.png",
                    start=viewed["next_start"],
                    end=2,
                    fps=10,
                )
                self.assertIsNone(last["next_start"])
                self.assertEqual(len(last["samples_seconds"]), 8)
                await run("video_overview", file=video, out="overview.png", count=2)
                info = await run("inspect_video", file=video)
                self.assertEqual(info["size"], [320, 180])
                cut = await run(
                    "edit_timeline",
                    clips=[dict(file=video, start=1, seconds=0.6)],
                    out="trim.mp4",
                    width=320,
                    height=180,
                )
                self.assertAlmostEqual(cut["seconds"], 0.6, places=2)
                await run(
                    "extract_frame", file=cut["file"], second=0.2, out="check.png"
                )
                with Image.open(src(root, "output/check.png")) as im:
                    r, g, b = im.getpixel((180, 100))[:3]
                    self.assertGreater(b, r + 100)
                with patch.object(
                    actions, "request", AsyncMock(return_value=[])
                ) as req:
                    await actions.tool(
                        root,
                        dict(
                            name="render_image",
                            arguments=json.dumps(
                                dict(
                                    prompt="test",
                                    ratio="16:9",
                                    reference="|".join(files),
                                )
                            ),
                        ),
                        1,
                        [],
                    )
                    blocks = req.await_args.args[2]["input"][0]["content"]
                    self.assertEqual(sum(b["type"] == "input_image" for b in blocks), 2)
                result, _ = await reg.call(
                    "mcp__studio__write_document",
                    dict(out="plan.md", content="overwrite"),
                )
                self.assertIn("error", result)
                self.assertEqual((root / "output/plan.md").read_text(), "0-1\n1-2")
                for path in (
                    "output/../state.json",
                    "assets/../foo",
                    "assets/C:\\foo.txt",
                    "assets/.env",
                    "config.json",
                ):
                    result, _ = await reg.call(
                        "mcp__studio__read_document", {"file": path}
                    )
                    self.assertIn("error", result)
                state = dict(
                    turn=0, used=0, items=[dict(role="user", content="测试")], urls=[]
                )
                first = [
                    dict(
                        type="function_call",
                        name="mcp__studio__inspect_image",
                        arguments=json.dumps(dict(file=files[0])),
                        call_id="1",
                    )
                ]
                with patch.object(
                    loop, "request", AsyncMock(side_effect=[first, answer()])
                ) as ask:
                    await loop.loop(root, state, 0, reg)
                    sent = ask.await_args.args[2]
                    self.assertEqual(
                        len(sent["tools"]), len(reg.tools) + len(actions.TOOLS)
                    )
                    self.assertEqual(
                        sent["input"][-1]["content"][-1]["type"], "input_image"
                    )
                    self.assertEqual(state["used"], 0)
                print("已验证 2 秒双色剪辑、抽帧颜色、PDF、图文合成和画面回传。")

    async def test_failure_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            print("模拟可选服务缺失，预期出现 FileNotFoundError 并保留本地剪辑工具。")
            cfg = {
                "studio": config()["studio"],
                "broken": {
                    "enabled": True,
                    "command": "not_a_real_server.exe",
                    "allow": ["hello"],
                },
            }
            async with connect(Path(d), cfg) as reg:
                result, _ = await reg.call("mcp__studio__list_assets", {})
                self.assertEqual(result["bytes"], {})
                result, _ = await reg.call("mcp__broken__hello", {})
                self.assertIn("error", result)


if __name__ == "__main__":
    unittest.main()
