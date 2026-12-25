"""Decision cards reuse the existing pause, reply and history, without paid calls."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import board
import guidance
import reference
import video_agent
import works
from react_agent import vision
from test_board import invoke
from test_director_study import direct
from test_loop import answer
from test_reference import query
from test_scout import project
from test_shot_design import BRIEF, film, read_film, CLIP


def ask(topic="创意方向"):
    return invoke(reference.CHOICE,topic=topic,question="更想突出哪种效果？",
                  options=[dict(title="人物",change="跟着人走，保持表演连贯"),
                           dict(title="商品",change="切到衣袖，突出材质")])


class UserChoices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.s=project(BRIEF)

    async def test_choose_after_study_then_resume_with_original_research(self):
        s=self.s
        script=[[query()],[read_film(people=[1,7])],[ask()],[direct()],answer()]
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as model, \
             patch.object(works,"find",AsyncMock(side_effect=[film("人物广告",CLIP,15),({},[])])):
            await loop.loop(self.root,s,0)
            self.assertEqual(s["status"],"choosing")
            self.assertEqual(s["turn"],3)
            self.assertEqual([o["label"] for o in s["look"]["options"]],["A","B"])
            self.assertNotIn(reference.CHOICE,{t["name"] for t in model.await_args_list[0].args[2]["tools"]})
            self.assertIn(reference.CHOICE,{t["name"] for t in model.await_args_list[2].args[2]["tools"]})
            self.assertNotIn("pending_video",s)
            before=list(s["evidence"])
            s=json.loads((self.root/"state.json").read_text("utf-8"))
            reference.select(s,2,"保留人物的停顿")
            self.assertEqual(s["items"][-1],dict(role="user",content="我选创意方向 B。保留人物的停顿"))
            self.assertEqual(list(s["evidence"]),before)
            await loop.loop(self.root,s,0)
        resumed=model.await_args_list[3]
        self.assertEqual(resumed.kwargs["skill_trace"]["phase"],"发展方案")
        req=resumed.args[2]
        self.assertIn("我选创意方向 B",str(req["input"]))
        self.assertIn("切到衣袖",str(req["input"]))
        self.assertNotIn(reference.CHOICE,{t["name"] for t in req["tools"]})
        self.assertIn("develop_reference",{t["name"] for t in req["tools"]})
        self.assertEqual(model.await_count,5)

    async def test_two_stories_wait_before_branch_specific_research(self):
        s=self.s
        first=direct()
        a=json.loads(first["arguments"])
        a.update(scene="合影｜主角教长辈摆姿势，最后反过来学她",
                 alternative="街坊接力｜主角沿街拜年，全巷跟着跳舞",
                 cast_query="family-portrait-search-only")
        first.update(call_id="fork",arguments=json.dumps(a))
        script=[[query()],[read_film(people=[1,7])],[first,invoke("render_image")]]
        with patch.object(loop,"request",AsyncMock(side_effect=script)), \
             patch.object(works,"find",AsyncMock(return_value=film("人物广告",CLIP,15))) as search, \
             patch.object(reference.development,"search",AsyncMock(side_effect=AssertionError("too early"))):
            await loop.loop(self.root,s,99)
        self.assertEqual((s["status"],s["used"],s["turn"]),("choosing",0,3))
        self.assertFalse((self.root/"pending.json").exists())
        self.assertEqual([o["title"] for o in s["look"]["options"]],["合影","街坊接力"])
        self.assertEqual(search.await_count,1)
        self.assertNotIn("E03-01",s["evidence"])
        self.assertNotIn("bad_development",s["ref"])
        self.assertNotIn("family-portrait-search-only",str(reference.context(s)))
        self.assertIn("全巷跟着跳舞",str(reference.context(s)))
        for i,note in [(2,"别换主角"),(None,"用 A 的动作加 B 的街道"),(0,"")]:
            resumed=json.loads((self.root/"state.json").read_text("utf8"))
            reference.select(resumed,i,note)
            self.assertNotIn("创意方向",guidance.choice_topics(resumed,"发展方案"))
            self.assertEqual(guidance.select(resumed)[0],"发展方案")
            self.assertIn(note,resumed["items"][-1]["content"])
            if i==2:
                self.assertIn("全巷跟着跳舞",guidance.build(resumed)[0])
        self.assertTrue(loop.discussing_choice(s,"B 会不会更适合？"))
        self.assertTrue(loop.discussing_choice(s,"哪一个更有年味"))
        self.assertFalse(loop.discussing_choice(s,"我选 B，保留 A 的动作"))

    def test_no_story_prompt_on_delegation_or_a_single_route(self):
        topics=["创意方向"]
        call=invoke("develop_reference",scene="合影",alternative="接力")
        for suffix in ("，创意你来决定","，直接按我的剧本","，你看着办"):
            s=project(BRIEF+suffix)
            self.assertNotIn("创意方向",guidance.choice_topics(s,"发展方案"))
            self.assertIsNone(reference.story_fork(s,[call],topics))
        self.assertIsNone(reference.story_fork(self.s,[invoke("develop_reference",scene="提领",alternative="")],topics))
        self.assertIn("创意方向",guidance.choice_topics(project(BRIEF+"，演员你来决定"),"发展方案"))

    async def test_production_question_preempts_any_render_and_preserves_board(self):
        s=self.s
        s["ref"].update(offline=True,draft_only=True)
        book=dict(turn=1,cards=[],design={},film_beats=[],timing="已有分镜",direction="原方案")
        s.update(turn=1,boards=[book],video=dict(required=True,models=["doubao-seedance-2.6"]),
                 look=dict(selected="reference-1"))
        self.assertEqual(guidance.choice_topics(s,guidance.select(s)[0]),["制作方式"])
        script=[[invoke("render_image"),ask("制作方式"),invoke("render_video")]]
        with patch.object(loop,"request",AsyncMock(side_effect=script)), \
             patch.object(video_agent,"approval",side_effect=AssertionError("approval")):
            await loop.loop(self.root,s,0)
        self.assertEqual(s["status"],"choosing")
        self.assertEqual(s["used"],0)
        self.assertNotIn("pending_video",s)
        self.assertFalse((self.root/"pending.json").exists())
        reference.select(s,0,"优先表演连贯")
        self.assertEqual(s["look"]["selected"],"reference-1")
        self.assertEqual(board.active_boards(s),[book])
        self.assertEqual(s["status"],"active")
        self.assertIn("优先表演连贯",s["items"][-1]["content"])
        self.assertEqual(guidance.choice_topics(s,"在线制作"),[])
        self.assertNotIn("revised_at",s)

    def test_free_text_and_invalid_choices(self):
        s=self.s
        call=ask()
        args=json.loads(call["arguments"])
        bad=invoke(reference.CHOICE,**dict(args,options=args["options"]*2))
        self.assertIn("error",reference.stage_choice(s,[bad],["创意方向"])[1][0])
        self.assertIn("error",reference.stage_choice(s,[call],[])[1][0])
        result=reference.stage_choice(s,[call],["创意方向"])[1]
        reference.record(s,[call],[result],1)
        s["turn"]=1
        with self.assertRaises(ValueError):
            reference.select(s,3,"")
        reference.select(s,None,"前半段用 A 的节奏，结尾用 B")
        self.assertEqual(s["items"][-1]["content"],"前半段用 A 的节奏，结尾用 B")
        self.assertIn("error",reference.stage_choice(s,[call],["创意方向"])[1][0])
        self.assertFalse(guidance.choice_topics(dict(s,pending_video={"token":"held"}),"在线制作"))
        self.assertFalse(guidance.choice_topics(dict(s,change={"turn":2}),"定分镜"))
        self.assertTrue(guidance.choice_topics(dict(s,revision={"turn":2}),"发展方案"))

    def test_web_arguments_resume_same_project_without_approval(self):
        key="a"*32
        folder=self.root/"runs"/key
        folder.mkdir(parents=True)
        s=self.s
        s.update(video=dict(required=True,models=["doubao-seedance-2.6"]),turn=5)
        call=ask("制作方式")
        reference.record(s,[call],[reference.stage_choice(s,[call],["制作方式"])[1]],5)
        for args,index in [(["--pick","1","--reply=开头慢点"],1),(["--reply=b"],2),
                           (["--delegate"],0),(["--reply=你来决定"],0),(["--reply=保留原声"],None)]:
            with self.subTest(args=args), patch.object(loop,"ROOT",self.root), \
                 patch.object(loop.official,"configure"),patch.object(loop.official,"enabled",return_value=True), \
                 patch("sys.argv",["loop.py","--run",key,*args]):
                (folder/"state.json").write_text(json.dumps(s),"utf-8")
                resume=AsyncMock()
                loop.main(resume)
                resume.assert_awaited_once()
                path,continued,images=resume.await_args.args
                self.assertEqual((path,continued["turn"],images),(folder,5,0))
                self.assertEqual(continued["project_choices"]["制作方式"]["pick"],index)
                self.assertNotIn("_video_auth",continued)
                self.assertNotIn("video_feedback_turn",continued)
                self.assertEqual(continued["status"],"active")
