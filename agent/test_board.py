"""Offline regression tests for project isolation, replays and reference handling."""

import json
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

import loop
import board
import evidence
import decisions
from project import Image
from api import transport_preview
from react_agent import vision
from test_loop import answer
from test_decisions import image, plan


def invoke(name, **args):
    return dict(
        name=name,
        type="function_call",
        call_id="test-" + name,
        arguments=json.dumps(args),
    )


def selection(**values):
    card = dict(
        source="E01-01",
        number=1,
        shot="01",
        observe="光的方向",
        adapt="左侧光",
        exclude="背景",
        check="阴影落在右边",
    )
    return invoke(board.SET, direction="造型 <&>", cards=[{**card, **values}])


class Board(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        r = self.r = Path(t.name)
        cache = patch.object(vision, "CACHE", r / "cache")
        cache.start()
        self.addCleanup(cache.stop)
        self.s = {
            "items": [dict(role="user", content="做TVC")],
            "turn": 1,
            "used": 0,
            "urls": [],
        }
        for k in range(1, 4):
            Image.new("RGB", (40, 50), (2, k * 60, 18)).save(r / f"image-0{k}.png")
        self.key = vision.cache_preview((r / "image-03.png").read_bytes())
        self.search = invoke("search_images", query="color")
        self.res = (
            {"images": [{"source": "https://example.org/"}]},
            [["参考", self.key]],
        )
        decisions.tag(self.s, 1, 1, self.search, self.res)
        loop.write(r / "turn-01.json", {"output": [self.search]})
        loop.write(r / "tool-01-01.json", self.res)

    def test_upload_preview_preserves_alpha_and_size(self):
        im = Image.new("RGBA", (300, 300), (112, 17, 77, 255))

        def png():
            dest = io.BytesIO()
            im.save(dest, format="PNG", compress_level=0)
            return dest.getvalue()

        raw = png()
        compact = transport_preview(raw)
        self.assertLess(len(compact), len(raw))
        self.assertEqual(Image.open(io.BytesIO(compact)).size, im.size)
        im.putpixel((1, 1), (0, 0, 0, 0))
        raw = png()
        self.assertEqual(transport_preview(raw), raw)

    def test_context_and_rejected_sources(self):
        self.assertIn("set_reference_board", loop.instructions(self.s))
        self.assertEqual(
            loop.SYSTEM,
            loop.instructions({"items": [dict(role="user", content="计算")]}),
        )
        for c in [
            selection(source="E00-03"),
            selection(number=2),
            selection(number=0),
            selection(observe=" "),
        ]:
            self.assertIn("error", board.stage(self.r, self.s, [c])[1][0])
        other = {"turn": 1}
        self.assertIn("error", board.stage(self.r, other, [selection()])[1][0])
        decisions.tag(other, 1, 1, invoke("view_image", file="image-03.png"), self.res)
        self.assertIn("error", board.stage(self.r, other, [selection()])[1][0])
        decisions.tag(
            other, 1, 1, invoke("view_image", file="assets/user.png"), self.res
        )
        self.assertIn("board", board.stage(self.r, other, [selection()])[1][0])
        self.assertIn(
            "error",
            board.stage(
                self.r, {"turn": 0, "evidence": other["evidence"]}, [selection()]
            )[1][0],
        )

    async def test_full_loop_and_visual_review(self):
        prep = [selection(), plan("apply", ["E01-01"])]
        review = invoke(
            board.REVIEW,
            comparison="C03-01",
            verdict="revise",
            difference="左边太暗",
            action="调整",
        )
        self.assertIn("error", board.stage(self.r, self.s, [review])[1][0])
        calls = [
            prep,
            [image(1)],
            [review],
            [
                invoke(
                    board.COMPARE,
                    file="image-02.png",
                    before="image-01.png",
                    numbers=[1],
                )
            ],
            answer(),
        ]
        with (
            patch.object(loop, "request", AsyncMock(side_effect=calls)) as req,
            patch.object(
                loop,
                "tool",
                AsyncMock(
                    return_value=({"file": "image-01.png"}, [["first", "image-01.png"]])
                ),
            ) as act,
        ):
            await loop.loop(self.r, self.s, 1)
        act.assert_awaited_once()
        self.assertEqual(self.s["reviews"][0]["difference"], "左边太暗")
        sent = req.await_args_list[2].args[2]["input"][-1]["content"]
        self.assertEqual(sum(k["type"] == "input_image" for k in sent), 2)
        self.assertEqual(len(self.s["comparisons"]["C05-01"]["pixels"]), 3)
        self.assertNotIn("reminder_turn", self.s)
        page = (self.r / "研究资料.html").read_text("utf8")
        self.assertIn("造型 &lt;&amp;&gt;", page)
        self.assertIn("左边太暗", page)
        self.assertIn('href="#E01-01"', page)
        self.assertEqual(self.s["used"], 1)

    def test_before_and_after_paths(self):
        self.s["boards"] = [board.stage(self.r, self.s, [selection()])[1][0]["board"]]
        self.s["turn"] = 2
        for file in [
            "../other.png",
            "assets/photo.jpg",
            "output/../secret.png",
            self.key,
            "image-06.png",
        ]:
            c = invoke(board.COMPARE, file=file, before="", numbers=[])
            self.assertIn("error", board.stage(self.r, self.s, [c])[1][0])

    def test_tvc_soft_reminder(self):
        calls = [plan("apply", ["E01-01"]), image(1)]
        self.assertTrue(loop.prepare(self.r, self.s, calls)[2][0]["deferred"])
        self.assertNotIn(3, loop.prepare(self.r, self.s, [selection(), *calls]))
        self.s["reminder_turn"] = 1
        self.assertNotIn(2, loop.prepare(self.r, self.s, calls))

    def test_revision_cancels_only_unsubmitted_work(self):
        self.s["boards"] = [{"turn": 1, "direction": "old", "cards": []}]
        calls = [image(1)]
        loop.write(self.r / "pending.json", calls)
        loop.write(self.r / "turn-02.json", {"output": calls})
        loop.write(self.r / "image-01.json", {"client_id": "uncertain"})
        with self.assertRaises(ValueError):
            loop.revise_pending(self.r, self.s, "换场景")
        self.assertTrue((self.r / "pending.json").exists())
        (self.r / "image-01.json").unlink()
        loop.revise_pending(self.r, self.s, "换场景")
        self.assertEqual(self.s["used"], 0)
        self.assertEqual(self.s["turn"], 2)
        self.assertEqual(board.active_boards(self.s), [])
        self.assertTrue(loop.read(self.r / "tool-02-01.json")[0]["cancelled"])
        self.assertEqual(self.s["items"][-1]["content"], "换场景")
        self.assertFalse((self.r / "pending.json").exists())
        evidence.update(self.r, self.s)
        self.assertIn("用户调整，未提交", (self.r / "研究资料.html").read_text("utf8"))
