"""Stop a real CLI loop using local fakes for the model, images and cancel endpoint."""
import asyncio
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop
from api import write, read
from test_loop import answer

spec = importlib.util.spec_from_file_location(
    "tvc_runner", Path(__file__).resolve().parents[1]/"server"/"tvc_runner.py"
)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class Stop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.key = "7"*32
        self.root = self.base/"runs"/self.key
        self.signal = self.base/"stop"
        self.enterContext(patch.object(loop,"ROOT",self.base))
        self.enterContext(patch.object(loop.official,"configure"))
        self.enterContext(patch.object(loop.official,"enabled",return_value=True))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))

    def launch(self,*args):
        async def execute(root,state,limit):
            await runner.run(root,loop.execute(root,state,limit),self.signal)
        with patch.object(sys,"argv",["loop.py",*args]):
            loop.main(execute)

    def test_stop_mid_research_then_correct_same_project(self):
        from test_reference import query
        async def model(root,name,body,**kwargs):
            write(root/(name+".json"),dict(output=[query()],status="completed"))
            return [query()]
        async def searching(*a,**kw):
            self.signal.touch()
            await asyncio.sleep(10)
            self.fail("research continued")
        with patch.object(loop,"request",side_effect=model), patch.object(loop.reference.works,"find",side_effect=searching):
            self.launch("--new-id",self.key,"--brief","做一支 15s TVC","--images","unlimited")
        s = read(self.root/"state.json")
        self.assertEqual(s["status"],"stopped")
        self.assertEqual(s["interruption"]["previous"],"做一支 15s TVC")
        self.assertEqual(s["turn"],1)
        self.signal.unlink()
        with patch.object(loop,"request",AsyncMock(return_value=answer())) as new:
            self.launch("--run",self.key,"--reply","改为 30 秒")
        self.assertEqual(new.await_args.args[1],"turn-02")
        self.assertEqual(new.await_args.args[2]["input"][-1]["content"],"改为 30 秒")
        self.assertEqual(read(self.root/"state.json")["status"],"answered")

    def test_pending_mixed_batch(self):
        self.root.mkdir(parents=True)
        write(self.root/"state.json",dict(turn=3,used=1,status="active",pending_slots=[1,2],
              items=[dict(role="user",content="改场景")],pending_board={},versions=[{"id":1}]))
        write(self.root/"pending.json",[])
        write(self.root/"turn-04.json",dict(status="completed",output=[]))
        write(self.root/"image-01.json",dict(task="resp_old"))
        write(self.root/"image-02.json",dict(status="completed",output=[{"file":"image-02.png"}]))
        (self.root/"image-02.png").write_bytes(b"already saved")
        write(self.root/"image-03.json",dict(task="resp_running"))
        write(self.root/"image-04.json",dict(started=1))
        with patch.object(runner,"cancel_background",AsyncMock(side_effect=["cancelled","unknown"])) as remote:
            asyncio.run(runner.checkpoint(self.root))
        self.assertEqual(remote.await_count,2)
        self.assertEqual(remote.await_args_list[0].args[0]["task"],"resp_running")
        state=read(self.root/"state.json")
        self.assertEqual(state["interruption"],dict(previous="改场景",saved=["image-02.png"],cancelled=1,unknown=1))
        self.assertEqual(state["versions"],[{"id":1}])
        self.assertEqual(state["used"],4)
        self.assertEqual(state["turn"],4)
        self.assertNotIn("pending_board",state)
        self.assertFalse((self.root/"pending.json").exists())
        self.assertTrue((self.root/"image-02.png").is_file())

    def test_stop_before_first_call(self):
        self.signal.touch()
        with patch.object(loop,"request",AsyncMock()) as model:
            self.launch("--new-id",self.key,"--brief","测试 TVC")
        model.assert_not_awaited()
        s=read(self.root/"state.json")
        self.assertEqual(s["status"],"stopped")
        self.assertTrue(s["initializing"])

    def test_only_recorded_id_can_be_cancelled(self):
        import httpx
        url="https://api.openai.com/v1/responses/resp_running/cancel"
        client=AsyncMock()
        client.post.return_value=httpx.Response(200,request=httpx.Request("POST",url),
                                              json=dict(id="resp_running",status="cancelled"))
        with patch.dict(os.environ,OPENAI_API_KEY="mock"), patch.object(runner.httpx,"AsyncClient") as factory:
            factory.return_value.__aenter__.return_value=client
            for task in ["","../other","resp_id?bad"]:
                self.assertEqual(asyncio.run(runner.cancel_background(dict(task=task))),"unknown")
            client.post.assert_not_awaited()
            self.assertEqual(asyncio.run(runner.cancel_background(dict(task="resp_running"))),"cancelled")
            self.assertEqual(client.post.await_args.args,(url,))
            client.post.side_effect=httpx.ConnectError("unavailable")
            self.assertEqual(asyncio.run(runner.cancel_background(dict(task="resp_other"))),"unknown")
