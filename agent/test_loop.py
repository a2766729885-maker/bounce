"""Offline tests. No credentials, HTTP, or paid generation."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop


def call(name, n):
    return {"type": "function_call", "name": name, "arguments": "{}", "call_id": str(n)}


def answer():
    return [
        {"type": "message", "content": [{"type": "output_text", "text": "本轮完成"}]}
    ]


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.state = dict(
            items=[dict(role="user", content="测试")],
            used=0,
            turn=0,
            status="active",
            urls=[],
        )

    async def test_no_mandatory_tools(self):
        with (
            patch.object(loop, "request", AsyncMock(return_value=answer())),
            patch.object(loop, "tool", AsyncMock()) as action,
        ):
            await loop.loop(self.root, self.state, 0)
            action.assert_not_awaited()
            self.assertEqual(self.state["answer"], "本轮完成")

    async def test_wait_then_resume(self):
        self.state["reminder_turn"] = 1
        self.state["turn"] = 1
        steps = [[call("render_image", 1)], [call("render_image", 1)], answer()]
        with (
            patch.object(loop, "request", AsyncMock(side_effect=steps)),
            patch.object(loop, "tool", AsyncMock(return_value=({}, []))) as action,
        ):
            await loop.loop(self.root, self.state, 0)
            self.assertTrue((self.root / "pending.json").exists())
            action.assert_not_awaited()
            await loop.loop(self.root, self.state, 1)
            action.assert_awaited_once()
            self.assertEqual(self.state["used"], 1)
            self.assertFalse((self.root / "pending.json").exists())
            self.assertEqual(self.state["items"][-1]["call_id"], "1")

    async def test_zero_new_images_does_not_block_other_tools(self):
        self.state["used"] = 2
        with (
            patch.object(
                loop,
                "request",
                AsyncMock(side_effect=[[call("view_image", 1)], answer()]),
            ),
            patch.object(loop, "tool", AsyncMock(return_value=({}, []))) as action,
        ):
            await loop.loop(self.root, self.state, 0)
            action.assert_awaited_once()
            self.assertEqual(self.state["status"], "answered")
            self.assertEqual(self.state["used"], 2)

    async def test_cannot_exceed_cap(self):
        self.state["used"] = 6
        with patch.object(
            loop,
            "request",
            AsyncMock(side_effect=[[call("render_image", 1)], answer()]),
        ):
            await loop.loop(self.root, self.state, 6)
            self.assertIn("error", json.loads(self.state["items"][-1]["output"]))

    async def test_missing_reference_prevents_post(self):
        self.state.update(turn=1, reminder_turn=1)
        c = call("render_image", 1)
        c["arguments"] = json.dumps(
            {"ratio": "16:9", "reference": "image-03.png", "prompt": "test"}
        )
        with (
            patch.object(loop, "request", AsyncMock(side_effect=[[c], answer()])),
            patch("actions.request", AsyncMock()) as send,
        ):
            await loop.loop(self.root, self.state, 6)
            send.assert_not_awaited()

    async def test_same_task_no_repeat(self):
        self.state.update(turn=1, reminder_turn=1)
        with patch.object(
            loop, "tool", AsyncMock(return_value=({"file": "test"}, []))
        ) as action:
            for _ in range(2):
                await loop.batch(self.root, self.state, [call("render_image", 1)])
            action.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
