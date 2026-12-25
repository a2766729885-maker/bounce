"""Offline checks for the optional, evidence-bound close viewing tool."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch
import loop,reference,rewatch,works,api,decisions,board
from test_board import invoke
from test_loop import answer
from test_players import picture,A
from react_agent import vision


def revisit(**overrides):
    args=dict(source="E00-01",group=1,start_s=4,end_s=5,fps=4,
              question="抬眼先后能否改变拍法？",before="远景看不清先后")
    return invoke(rewatch.NAME,**{**args,**overrides})


class TestRewatch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.s=dict(ref=reference.configure("拍个 15s TVC",[],develop=True),
                    turn=0,used=0,urls=[],items=[dict(role="user",content="拍个 15s TVC")],status="active")
        self.meta=dict(url=A,title="样片",mode="player",player="YouTube",seconds=30,level="视频抽帧")
        self.keys=[vision.cache_preview(picture(i)) for i in range(4)]
        pics=[dict(time=t,preview=self.keys[i]) for i,t in enumerate((1,6,9))]
        initial=works.assemble([(self.meta,pics)],"初看")
        user=invoke("user_media")
        data,pixels=decisions.tag(self.s,0,1,user,initial)
        reference.collect(self.s,0,user,data)
        self.s['items'].append(dict(_visuals=pixels))
        self.sample=[(self.meta,[dict(time=t,preview=self.keys[i])
                                 for i,t in enumerate((4.02,4.26,4.78))])]

    async def test_production_can_choose_then_use_a_window(self):
        self.assertTrue(reference.development.needed(self.s))
        self.assertTrue(reference.reading(self.s))
        self.assertEqual(reference.request_options(self.s)["tool_choice"],"required")
        with patch.object(rewatch.players,"watch",AsyncMock(return_value=self.sample)) as watch:
            call=revisit()
            out=await loop.batch(self.root,self.s,[call])
            self.assertEqual(watch.await_args.kwargs["window"]["fps"],4)
            d,p=decisions.tag(self.s,1,1,call,out[0])
            reference.collect(self.s,1,call,d)
            self.assertEqual(d["rewatch"]["returned"],3)
            self.assertEqual(d["rewatch"]["max_gap"],.52)
            self.assertIn("notes",d)
            self.s["items"].append(dict(_visuals=p))
            b=dict(cards=[],turn=2,timing="第一人先抬头")
            reference.attach_film(self.s,b,"E01-01 1-3")
            self.s["boards"]=[b]
            self.assertEqual(len(b["film_keys"]),3)
            self.assertEqual(rewatch.resolve(self.s,json.loads(revisit(source="E01-01")["arguments"]))[0]["url"],A)
            self.assertEqual(sum(i["type"]=="input_image" for i in api.hydrate(reference.context(self.s),self.root)[-1]["content"]),3)
            self.assertIn("4.02–4.78",b["timing"])

    async def test_no_approval_or_commit_in_same_turn_as_rewatch(self):
        staged=loop.prepare(self.root,self.s,[revisit(),invoke("render_image"),invoke(board.SET)])
        self.assertTrue(staged[2][0]["no_charge"])
        self.assertIn("error",staged[3][0])

    async def test_no_forced_replay_and_study_routing(self):
        self.s["ref"]=reference.configure("只研究这支广告，不用制作广告 "+A,[],develop=True)
        self.assertTrue(reference.on(self.s))
        self.assertTrue(self.s["ref"]["study_only"])
        self.assertFalse(reference.configure("参考这支广告做一支 TVC "+A,[],develop=True)["study_only"])
        with patch.object(loop,"request",AsyncMock(return_value=answer())) as model,\
             patch.object(rewatch.players,"watch",AsyncMock()) as watch:
            await loop.loop(self.root,self.s,0)
            options=model.await_args.args[2]
            self.assertEqual({d["name"] for d in options["tools"]},{"rewatch_film","load_skill"})
            self.assertNotIn("tool_choice",options)
            self.assertIn("复看",options["instructions"])
            watch.assert_not_awaited()

    async def test_only_verified_receipts_and_finite_windows(self):
        with patch.object(rewatch.players,"watch",AsyncMock()) as watch:
            for changes in (dict(source="https://example.com/test"),dict(source="E09-01"),dict(group=2),
                            dict(group=True),dict(start_s=-2),dict(end_s=4),dict(end_s=40),
                            dict(fps=11),dict(fps=0),dict(fps=float("nan")),dict(end_s=18),
                            dict(before=""),dict(question="")):
                d,p=await rewatch.run(self.root,self.s,json.loads(revisit(**changes)["arguments"]))
                self.assertIn("error",d)
                self.assertFalse(p)
            self.s["ref"]["offline"]=True
            d,_=await rewatch.run(self.root,self.s,json.loads(revisit()["arguments"]))
            self.assertIn("禁止联网",d["error"])
            self.s["ref"]["offline"]=False
            self.s["studies"][0]["works"][0]["level"]="播放器页面配图"
            d,_=await rewatch.run(self.root,self.s,json.loads(revisit()["arguments"]))
            self.assertIn("error",d)
            watch.assert_not_awaited()

    async def test_bad_or_unavailable_frames_are_not_evidence(self):
        call=revisit()
        for results in ([], [(dict(note="unavailable"),[])],
                        [(self.meta,[dict(time=1,preview=self.keys[0]),dict(time=9,preview=self.keys[1])])]):
            with patch.object(rewatch.players,"watch",AsyncMock(return_value=results)):
                out=await rewatch.run(self.root,self.s,json.loads(call["arguments"]))
                data,images=decisions.tag(self.s,1,1,call,out)
                self.assertFalse(images)
                self.assertIn("error",data)
                self.assertNotIn("E01-01",self.s["evidence"])
