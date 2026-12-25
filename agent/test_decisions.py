"""Offline decision and authorisation regression tests."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import decisions
import loop
from actions import fieldwork
from test_loop import answer, call


def plan(mode="investigate", refs=()):
    c = call("assess_decision", "assess-" + mode)
    c["arguments"] = json.dumps(
        dict(
            concept="画猫 <test>",
            question="如何对齐？",
            basis="核对左右眼",
            choice="固定画面左眼闭合",
            verify="两侧一致",
            mode=mode,
            evidence=list(refs),
        )
    )
    return c


def image(n):
    c = call("render_image", n)
    c["arguments"] = json.dumps(dict(prompt="猫", reference="", ratio="16:9"))
    return c


class Decisions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.s = dict(
            items=[dict(role="user", content="画猫")],
            turn=0,
            used=0,
            status="active",
            urls=[],
        )

    async def test_early_batch_reconsider_only_once_and_pause(self):
        proceed = [image(3)]
        with (
            patch.object(
                loop,
                "request",
                AsyncMock(
                    side_effect=[[image(1), image(2)], proceed, proceed, answer()]
                ),
            ) as req,
            patch.object(
                loop, "tool", AsyncMock(return_value=({"file": "result"}, []))
            ) as action,
        ):
            await loop.loop(self.root, self.s, 0)
            self.assertEqual(self.s["reminder_turn"], 1)
            action.assert_not_awaited()
            self.assertEqual(self.s["used"], 0)
            self.assertEqual(loop.read(self.root / "pending.json"), proceed)
            self.assertTrue(
                all(
                    json.loads(x["output"])["deferred"]
                    for x in req.await_args.args[2]["input"][-2:]
                )
            )
            restored = loop.read(self.root / "state.json")
            await loop.loop(self.root, restored, 1)
            action.assert_awaited_once_with(self.root, proceed[0], 1, [])
            self.assertEqual(restored["used"], 1)
            self.assertFalse((self.root / "pending.json").exists())

    async def test_receipt_available_next_turn_before_billing(self):
        c = call("read_page", "src")
        c["arguments"] = json.dumps({"url": "https://example.org/"})
        first = [plan(), c]
        second = [plan("apply", ["E01-02"]), image(1)]
        loop.write(self.root / "turn-01.json", dict(output=first))
        with (
            patch.object(
                loop,
                "request",
                AsyncMock(side_effect=[first, second, second, answer()]),
            ) as req,
            patch.object(
                loop,
                "tool",
                AsyncMock(
                    side_effect=[
                        ({"summary": "示例摘要"}, []),
                        ({"file": "result"}, []),
                    ]
                ),
            ) as action,
        ):
            await loop.loop(self.root, self.s, 0)
            self.assertEqual(action.await_count, 1)
            self.assertIn("E01-02", req.await_args.args[2]["input"][-1]["output"])
            report = (self.root / "研究资料.html").read_text("utf8")
            self.assertIn('href="#E01-02"', report)
            self.assertIn('id="E01-02"', report)
            self.assertIn("待执行", report)
            self.assertIn("待授权，尚未提交", report)
            self.assertNotIn("<test>", report)
            self.assertEqual(len(self.s["decisions"]), 1)
            await loop.loop(self.root, self.s, 1)
            self.assertEqual(self.s["used"], 1)
            self.assertNotIn("reminder_turn", self.s)
            self.assertEqual(self.s["decisions"][-1]["evidence"], ["E01-02"])
            self.assertNotIn("待执行", (self.root / "研究资料.html").read_text("utf8"))
            self.assertNotIn(
                "待授权，尚未提交", (self.root / "研究资料.html").read_text("utf8")
            )
            self.assertIn(
                "固定画面左眼闭合", req.await_args.args[2]["input"][-2]["output"]
            )

    async def test_bad_sources_no_credit(self):
        c = call("search_videos", "1")
        decisions.tag(
            self.s,
            1,
            1,
            c,
            ({"sources": [{"url": "https://example.org/"}], "summary": "简介"}, []),
        )
        decisions.tag(self.s, 1, 2, c, ({"error": "offline"}, []))
        self.s["turn"] = 1
        self.assertEqual(list(self.s["evidence"]), ["E01-01"])
        for ref in ["E01-01", "E01-02", "E99-99"]:
            res = decisions.prepare(self.s, [plan("apply", [ref]), image(1)])
            self.assertIn("error", res[1][0])
            self.assertTrue(res[2][0]["deferred"])
        self.assertIsNone(
            decisions.evidence_type("search_images", {"images": [{}]}, [])
        )
        self.assertIsNone(decisions.evidence_type("read_page", {"error": "no"}, []))
        self.assertEqual(
            decisions.evidence_type("mcp__studio__video_view", {}, [["still", "1"]]),
            "视频抽帧",
        )

    async def test_no_same_batch_evidence_and_mixed_calls(self):
        c = call("search_web", "src")
        calls = [c, plan("apply", ["E01-01"]), image(1)]
        with patch.object(
            loop,
            "tool",
            AsyncMock(return_value=({"summary": "文字", "sources": [{}]}, [])),
        ) as action:
            results = await loop.batch(self.root, self.s, calls)
            self.assertIn("error", results[1][0])
            self.assertTrue(results[2][0]["deferred"])
            action.assert_awaited_once()

    async def test_direct_experiment_no_research_quota(self):
        first = [plan("experiment"), image(1)]
        with (
            patch.object(loop, "request", AsyncMock(side_effect=[first, answer()])),
            patch.object(
                loop, "tool", AsyncMock(return_value=({"file": "x"}, []))
            ) as t,
        ):
            await loop.loop(self.root, self.s, 1)
            t.assert_awaited_once()
            self.assertNotIn("reminder_turn", self.s)
            self.assertEqual(self.s["decisions"][0]["mode"], "experiment")

    async def test_overlong_search_has_actionable_error(self):
        with patch.object(fieldwork, "hosted", AsyncMock()) as api:
            for fn in (fieldwork.web, fieldwork.images):
                data, _ = await fn("a" * 171)
                self.assertIn("170", data["error"])
            api.assert_not_called()
