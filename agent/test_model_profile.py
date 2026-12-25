"""Run with python -B -m unittest test_model_profile test_recovery. No network."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop  # Set up the standalone backend import path.
import actions
import api
import fieldwork
from react_agent import official
from project import Image
from test_recovery import response
from test_loop import answer


class Profiles(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.enterContext(patch.dict(os.environ, {
            "OPENAI_API_KEY": "test", "TVC_INTERRUPT": "", "TVC54W_CHAT_MODEL": "next",
            "TVC54W_IMAGE_HOST_MODEL": "image-host", "TVC54W_IMAGE_MODEL": "image-tool",
            "TVC54W_SEARCH_MODEL": "scout", "TVC54W_REASONING_EFFORT": "off",
            "TVC54W_BACKGROUND": "0", "TVC54W_IMAGE_LIMIT": "8",
        }))
        official.use_project(None)
        mock = self.enterContext(patch.object(api.httpx, "AsyncClient"))
        self.client = mock.return_value.__aenter__.return_value = AsyncMock()
        self.client.post.return_value = response({
            "status": "completed", "model": "resolved", "id": "resp_test", "output": answer(),
        })

    def test_defaults_and_project_snapshot(self):
        with patch.dict(os.environ, {}, clear=True):
            official.use_project(None)
            defaults = official.profile()
            self.assertEqual(defaults.options("chat"), {
                "model":"gpt-6.3-astra", "reasoning":{"effort":"high"}, "background":True,
            })
            self.assertEqual(defaults.image, "gpt-image-2")
            self.assertEqual(defaults.search_model, defaults.model)
            self.assertEqual(defaults.image_host_model, defaults.model)
            self.assertEqual(official.image_limit(), 8)
        official.use_project(None)
        saved = official.profile().snapshot()
        self.assertNotIn("OPENAI_API_KEY", saved)
        official.use_project({"model":"old", "effort":"medium", "image":"old-image", "tools":[]})
        self.assertEqual(official.profile().options("image")["model"], "old")
        self.assertEqual(official.profile().options("search"), {"model":"old", "reasoning":{"effort":"medium"}})
        with patch.dict(os.environ, TVC54W_CHAT_MODEL="newer", TVC54W_BACKGROUND="1", TVC54W_IMAGE_LIMIT="3"):
            official.use_project(saved)
            self.assertEqual(official.profile().snapshot(), saved)

    def test_attachment_boundaries(self):
        for value in ("1", "16"):
            with patch.dict(os.environ, TVC54W_IMAGE_LIMIT=value):
                official.use_project(None)
                self.assertEqual(official.image_limit(), int(value))
        for value in ("0", "17", "no"):
            with patch.dict(os.environ, TVC54W_IMAGE_LIMIT=value):
                with self.assertRaisesRegex(ValueError, "TVC54W_IMAGE_LIMIT"):
                    official.use_project(None)

    async def test_eight_images_reach_tool_in_order_and_ninth_is_refused(self):
        files = [f"image-{i:02d}.png" for i in range(1, 10)]
        for i, name in enumerate(files):
            Image.new("RGB", (4,4), (i,0,0)).save(self.root/name)
        self.client.get.return_value = response({"data":[{"id":"image-host"}, {"id":"image-tool"}]})
        def call(files):
            args = dict(prompt="test", ratio="16:9", reference="|".join(files))
            return dict(name="render_image", arguments=json.dumps(args))
        await actions.tool(self.root, call(files[:8]), 10, [])
        submitted = self.client.post.await_args.kwargs["json"]
        pictures = [x for x in submitted["input"][0]["content"] if x["type"] == "input_image"]
        self.assertEqual(len({x["image_url"] for x in pictures}), 8)
        self.assertEqual(api.read(self.root/"image-10.json")["image_settings"]["references"], files[:8])
        failed, _ = await actions.tool(self.root, call(files), 11, [])
        self.assertIn("8", failed["error"])
        self.client.post.assert_awaited_once()

    async def test_isolated_parallel_profiles(self):
        async def read_project(model):
            official.use_project(dict(model=model, effort="high", image="image"))
            await asyncio.sleep(0)
            return official.profile().model
        self.assertEqual(await asyncio.gather(read_project("a"), read_project("b")), ["a","b"])

    async def test_no_image_dependency_for_chat_and_no_poll_on_sync_completion(self):
        self.client.get.return_value = response({"data":[{"id":"next"}]})
        for _ in range(2):
            self.assertEqual(await api.request(self.root, "turn-01", {"input":"test"}), answer())
        self.client.get.assert_awaited_once_with("models")
        self.client.post.assert_awaited_once()
        body = self.client.post.await_args.kwargs["json"]
        self.assertEqual(body, {"model":"next", "input":"test", "store":False})
        record = api.read(self.root/"turn-01.json")
        self.assertEqual(record["requested_model"], "next")
        self.assertEqual(record["returned_model"], "resolved")
        self.assertFalse(record["background"])

    async def test_separate_image_host_tool_and_search(self):
        self.client.get.return_value = response({"data":[{"id":"image-host"}, {"id":"image-tool"}]})
        call = dict(name="render_image", arguments=json.dumps(dict(reference="", prompt="test", ratio="16:9")))
        await actions.tool(self.root, call, 1, [])
        submitted = self.client.post.await_args.kwargs["json"]
        self.assertEqual(submitted["model"], "image-host")
        self.assertEqual(submitted["tools"][0]["model"], "image-tool")
        self.assertNotIn("reasoning", submitted)
        self.assertEqual(api.read(self.root/"image-01.json")["image_settings"]["model"], "image-tool")
        with patch.object(fieldwork.reading, "hosted_enabled", return_value=True):
            await fieldwork.hosted("web","studio light")
        search = self.client.post.await_args.kwargs["json"]
        self.assertEqual(search["model"], "scout")
        self.assertNotIn("reasoning", search)
        self.assertNotIn("background", search)

    async def test_unavailable_pinned_model_is_never_replaced(self):
        official.use_project(dict(model="old", effort="high", image="old-image"))
        self.client.get.return_value = response({"data":[{"id":"next"}]})
        with self.assertRaisesRegex(RuntimeError, "old"):
            await api.request(self.root, "turn-01", {"input":"test"})
        self.client.post.assert_not_awaited()
