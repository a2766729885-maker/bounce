"""V5.4S routing checks using the actual loop and local skill files, with transport blocked."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

import loop
import guidance as g
import board
import api
import reference
import video_models
import works
from react_agent import vision, skills
from test_director_study import direct
from test_board import invoke
from test_loop import answer
from test_reference import query
from test_scout import project
from test_shot_design import BRIEF, film, read_film, CLIP


def lookup(method, chapter=""):
    return dict(type="function_call", call_id="read-"+method, name="load_skill",
                arguments=json.dumps(dict(name=method,chapter=chapter)))


def methods(state):
    return [(x["name"],x["chapter"]) for x in g.build(state)[1]["skills"]]


class Guidance(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.state = project(BRIEF)

    def test_compact_and_discoverable(self):
        self.state["video"] = dict(required=True,models=list(video_models.MODELS))
        text,trace = g.build(self.state)
        self.assertEqual(trace["base"],len(g.SYSTEM))
        self.assertLess(len(g.SYSTEM),1000)
        self.assertLess(len(text),2100)
        self.assertEqual(set(skills.catalog()),{g.SCOUT,g.DIRECTOR,g.VISUAL,g.PRODUCE,g.REVIEW})
        self.assertEqual(methods(self.state),[(g.SCOUT,"")])
        tools,options = g.tools_for(self.state,reference.tools(loop.TOOLS,film=True,scout=True)
                                     + loop.video_agent.tools(self.state))
        tool = next(t for t in tools if t["name"]=="load_skill")
        self.assertEqual(set(tool["parameters"]["properties"]["name"]["enum"]),set(skills.catalog()))
        self.assertEqual(set(tool["parameters"]["properties"]["chapter"]["enum"]),{"","看片","发展方案","设计分镜"})
        self.assertEqual(options["tool_choice"],"required")
        self.assertFalse(options["parallel_tool_calls"])
        for model in video_models.MODELS:
            self.assertNotIn(model,text+str(tools))
        self.assertIn("error",skills.load_skill("../src"))
        self.assertIn("error",skills.load_skill(g.PRODUCE,"看片"))

    def test_index_describes_every_callable_skill_without_loading_bodies(self):
        # A project question has no automatic skill. The index must still be visible.
        text,trace=g.build(project("什么是 TVC"))
        self.assertEqual(trace["skills"],[])
        tool=next(t for t in loop.TOOLS if t["name"]=="load_skill")
        for name in tool["parameters"]["properties"]["name"]["enum"]:
            entry=skills.catalog()[name]
            self.assertEqual(text.count(f"{name} · {entry['description']}"),1)
            self.assertNotIn(entry["body"],text)
            self.assertNotIn(entry["description"],tool["description"])
            for chapter in entry["sections"]:
                self.assertIn(chapter,entry["description"])

    async def test_product_research_can_be_requested_during_direction(self):
        script=[[query()],[read_film(people=[1,7])],[lookup(g.SCOUT)],[direct()],answer()]
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as model, \
             patch.object(works,"find",AsyncMock(side_effect=[film("人物广告",CLIP,15),({},[])])):
            await loop.loop(self.root,self.state,0)
        requests=model.await_args_list
        guide=skills.load_skill(g.SCOUT)["instructions"]
        self.assertEqual(requests[2].kwargs["skill_trace"]["phase"],"发展方案")
        styling=skills.load_skill(g.VISUAL)["instructions"]
        self.assertIn(styling,requests[2].args[2]["instructions"])
        self.assertIn("cast_query",styling)
        self.assertIn("product_query",styling)
        self.assertIn("design.cast",styling)
        for req in requests[2:]:
            self.assertIn(g.SKILL_INDEX,req.args[2]["instructions"])
        self.assertNotIn(guide,requests[2].args[2]["instructions"])
        self.assertIn("load_skill",{t["name"] for t in requests[2].args[2]["tools"]})
        self.assertEqual(requests[3].args[2]["instructions"].count(guide),1)
        self.assertIn(dict(name=g.SCOUT,chapter="",origin="manual"),requests[3].kwargs["skill_trace"]["skills"])
        self.assertNotIn(guide,requests[4].args[2]["instructions"])

    async def test_supplement_before_first_search_expires_after_decision(self):
        s=self.state
        preview=film("人物广告",CLIP,15)
        script=[[lookup(g.VISUAL)], [query()], [read_film("E02-01",[1,7])], answer()]
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as model, \
             patch.object(works,"find",AsyncMock(return_value=preview)) as search:
            await loop.loop(self.root,s,0)
        search.assert_awaited_once()
        self.assertEqual(s["ref"]["attempts"],1)
        req=[x.args[2] for x in model.await_args_list]
        guide=skills.load_skill(g.VISUAL)["instructions"]
        self.assertNotIn(guide,req[0]["instructions"])
        self.assertEqual(req[1]["instructions"].count(guide),1)
        self.assertEqual(req[1]["tool_choice"]["name"],works.FIND)
        self.assertEqual({t["name"] for t in req[1]["tools"]},{works.FIND,"load_skill"})
        self.assertNotIn(guide,req[2]["instructions"])
        self.assertNotIn("instructions",json.loads(req[2]["input"][2]["output"]))
        self.assertNotIn("skill_next",s)
        self.assertIn("load_skill",{t["name"] for t in req[2]["tools"]})
        self.assertEqual(model.await_args_list[1].kwargs["skill_trace"]["skills"][-1]["origin"],"manual")
        self.assertEqual(model.await_args_list[2].kwargs["skill_trace"]["phase"],"拆解参考")
        self.assertIn("## 看片",req[2]["instructions"])
        self.assertNotIn("## 设计分镜",req[2]["instructions"])
        self.assertIn("## 发展方案",req[3]["instructions"])
        self.assertNotIn("## 看片",req[3]["instructions"])
        self.assertNotIn("load_skill", [a["name"] for a in req[0]["input"] if "name" in a])

    async def test_while_reading_can_get_extra_guidance_without_early_production(self):
        s=self.state
        script=[[query()],[lookup(g.PRODUCE)],[read_film(people=[1,7])],[direct()],answer()]
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as model, \
             patch.object(works,"find",AsyncMock(side_effect=[film("人物广告",CLIP,15),({},[])])):
            await loop.loop(self.root,s,0)
        rows=[r.args[2] for r in model.await_args_list]
        for req in rows[1:3]:
            names={t["name"] for t in req["tools"]}
            self.assertIn("study_reference",names)
            self.assertFalse(names & {board.SET,"render_image","render_video","develop_reference"})
        self.assertIn(skills.load_skill(g.PRODUCE)["instructions"],rows[2]["instructions"])
        self.assertNotIn(skills.load_skill(g.PRODUCE)["instructions"],rows[3]["instructions"])
        self.assertEqual(s["used"],0)
        self.assertIn("## 设计分镜",rows[4]["instructions"])
        self.assertNotIn("## 看片",rows[4]["instructions"])

    async def test_explicit_search_supplement_is_not_tagged_as_automatic(self):
        s=self.state
        s["ref"]["scout"]=False
        sample=film("人物短片",CLIP,15)
        sample[0]["queries"]={"work":"model wearing jacket"}
        with patch.object(loop,"request",AsyncMock(side_effect=[[lookup(g.SCOUT)], [query()], answer()])), \
             patch.object(works,"find",AsyncMock(return_value=sample)):
            await loop.loop(self.root,s,0)
        self.assertEqual(s["studies"][0]["skill_origin"],"manual")

    async def test_manual_lookup_cannot_initiate_paid_batch(self):
        s=project("给品牌做 TVC，不要联网")
        script=[[lookup(g.REVIEW),invoke("render_image"),invoke("render_video")],answer()]
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as model, \
             patch.object(loop.video88,"generate",AsyncMock()) as paid:
            await loop.loop(self.root,s,float("inf"))
        paid.assert_not_awaited()
        self.assertFalse((self.root/"pending.json").exists())
        self.assertEqual(s["used"],0)
        self.assertNotIn("pending_video",s)
        for i in (2,3):
            self.assertTrue(api.read(self.root/f"tool-01-{i:02}.json")[0]["not_sent"])
        for r in model.await_args_list:
            self.assertNotIn("find_references",{t["name"] for t in r.args[2]["tools"]})

    def test_duplicate_chapters_no_growth_or_leak(self):
        s=self.state
        s.update(turn=2,evidence={"E01-01":dict(turn=1,visuals=["a","b"],media=[
            dict(time=0,level="视频抽帧",group=1),dict(time=1,level="视频抽帧",group=1)])})
        s["ref"]["attempts"]=1
        s["skill_next"]=dict(parts=[[g.DIRECTOR,"看片"],[g.DIRECTOR,"设计分镜"]],after=1)
        text,trace=g.build(s)
        self.assertEqual(text.count("## 看片"),1)
        self.assertIn("## 设计分镜",text)
        self.assertNotIn("## 发展方案",text)
        self.assertEqual(len(trace["skills"]),2)
        s["skill_next"]["parts"].append([g.DIRECTOR,""])
        self.assertEqual(g.build(s)[0].count("## 看片"),1)
        self.assertEqual(methods(project(BRIEF)),[(g.SCOUT,"")])

    def test_review_uses_latest_artifact_and_not_absolute_round(self):
        for key in ["renders","edits","video_clips"]:
            s=project("一支15秒品牌 TVC")
            s.update(turn=29,boards=[dict(turn=24,cards=[])])
            self.assertEqual(methods(s),[(g.PRODUCE,"")])
            s[key]=[dict(turn=29,file="sample")]
            self.assertEqual(methods(s),[(g.REVIEW,"")])
            s.update(turn=30, reviews=[dict(turn=30,verdict="revise")])
            s["items"].append(invoke(board.REVIEW))
            self.assertEqual(methods(s),[(g.PRODUCE,"")])
            self.assertEqual(g.build(s)[1]["phase"],"修正素材")

    async def test_supplement_survives_resume_at_approval_without_another_lookup(self):
        state=project("拍广告 不联网")
        state["ref"]["draft_only"]=True
        still=invoke("render_image",cards=[],reason="试图",prompt="画面",ratio="16:9",reference="")
        with patch.object(loop,"request",AsyncMock(side_effect=[[lookup(g.REVIEW)],[still]])) as requests:
            await loop.loop(self.root,state,0)
        before=requests.await_args_list[1].args[2]
        self.assertTrue((self.root/"pending.json").is_file())
        state=api.read(self.root/"state.json")
        with patch.object(loop,"request",AsyncMock(side_effect=[[still],answer()])) as requests, \
             patch.object(loop,"tool",AsyncMock(return_value=(dict(error="offline test"),[]))) as action:
            await loop.loop(self.root,state,1)
        self.assertEqual(before,requests.await_args_list[0].args[2])
        self.assertEqual(action.await_count,1)
        self.assertNotIn("skill_next",state)
        self.assertNotIn(skills.load_skill(g.REVIEW)["instructions"],requests.await_args_list[1].args[2]["instructions"])

    def test_project_questions_visual_feedback_and_shot_revisions(self):
        s=self.state
        s.update(turn=13,boards=[dict(turn=6,cards=[])],revision={"turn":13})
        for text,expected in [
            ("第4段收尾是你根据参考决定的？还是自己想的",[]),
            ("感觉一般",[(g.REVIEW,""),(g.VISUAL,"")]),
            ("你为啥自己设计结尾，我希望你参考那个 TVC 的",[(g.DIRECTOR,"设计分镜"),(g.REVIEW,"")]),
            ("改一下视频提示词",[(g.PRODUCE,"")])
        ]:
            s["items"].append(dict(role="user",content=text))
            self.assertEqual(methods(s),expected)
        self.assertEqual(methods(project("什么是 TVC")),[])
        self.assertEqual(methods(project("帮我审片，感觉一般")),[(g.REVIEW,"")])
