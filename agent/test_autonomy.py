"""W: real loop / offline fixtures. No provider, user project or paid approval required."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch

import loop,autonomy,reference,board,works,video88,video_inputs,visual_plan
from react_agent import vision
from test_board import invoke
import test_guided
from test_reference import query
from test_shot_design import film,CLIP
from test_user_choices import ask
from test_loop import answer
from test_video import action, MINI
from project import Image


def project(text="给球鞋做一支15秒广告"):
    return dict(ref=autonomy.configure(text,[]),turn=0,status="active",used=0,urls=[],
                items=[dict(role="user",content=text)])


def proposal(cards=None):
    return invoke(board.SET,direction="两人错拍",insight="暂未验证运动",timing="连续表演",timing_from=0,
        design=dict(subject="球鞋",cast="黑色上衣",setting="地板",lighting="暖白光",sound="静音",open="是否能看清"),
        cards=cards or [],production_route=dict(mode="整段生成",plan="一次表演"),
        film_beats=[dict(start_s=0,until_s=4,adapt="球落地",camera="固定",edit="连续",
                         transfer="自主设计",finding=0,asset_cards=list(range(1,len(cards or [])+1)))])


def drawing(ref=""):
    return invoke("render_image",prompt="测试关系",reason="试图",reference=ref,ratio="16:9",
                  cards=[],beats=[],person_use="不涉及",product_visible=False)


def example():
    return works.assemble([(dict(title="动作",level="摄影候选",url=test_guided.URL),
             [test_guided.Guided.static("red"),test_guided.Guided.static("blue")])],"哪种影子关系？")


def look():
    return invoke(reference.ASK,question="只选影子的关系，暂不定置景。你喜欢哪种？",
          options=[dict(source="E01-01",number=n,title=name,change="只借位置") for n,name in [(2,"左右"),(1,"前后")]])


class OpenLoop(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("network")))
        self.send=self.enterContext(patch.object(video88,"generate",AsyncMock(side_effect=AssertionError("submit"))))
        self.model=self.enterContext(patch.object(loop,"request",AsyncMock()))

    def tearDown(self):
        self.send.assert_not_awaited()

    async def test_language_scope_and_dynamic_tools(self):
        for text in ["给这个品牌做一支广告，时长15秒","给这个品牌做一支15秒的广告","做个15s TVC"]:
            s=project(text)
            self.assertTrue(s["ref"]["film"])
            self.assertEqual(s["ref"]["target_seconds"],15)
        s=project("做张海报")
        defs=autonomy.tools(s,loop.TOOLS)
        self.assertFalse(s["ref"]["film"])
        with patch.object(video88,"token",return_value="fake"),patch.object(video88,"models",AsyncMock(return_value=[MINI])):
            await autonomy.scope(s,[invoke(autonomy.SCOPE,goal="视频草稿",seconds=12)])
        self.assertIn("render_video",[x["name"] for x in autonomy.available(s,defs)])
        self.assertTrue(s["video"]["preview"])
        await autonomy.scope(s,[invoke(autonomy.SCOPE,goal="静态或讨论",seconds=0)])
        self.assertNotIn("render_video",[x["name"] for x in autonomy.available(s,defs)])

    async def test_studio_manifest_resume_same_tools(self):
        s=project("做一支15秒的广告")
        self.model.side_effect=[[ask()],[drawing()]]
        async with loop.connect(self.root) as reg:
            await loop.loop(self.root,s,0,reg)
            saved=loop.read(self.root/"config.json")
            self.assertIn("model",saved)
            self.assertIn("mcp__studio__edit_timeline",[t["name"] for t in saved["tools"]])
            reference.select(s,1,"试一下")
            await loop.loop(self.root,s,0,reg)
        start,end=[call.args[2] for call in self.model.await_args_list]
        self.assertEqual(start["tools"],end["tools"])
        self.assertNotIn("tool_choice",end)
        self.assertEqual(s["pending_slots"],[1])
        for tool in saved["tools"]:
            if tool.get("strict"):
                schema=tool["parameters"]
                self.assertEqual(set(schema["properties"]),set(schema["required"]),tool["name"])

    def test_replay_five_real_attachments(self):
        import os
        fixture = os.getenv("BOUNCE_ATTACHMENTS_FIXTURE")
        if not fixture:
            self.skipTest("Optional local replay fixture is not configured")
        root = Path(fixture).resolve()
        old = root.parents[1]
        if not (root/"state.json").exists():
            self.skipTest("未安装原始项目")
        self.enterContext(patch.object(vision,"CACHE",old/"backend"/".references"))
        s=loop.read(root/"state.json")
        s["ref"].update(autonomous=True)
        s["person_material"]={}
        # Check the same five distinct inputs in a temporary workspace, never submit a job.
        target=self.root/"assets"
        target.mkdir()
        original=s["boards"][-1]
        indexes=[7,2,3,5,6]
        for i in indexes:
            c=original["cards"][i-1]
            (self.root/c["file"]).write_bytes((root/c["file"]).read_bytes())
        call=drawing()
        args=json.loads(call["arguments"])
        args.update(cards=indexes,beats=[4,5],person_use="对照外观")
        call["arguments"]=json.dumps(args)
        visual_plan.bind(self.root,s,call,original)
        request=json.loads(call["arguments"])
        self.assertEqual(request["prompt"],args["prompt"])
        self.assertEqual(request["reference"].split("|"),[original["cards"][i-1]["file"] for i in indexes])

    async def test_early_image_approval_without_board(self):
        s=project()
        self.model.side_effect=[[drawing()]]
        with patch.object(loop,"tool",AsyncMock()) as gen:
            await loop.loop(self.root,s,0)
            gen.assert_not_awaited()
        self.assertEqual(s["pending_slots"],[1])
        self.assertEqual(s["used"],0)
        req=self.model.await_args.args[2]
        self.assertNotIn("tool_choice",req)
        self.assertTrue({"render_image","find_references","load_skill","ask_choice","ask_look","set_reference_board"} <= {x["name"] for x in req["tools"]})
        self.assertNotIn("先用 study_reference 单独记录",req["instructions"])

    def test_caption_keeps_role_after_reorder(self):
        text="推近"+video_inputs._captions([(2,"按制作卡取用「只借外套的剪裁」")])
        self.assertEqual(video_inputs.update_captions(text,["a","b"],["b","a"]),
                         "推近\n参考图1按制作卡取用「只借外套的剪裁」。")
        self.assertEqual(video_inputs.update_captions(text,["a","b"],["a"]),"推近")

    async def test_human_question_waits_and_free_reply(self):
        s=project()
        self.model.side_effect=[[ask(),drawing()],answer()]
        await loop.loop(self.root,s,100)
        self.assertEqual(s["status"],"choosing")
        self.assertEqual(s["used"],0)
        self.assertFalse(visual_plan.confirmed(s))
        reference.select(s,None,"我想把主角换成球")
        await loop.loop(self.root,s,0)
        self.assertIn("主角换成球",self.model.await_args.args[2]["instructions"])
        self.assertTrue(visual_plan.confirmed(s))

    async def test_aesthetic_choice_survives_chat_and_delegation(self):
        s=project()
        self.model.side_effect=[[ask("画面方向")],answer()]
        await loop.loop(self.root,s,0)
        self.assertEqual(s["status"],"choosing")
        tool=next(x for x in self.model.await_args.args[2]["tools"] if x["name"]=="ask_choice")
        self.assertIn("画面方向",tool["parameters"]["properties"]["topic"]["enum"])
        reference.select(s,0,"保留刚才的场景")
        await loop.loop(self.root,s,0)
        self.assertIn("保留刚才的场景",self.model.await_args.args[2]["instructions"])
        self.assertFalse(visual_plan.confirmed(s))

    async def test_reference_selection_is_contextual_and_verified(self):
        s=project()
        self.model.side_effect=[[query()],[look()],[drawing("E01-01#2")]]
        with patch.object(works,"find",AsyncMock(return_value=example())):
            await loop.loop(self.root,s,0)
            self.assertEqual(s["turn"],2)
            self.assertEqual(s["look"]["options"][0]["number"],2)
            self.assertIn("暂不定置景",s["look"]["question"])
            reference.select(s,[1],"只借位置")
            await loop.loop(self.root,s,0)
        self.assertIn("E01-01 图2",self.model.await_args.args[2]["instructions"])
        args=json.loads(loop.read(self.root/"pending.json")[0]["arguments"])
        self.assertTrue(args["reference"].startswith("assets/visual-"))
        self.assertEqual(args["prompt"],"测试关系")
        self.assertTrue((self.root/args["reference"]).is_file())
        self.assertEqual(s["used"],0)
        self.assertTrue(loop.prepare(self.root,s,[drawing("E01-01#4")])[1][0]["not_sent"])

    async def test_primary_film_still_goes_to_user(self):
        s=project()
        self.model.side_effect=[[query()],[ask()]]
        with patch.object(works,"find",AsyncMock(return_value=film("短片",CLIP,15))):
            await loop.loop(self.root,s,0)
        self.assertEqual(s["look"]["pool"],"films")
        reference.select(s,1,"保留节奏")
        await loop.loop(self.root,s,0)
        self.assertEqual(s["look"]["topic"],"创意方向")
        self.assertIn("render_image",[t["name"] for t in self.model.await_args.args[2]["tools"]])

    async def test_plan_before_approval_not_before_exploration(self):
        s=project("做一支4秒广告")
        s["video"]=dict(models=[MINI],required=True)
        self.assertIn("ask_choice",loop.prepare(self.root,s,[proposal()])[1][0]["error"])
        self.model.side_effect=[[ask()],[proposal()],[action(beats=[1])]]
        Image.new("RGB",(360,250),"red").save(self.root/"image-01.png")
        await loop.loop(self.root,s,0)
        reference.select(s,0,"")
        await loop.loop(self.root,s,99)
        self.assertEqual(len(s["boards"]),1)
        self.assertEqual(s["pending_video"]["plans"][0]["timeline"][0]["end"],4)
        self.assertEqual(s["turn"],2)
        self.assertEqual(s["used"],0)

    async def test_new_board_and_late_input(self):
        s=project("做一个服装海报")
        card=dict(source="E01-01",number=1,role="美术",basis=["cast"],shot="全片",adapt="用盘扣",
                  exclude="背景",check="红鞋",observe="袖口")
        draw=drawing()
        draw["arguments"]=json.dumps(dict(json.loads(draw["arguments"]),cards=[1],beats=[1]))
        self.model.side_effect=[[query()],[proposal([card])],[draw]]
        with patch.object(works,"find",AsyncMock(return_value=example())):
            await loop.loop(self.root,s,0)
        self.assertEqual(s["boards"][0]["cards"][0]["basis"],["cast"])
        self.assertEqual(s["pending_slots"],[1])
        args=json.loads(loop.read(self.root/"pending.json")[0]["arguments"])
        self.assertEqual(args["reference"],s["boards"][0]["cards"][0]["file"])

    async def test_offline_and_manual_skill(self):
        s=project("不要联网，只做一张海报")
        self.model.side_effect=[
            [dict(invoke("load_skill"),arguments=json.dumps(dict(name="tvc-direction",chapter="看片")))],answer()]
        await loop.loop(self.root,s,0)
        req=self.model.await_args.args[2]
        self.assertNotIn("find_references",[d["name"] for d in req["tools"]])
        self.assertIn("看片",req["instructions"])
        self.assertEqual(self.model.await_args.kwargs["skill_trace"]["skills"][0]["origin"],"manual")
        self.assertTrue(loop.prepare(self.root,s,[query()])[1][0]["not_sent"])
