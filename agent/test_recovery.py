"""Local transport failures only. A known response ID must never cause another POST."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import loop
import api
from test_loop import answer


def response(data, status=200):
    return httpx.Response(status, json=data, request=httpx.Request("GET", "https://example.org"))


class Recovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "turn-06.json"
        self.body = {"input": "test"}
        self.hash = hashlib.sha256(json.dumps(self.body, sort_keys=True).encode()).hexdigest()
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="fake", TVC_INTERRUPT=""))
        self.enterContext(patch.object(api.asyncio, "sleep", AsyncMock()))
        factory = self.enterContext(patch.object(api.httpx, "AsyncClient"))
        self.client = factory.return_value.__aenter__.return_value = AsyncMock()
        self.meta = response({"data": [{"id": api.official.CHAT}, {"id": api.official.IMAGE}]})
        self.done = response({"status":"completed", "model":"fake", "output":answer()})

    async def request(self):
        return await api.request(self.root, "turn-06", self.body)

    async def test_guidance_is_local_only_and_replay_keeps_original_trace(self):
        trace=dict(phase="看片",skills=[dict(name="tvc-direction",chapter="看片",origin="auto")])
        self.client.get.side_effect = [self.meta,self.done]
        self.client.post.return_value = response({"id":"resp_trace"})
        await api.request(self.root,"turn-06",self.body,skill_trace=trace)
        self.assertEqual(api.read(self.path)["guidance"],trace)
        self.assertNotIn("guidance",self.client.post.await_args.kwargs["json"])
        self.assertNotIn("skill_trace",self.client.post.await_args.kwargs["json"])
        await api.request(self.root,"turn-06",self.body,skill_trace={})
        self.assertEqual(api.read(self.path)["guidance"],trace)
        self.client.post.assert_awaited_once()

    async def test_retry_only_before_connection(self):
        self.client.get.side_effect = [self.meta, self.done]
        self.client.post.side_effect = [
            httpx.ConnectTimeout("test"), httpx.ConnectError("test"), response({"id":"resp_ok"})]
        self.assertEqual(await self.request(), answer())
        self.assertEqual(self.client.post.await_count, 3)
        self.assertEqual(api.read(self.path)["task"], "resp_ok")
        self.assertEqual(await self.request(), answer())
        self.assertEqual(self.client.post.await_count, 3)

    async def test_exhausted_connection_retries(self):
        self.client.get.return_value = self.meta
        self.client.post.side_effect = httpx.ConnectTimeout("test")
        with self.assertRaises(httpx.ConnectTimeout):
            await self.request()
        self.assertEqual(self.client.post.await_count, 3)
        self.assertTrue(api.read(self.path)["not_sent"])

    async def test_ambiguous_loss_requires_explicit_recovery(self):
        self.client.get.return_value = self.meta
        self.client.post.side_effect = httpx.ReadTimeout("test")
        with self.assertRaises(httpx.ReadTimeout):
            await self.request()
        self.assertEqual(api.read(self.path)["transport"], "ReadTimeout")
        with self.assertRaisesRegex(RuntimeError, "提交状态未知"):
            await self.request()
        self.client.post.assert_awaited_once()

    async def test_poll_without_recreation(self):
        api.write(self.path, dict(hash=self.hash, task="resp_known"))
        self.client.get.side_effect = [httpx.ReadTimeout("test"), response({"status":"in_progress"}), self.done]
        self.assertEqual(await self.request(), answer())
        self.client.post.assert_not_awaited()
        self.assertEqual(self.client.get.await_count, 3)
        for call in self.client.get.await_args_list:
            self.assertEqual(call.args, ("responses/resp_known",))

    async def test_missing_remote_id_after_poll(self):
        api.write(self.path, dict(hash=self.hash, task="resp_expired"))
        self.client.get.return_value = response({}, 404)
        with self.assertRaises(httpx.HTTPStatusError):
            await self.request()
        self.assertEqual(api.read(self.path)["lookup_http"], 404)
        self.client.post.assert_not_awaited()

    async def test_legacy_unknown_receipt_is_not_blindly_replayed(self):
        api.write(self.path, dict(hash=self.hash, client_id="original", started=10))
        with self.assertRaisesRegex(RuntimeError, "提交状态未知"):
            await self.request()
        self.client.post.assert_not_awaited()
        self.assertEqual(api.read(self.path)["client_id"], "original")
