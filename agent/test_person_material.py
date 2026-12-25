"""Offline replay of an actor reference request, including the old static review."""
import asyncio
import json
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import person_material
import video_draft
from project import Image
from react_agent import vision
from test_loop import call
from test_video import action
from test_video_question import message


EARLY = "演员的动态画面需要你上传可用于这支广告的本人影像；我会先准备分镜。"
ASK = "还差人物素材。请上传一张或几张你有权用于本次制作的演员照片。"


class PersonMaterial(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base/"runs"/("e"*32)
        self.root.mkdir(parents=True)
        self.enterContext(patch.object(loop,"ROOT",self.base))
        self.enterContext(patch.object(loop.official,"configure"))
        self.enterContext(patch.object(loop.official,"enabled",return_value=True))
        self.enterContext(patch.object(vision,"CACHE",self.base/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch.object(loop,"refresh_research",AsyncMock()))
        self.model = self.enterContext(patch.object(loop,"request",AsyncMock()))
        self.submit = self.enterContext(patch("video88.generate",new_callable=AsyncMock))
        self.upload = self.enterContext(patch("video88.material",new_callable=AsyncMock))
        self.photo = self.base/"actor.png"
        Image.new("RGB",(360,420),"orange").save(self.photo)
        brief="给品牌做 15 秒 TVC"
        self.s=dict(turn=3,used=0,status="active",urls=[],items=[dict(role="user",content=brief)],
                    video=dict(required=True,models=["doubao-seedance-2.0-mini"]),
                    ref=dict(loop.reference.configure(brief,[],develop=True),draft_only=True,cast_focus=True))
        self.book=dict(turn=6,cards=[dict(key="p",role="人物",file="assets/public.jpg")],
                       film_beats=[dict(start_s=0,until_s=4,asset_cards=[1])])

    def tearDown(self):
        self.upload.assert_not_awaited()
        self.submit.assert_not_awaited()

    def reply(self, text, path=None):
        argv=["loop.py","--run",self.root.name,"--reply",text]
        if path:
            argv.extend(["--asset",str(path)])
        resume=AsyncMock()
        with patch.object(sys,"argv",argv):
            loop.main(resume)
        resume.assert_awaited_once()
        return resume.await_args.args[1]

    def test_notice_during_tool_then_wait_without_review(self):
        self.model.side_effect=[message(EARLY)+[call("inspect_brief",1)],message("分镜已完成，等待素材。")]

        async def run_tool(*args, **kwargs):
            snapshot=loop.read(self.root/"state.json")
            self.assertEqual(snapshot["person_notice"]["turn"],4)
            self.assertEqual(snapshot["status"],"active")
            self.assertNotIn("material_gap",snapshot)
            return [({},[])]

        with patch.object(loop,"batch",side_effect=run_tool):
            asyncio.run(loop.loop(self.root,self.s,0))
        self.assertEqual((self.s["status"],self.s["turn"]),("answered",5))
        self.assertEqual(person_material.waiting(self.s)["kind"],"person")
        self.assertIn("待补人物素材",self.model.await_args.args[2]["instructions"])
        self.assertNotIn("person_notice",self.s)
        self.assertNotIn("versions",self.s)
        self.assertNotIn("video_reminder",self.s)
        self.assertFalse((self.root/"交付.md").exists())
        asyncio.run(loop.loop(self.root,self.s,0))
        self.assertEqual(self.model.await_count,2)

    def test_legacy_resume_preserves_board_and_reaches_only_video_approval(self):
        self.s.update(status="review",turn=20,used=5,boards=[self.book],
                      answer=ASK,video_gap="还没有剪出动态成片",video_reminder="还没有剪出动态成片",
                      versions=[dict(id=1,dynamic=False,answer=ASK)],current_version=1)
        before=copy.deepcopy(self.s)
        self.assertEqual(person_material.waiting(self.s)["kind"],"person")
        self.assertEqual(self.s,before)
        loop.write(self.root/"state.json",self.s)
        resumed=self.reply("请核对我补充的人物照片，沿用已有方案继续制作。视频生成前先给我确认。",self.photo)
        self.assertEqual((resumed["turn"],resumed["used"],resumed["status"]),(20,5,"active"))
        for key in ("revision","video_feedback_turn","video_question","video_reminder","video_gap",
                    "material_gap","_video_auth","pending_video","person_notice"):
            self.assertNotIn(key,resumed)
        self.assertEqual(resumed["boards"],before["boards"])
        self.assertEqual(resumed["versions"],before["versions"])
        self.assertEqual(resumed["ref"]["assets"],["assets/actor.png"])
        self.assertEqual(resumed["evidence"]["E00-01"]["media"][0]["level"],"用户图片")
        self.assertEqual(loop.guidance.build(resumed)[1]["phase"],"在线制作")
        self.model.return_value=[action(mode="reference",images=["assets/actor.png"],beats=[1])]
        asyncio.run(loop.loop(self.root,resumed,0))
        body=self.model.await_args.args[2]
        self.assertEqual(body["input"][-1]["content"][-1]["type"],"input_image")
        self.assertIn("assets/actor.png",body["instructions"])
        self.assertIn("render_video",[t["name"] for t in body["tools"]])
        self.assertEqual(resumed["pending_video"]["plans"][0]["inputs"][0]["file"],"assets/actor.png")
        catalog=video_draft.catalog(self.root,resumed)
        self.assertEqual(catalog["advice"][0]["warnings"],[])
        self.assertEqual(catalog["advice"][0]["attachments"][0]["role"],"人物")
        self.model.assert_awaited_once()

    def test_late_portrait_can_drive_a_new_frame_and_its_review(self):
        self.s.update(boards=[dict(turn=6,cards=[],film_beats=[
            dict(start_s=0,until_s=4,asset_cards=[],product_visible=False,adapt="演员在窗边")])],turn=18,
            status="answered",answer=ASK,material_gap=dict(kind="person"),video_question=True)
        loop.write(self.root/"state.json",self.s)
        resumed=self.reply("先看主角试帧",self.photo)
        from test_board import invoke
        frame=invoke("render_image",reason="首镜核对长相",prompt="演员在窗边",layer="镜头画面",
                     ratio="16:9",cards=[],reference="",beats=[1],person_use="对照外观",product_visible=False)
        self.model.return_value=[frame]
        asyncio.run(loop.loop(self.root,resumed,0))
        # No paid render. Check the actual approval payload and the comparison references.
        payload=loop.read(self.root/"pending.json")[0]
        args=json.loads(payload["arguments"])
        self.assertEqual((args["reference"],args["cards"]),("assets/actor.png",[1]))
        loop.reference.register_portraits(resumed)
        book=resumed["boards"][-1]
        self.assertEqual(len(book["cards"]),1)
        self.assertEqual(book["cards"][0]["role"],"人物")
        Image.new("RGB",(360,420),"green").save(self.root/"image-01.png")
        checked,pics=loop.board.observe(self.root,resumed,[payload],
            [({"file":"image-01.png"},[["image","key"]])],19)[0]
        self.assertEqual(checked["comparison"]["person_use"],"对照外观")
        self.assertEqual(pics[0][1],book["cards"][0]["key"])

    def test_invalid_upload_keeps_hold_and_text_can_change_scope(self):
        self.s.update(boards=[self.book],turn=18)
        self.model.return_value=message(ASK)
        asyncio.run(loop.loop(self.root,self.s,0))
        self.model.assert_awaited_once()
        self.photo.write_bytes(b"bad")
        with self.assertRaises(SystemExit),patch.object(sys,"stderr"):
            self.reply("继续",self.photo)
        self.assertEqual(loop.read(self.root/"state.json"),self.s)
        self.assertFalse((self.root/"assets/actor.png").exists())
        state=self.reply("先不生成视频，只做分镜")
        self.assertFalse(state["video"]["required"])
        self.assertNotIn("material_gap",state)
        self.assertNotIn("person_material",state)
        self.assertNotIn("video_question",state)

    def test_explicit_marker_and_non_requests(self):
        self.assertTrue(person_material.request("**待补人物素材**\n第 1 段需要正脸照。",3))
        for text in ("请上传商品照片。","不需要你上传人物照片。","人物素材可选，你可以上传演员照片。",
                     "提交前请确认演员肖像授权。","已有演员照片，不用上传。","请选择人物或商品。"):
            self.assertIsNone(person_material.request(text,2),text)
        self.s.update(status="review",answer=ASK)
        self.assertIsNone(person_material.waiting(self.s))
        self.s.update(video_gap="动态未完成",material_gap=dict(turn=3,reason="商品"))
        self.assertIsNone(person_material.waiting(self.s))
        self.s.pop("material_gap")
        self.s["video"]["required"]=False
        self.assertIsNone(person_material.waiting(self.s))
