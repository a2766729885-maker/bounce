"""Local fixtures only. Exercise real FFmpeg and the agent, never a paid API."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
import loop
import video88
import video_agent
import video_models
import video_draft
from api import read, write
from bridge import config, connect
from project import Image
from test_interrupt import runner
from test_loop import answer, call


MINI = "doubao-seedance-2.0-mini"


def action(**overrides):
    args = dict(model=MINI, reason="查看弹跳", prompt="固定镜头，球向右弹跳",
                resolution="480p", ratio="16:9", seconds=4,
                mode="first", images=["image-01.png"], videos=[], beats=[])
    args.update(overrides)
    return dict(call("render_video", 1), arguments=json.dumps(args))


class Dynamic(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pic = self.root/"image-01.png"
        Image.new("RGB",(128,72),"green").save(self.pic)
        self.brief = "做一支 4s TVC"
        cfg = loop.reference.configure(self.brief, [], develop=True)
        self.s = dict(items=[dict(role="user",content=self.brief)], ref=dict(cfg,draft_only=True),
                      used=1,turn=0,status="active",urls=[],video=dict(models=[MINI],required=True))
        self.enterContext(patch.object(video88,"token",return_value="test-only"))
        self.enterContext(patch.object(video88,"models",AsyncMock(return_value=[MINI,"unmapped"])))
        self.enterContext(patch.object(video88,"client",side_effect=AssertionError("network")))

    async def propose(self):
        calls=[action()]
        write(self.root/"turn-01.json",dict(output=calls))
        with (patch.object(loop,"request",AsyncMock(return_value=calls)),
              patch.object(video88,"generate",AsyncMock()) as submit):
            await loop.loop(self.root,self.s,float("inf"))
            submit.assert_not_awaited()
        self.assertEqual(self.s["turn"],0)
        self.assertNotIn("pending_slots",self.s)
        return self.s["pending_video"]["token"]

    async def test_new_projects_only_in_scope(self):
        self.s.pop("video")
        await video_agent.initialize(self.s)
        self.assertEqual(self.s["video"],dict(models=[MINI],required=True))
        self.assertNotIn("未连接视频模型",loop.instructions(self.s))
        self.assertIn("动态视频",loop.instructions(self.s))
        self.assertIn("render_video",str(video_agent.tools(self.s)))
        self.s["items"][0]["content"]="只做分镜，先不生成视频"
        await video_agent.initialize(self.s)
        self.assertFalse(self.s["video"]["required"])
        self.assertEqual(loop.reference.turn_tools(self.s,video_agent.tools(self.s)),[])
        video_agent.feedback(self.s,"继续生成视频")
        self.assertTrue(self.s["video"]["required"])
        for kind in ("offline","study_only"):
            self.s.pop("video",None)
            self.s["ref"][kind]=True
            await video_agent.initialize(self.s)
            self.assertNotIn("video",self.s)
            self.s["ref"][kind]=False

    async def test_price_scope_and_asset_hash(self):
        token=await self.propose()
        self.s["_video_auth"]=token
        Image.new("RGB",(128,72),"blue").save(self.pic)
        with patch.object(video88,"generate",AsyncMock()) as submit:
            await loop.loop(self.root,self.s,float("inf"))
            submit.assert_not_awaited()
        self.assertNotEqual(token,self.s["pending_video"]["token"])
        loop.revise_video(self.root,self.s,"换个方向")
        self.assertNotIn("pending_video",self.s)
        self.assertEqual(self.s["turn"],1)
        self.assertEqual(self.s["items"][-1]["content"],"换个方向")

    async def test_parameters_only_can_stage_without_submission(self):
        self.s["items"][0]["content"]="给产品做一支 TVC，先展示视频生成参数，先不要生成视频"
        await video_agent.initialize(self.s)
        self.assertIn("本地草稿",loop.instructions(self.s))
        self.assertTrue(self.s["video"]["preview"])
        await self.propose()
        self.assertFalse(video_agent.existing(self.root,1))

    async def test_video_draft_is_exact_and_unapproved(self):
        self.s.update(turn=1,boards=[dict(turn=1,cards=[],
            film_beats=[dict(start_s=0,until_s=2.4),dict(start_s=2.4,until_s=4)])])
        calls=[action(beats=[1]),dict(action(beats=[2],mode="text",images=[]),call_id="b")]
        write(self.root/"turn-02.json",dict(output=calls))
        with (patch.object(loop,"request",AsyncMock(return_value=calls)) as model,
              patch.object(video88,"generate",AsyncMock()) as gen,
              patch.object(video88,"material",AsyncMock()) as upload):
            await loop.loop(self.root,self.s,float("inf"))
            saved=read(self.root/"state.json")
            first,last=saved["pending_video"]["plans"]
            self.assertEqual(first["timeline"],[dict(number=1,start=0,end=2.4)])
            self.assertEqual(first["inputs"][0]["file"],"image-01.png")
            self.assertEqual(last["inputs"],[])
            body=video_models.payload(first,["first"])
            self.assertEqual(body["duration"],4)
            for key in ("model","prompt","resolution","ratio","generate_audio"):
                self.assertEqual(first[key],body[key])
            await loop.loop(self.root,saved,float("inf"))
            self.assertEqual(saved["pending_video"],self.s["pending_video"])
            self.pic.unlink()
            saved["_video_auth"]=saved["pending_video"]["token"]
            await loop.loop(self.root,saved,0)
            self.assertIn("无法核对",saved["video_notice"])
            self.assertIn("pending_video",saved)
            gen.assert_not_awaited()
            upload.assert_not_awaited()
            self.assertEqual(model.await_count,1)

    async def test_stop_preserves_same_id_and_skips_new_posts(self):
        await self.propose()
        write(self.root/"v01-01.json",dict(task="original",status="queued"))
        await runner.checkpoint(self.root)
        self.s=read(self.root/"state.json")
        self.assertTrue(self.s["pending_video"]["interrupted"])
        self.s["_video_recovery"]=True
        with patch.object(video88,"generate",AsyncMock(return_value=(dict(resume=True),[]))) as gen:
            await loop.loop(self.root,self.s,0)
            gen.assert_awaited_once_with(self.root,"v01-01",None)
        self.assertTrue(self.s["pending_video"])
        self.assertFalse((self.root/"tool-01-01.json").exists())

    async def test_edited_parameters_need_fresh_approval_and_reach_payload(self):
        old=await self.propose()
        self.s["renders"]=[dict(file=self.pic.name,id="图 1",turn=0)]
        spec=video_draft.catalog(self.root,self.s)
        self.assertTrue(spec["models"][MINI]["audio"])
        change=dict(json.loads(action()["arguments"]),seconds=6,resolution="720p",
                    prompt="固定机位，球静止",ratio="9:16",mode="reference",audio=False)
        payload=dict(action="edit_video",clip=0,edit=change,videoToken=old)
        for bad in [dict(seconds=16),dict(images=["../bad.png"]),dict(prompt=" "),
                    dict(audio="no"),dict(images=[]),dict(model="not-real")]:
            with self.assertRaises(ValueError):
                video_draft.apply(self.root,self.s,dict(payload,edit=dict(change,**bad)))
        video_draft.apply(self.root,self.s,payload)
        new=self.s["pending_video"]["token"]
        self.assertNotEqual(new,old)
        with self.assertRaises(ValueError):
            video_draft.apply(self.root,self.s,payload)
        with patch.object(video88,"generate",AsyncMock(return_value=({"resume":True},[]))) as gen:
            self.s["_video_auth"]=old
            await loop.loop(self.root,self.s,0)
            gen.assert_not_awaited()
            self.s["_video_auth"]=new
            await loop.loop(self.root,self.s,0)
            gen.assert_awaited_once()
            body=video_models.payload(gen.await_args.args[-1],["sample"])
            self.assertEqual(body,dict(model=MINI,prompt=change["prompt"],ratio="9:16",resolution="720p",
                duration=6,generate_audio=False,images=["sample"]))
        self.assertEqual(read(self.root/"turn-01.json")["output"][0]["arguments"],action()["arguments"])

    async def test_defer_then_prepare_next_restore_locally(self):
        token=await self.propose()
        later=[dict(action(mode="text",images=[],prompt="另一段"),call_id="later")]
        self.s["_video_defer"]=token
        write(self.root/"turn-02.json",dict(output=later))
        with (patch.object(loop,"request",AsyncMock(return_value=later)) as model,
              patch.object(video88,"generate",AsyncMock()) as gen):
            await loop.loop(self.root,self.s,0)
            gen.assert_not_awaited()
            self.assertIn("继续做其他独立片段",model.await_args.args[-1]["instructions"])
            self.assertEqual(self.s["turn"],1)
            self.assertEqual(self.s["pending_video"]["plans"][0]["prompt"],"另一段")
            self.assertTrue(read(self.root/"tool-01-01.json")[0]["deferred"])
            video_draft.apply(self.root,self.s,dict(action="restore_video",draftId="1-0",
                videoToken=self.s["pending_video"]["token"]))
            self.assertEqual(len(self.s["pending_video"]["plans"]),2)
            self.assertFalse(self.s["deferred_videos"])
            self.assertFalse(list(self.root.glob("v*.json")))
            await loop.loop(self.root,self.s,0)
            gen.assert_not_awaited()

    async def test_only_selected_segment_runs_and_rest_is_recoverable(self):
        calls=[action(),dict(action(mode="text",images=[],prompt="第二段"),call_id="b")]
        write(self.root/"turn-01.json",dict(output=calls))
        with (patch.object(loop,"request",AsyncMock(side_effect=[calls,answer()])),
              patch.object(video88,"generate",AsyncMock(return_value=({"error":"offline"},[]))) as gen):
            await loop.loop(self.root,self.s,0)
            token=self.s["pending_video"]["token"]
            video_draft.apply(self.root,self.s,dict(action="hold_video",videoToken=token,clip=0))
            self.assertNotEqual(token,self.s["pending_video"]["token"])
            self.s["_video_auth"]=self.s["pending_video"]["token"]
            await loop.loop(self.root,self.s,0)
            gen.assert_awaited_once()
            self.assertEqual(gen.await_args.args[1],"v01-02")
            self.assertNotIn("pending_video",self.s)
            self.assertEqual(len(self.s["deferred_videos"]),1)
            self.assertIn("草稿",self.s["answer"])
            video_draft.apply(self.root,self.s,dict(action="restore_video",draftId="1-0"))
            self.assertEqual(self.s["pending_video"]["plans"][0]["inputs"][0]["file"],self.pic.name)
            self.assertFalse(self.s["deferred_videos"])

    async def test_unknown_post_no_duplicate(self):
        sent=[]
        def broken(req):
            sent.append(req.method)
            raise httpx.ReadError("timeout")
        p=video_agent.approval(self.root,self.s,[action()])["plans"][0]
        with patch.object(video88,"client",lambda:httpx.AsyncClient(transport=httpx.MockTransport(broken))):
            result,_=await video88.generate(self.root,"v01-01",p)
            self.assertTrue(result["unknown"])
            result,_=await video88.generate(self.root,"v01-01",p)
            self.assertIn("error",result)
        self.assertEqual(sent,["POST"])
        self.assertNotIn("test-only",(self.root/"v01-01.json").read_text())

    async def test_no_paying_for_invalid_or_mixed_calls(self):
        for calls in ([action(),call("render_image",2)], [action(seconds=2)], [action(mode="pair")],
                      [action(beat=1,beats=[10])], [action(images=["../user.png"])], [action(model="other")]):
            with self.assertRaises(ValueError):
                video_agent.approval(self.root,self.s,calls)
        self.s["ref"]["draft_only"]=False
        with self.assertRaises(ValueError):
            video_agent.approval(self.root,self.s,[action()])

    async def test_explicit_models_and_modes(self):
        self.assertEqual(len(video_models.MODELS),23)
        for name,m in video_models.MODELS.items():
            a=json.loads(action(model=name,resolution=m.resolutions.split()[0],
                mode="first" if m.endpoints else "reference")["arguments"])
            plan=video_models.plan(self.root,a,[name])
            self.assertEqual(plan["upload"],name not in video88.INLINE)
            body=video_models.payload(plan,["ref.png"])
            self.assertIn("ref.png",str(body))
            self.assertNotIn("digest",body)

    async def test_still_preview_cannot_finish_a_motion_brief(self):
        self.s["turn"]=1
        self.s["edits"]=[dict(file="output/preview.mp4",turn=1,stills_only=True)]
        self.s["renders"]=[dict(file="image-01.png",id="图 1",turn=1)]
        with patch.object(loop,"request",AsyncMock(return_value=answer())) as req:
            await loop.loop(self.root,self.s,0)
            self.assertEqual(req.await_count,2)
        self.assertIn("动态成片未完成",self.s["answer"])
        self.assertEqual(self.s["status"],"answered")
        self.assertFalse(self.s["versions"][-1]["dynamic"])
        self.assertIn("还没有剪出",self.s["video_gap"])

    async def test_real_cut_with_audio_and_review(self):
        token=await self.propose()
        self.s["_video_auth"]=token
        async def local_download(url,target):
            subprocess.run([video88.imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error",
                "-f","lavfi","-i","testsrc2=size=256x144:rate=24","-f","lavfi","-i","sine",
                "-t","4.1","-c:v","libx264","-c:a","aac",str(target)],check=True,timeout=20)
        sent=[]
        def mock(req):
            sent.append(req.method)
            if req.method=="POST":
                body=json.loads(req.content)
                self.assertTrue(body["metadata"]["firstFrame"].startswith("data:image/png"))
                self.assertTrue(body["generate_audio"])
                return httpx.Response(200,json=dict(id="ok",status="queued"))
            return httpx.Response(200,json=dict(id="ok",status="completed",url="https://example.org/sample.mp4"))
        edit=dict(call(video_agent.EDIT,2),arguments=json.dumps(dict(width=256,height=144,
                  fps=24,clips=[dict(file="output/v01-01.mp4",start=.25,seconds=3),
                                dict(file="image-01.png",seconds=1)],out="cut.mp4")))
        async with connect(self.root,{"studio":config()["studio"]}) as reg:
            with (patch.object(video88,"client",lambda:httpx.AsyncClient(transport=httpx.MockTransport(mock))),
                    patch.object(video88,"download",side_effect=local_download),
                    patch.object(loop,"request",AsyncMock(side_effect=[[edit],answer()])) as model):
                await loop.loop(self.root,self.s,0,reg)
                await video88.generate(self.root,"v01-01")
        self.assertEqual(sent,["POST","GET"])
        self.assertEqual(model.await_count,2)
        for item in model.await_args_list:
            self.assertTrue(any(x["type"]=="input_image" for x in item.args[2]["input"][-1]["content"]))
        self.assertTrue(self.s["versions"][-1]["dynamic"])
        edit=self.s["edits"][-1]
        self.assertTrue(edit["verified"]["audio"])
        self.assertEqual(edit["verified"]["seconds"],4)
        self.s["ref"]["target_seconds"]=15
        self.assertIn("15 秒",video_agent.gap(self.s))
        self.assertNotIn("test-only",(self.root/"state.json").read_text(encoding="utf8"))
