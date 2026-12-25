"""Exercise real skill routing and the independent lanes without external requests."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock

import loop,reference,works,rewatch
from test_board import invoke
from test_loop import answer


def project(brief):
    return dict(ref=reference.configure(brief,[],develop=True),turn=0,used=0,
                items=[dict(role="user",content=brief)],urls=[])


class Scout(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("network")))

    def test_instructions_are_available_before_queries(self):
        body=loop.guidance.skills.load_skill(loop.guidance.SCOUT)["instructions"]
        for brief in ["做一个15s的TVC","给淘宝小店做一张海报","TVC 先找参考看怎么用，不用制作成片"]:
            s=project(brief)
            self.assertIn(body,loop.instructions(s))
            self.assertEqual(reference.request_options(s)["tool_choice"]["name"],works.FIND)
            tool=next(t for t in reference.tools(loop.TOOLS,scout=s["ref"]["scout"]) if t["name"]==works.FIND)
            self.assertIn("brand_query",tool["parameters"]["required"])
        for brief in ["什么是TVC","只回答问题","TVC 不联网","只研究这支广告 https://example.org/watch"]:
            self.assertNotIn(body,loop.instructions(project(brief)))

    async def test_brand_history_is_a_lead_not_a_watched_work(self):
        u="https://example.org/archive"
        hits=dict(sources=[dict(url=u,title="Previous campaign"),
                           dict(url=u+"/deal",title=u+"/deal",snippet="")])
        with patch.object(works,"discover",AsyncMock(return_value=([],[]))) as find, \
             patch.object(works.web,"web",AsyncMock(return_value=(hits,[]))) as lookup:
            data,pics=await works.find(self.root,"how","dance blocking","",brand_query="brand archive")
            lookup.assert_awaited_once_with("brand archive")
            self.assertEqual(find.await_args.args,("dance blocking",))
            self.assertEqual(data["brand_history"]["sources"],[u])
            self.assertEqual(data["works"][0]["numbers"],[])
            self.assertFalse(pics)
            self.assertEqual(data["level"],"无可见参考")
            await works.find(self.root,"how","movement","")
            lookup.assert_awaited_once()
            denied,_=await works.find(self.root,"how","wind","",brand_query="a"*177+" sk-"+"8"*25)
            self.assertTrue(denied["not_sent"])
            self.assertEqual(find.await_count,2)

    async def test_brand_failure_does_not_break_production_research(self):
        still=(dict(title="case",url="https://example.org",level="作品页配图"),[dict(preview="key")])
        with patch.object(works,"discover",AsyncMock(return_value=([],[still]))), \
             patch.object(works.web,"web",AsyncMock(side_effect=TimeoutError)):
            data,pics=await works.find(self.root,"why","dance","",brand_query="old films")
        self.assertEqual(len(pics),1)
        self.assertFalse(data["brand_history"]["sources"])
        self.assertIn("品牌",data["notes"][0])

    def test_motion_gap_allows_one_retry_even_after_stills(self):
        s=project("给品牌做 15 秒 TVC")
        s.update(turn=1,evidence={"E01-01":dict(visuals=["x"],media=[dict(level="作品页配图")])},
                 studies=[{"motion_question":"动作怎么承接？"}])
        s["ref"]["attempts"]=1
        self.assertEqual(reference.request_options(s)["tool_choice"]["name"],works.FIND)
        s["ref"]["attempts"]=2
        self.assertTrue(reference.reading(s))
        self.assertEqual(reference.request_options(s)["tool_choice"],"required")
        s["ref"]["attempts"]=1
        s["studies"]=[{"question":"只查场景"}]
        self.assertTrue(reference.reading(s))

    def test_independent_inspection_can_run_during_rewatch(self):
        calls=[invoke(rewatch.NAME),invoke(reference.OPEN,url="https://example.org"),invoke("render_image")]
        blocked=loop.prepare(self.root,project("做一个 TVC"),calls)
        self.assertNotIn(2,blocked)
        self.assertTrue(blocked[3][0]["no_charge"])

    def test_video_lane_prefers_youtube_and_one_query(self):
        phrase="fabric motion campaign film"
        self.assertEqual(works.work_terms(phrase+"; second idea",watch=True),works.YT_PREFIX+phrase)
        self.assertLessEqual(len(works.work_terms(phrase*18,watch=True)),170)
        for term in ("site:youtube.com "+phrase,"site:vimeo.com "+phrase):
            self.assertEqual(works.work_terms(term,watch=True),term)
        self.assertEqual(works.work_terms(phrase,watch=False),phrase)
        self.assertEqual(works.work_terms(phrase,watch=True,expand=True),phrase)

    async def test_trace_only_names_skill_when_policy_sent_it(self):
        query="wind fabric commercial"
        yt=dict(url="https://www.youtube.com/watch?v=abcdefghijk",title="film")
        other=dict(url="https://vimeo.com/12345678",title="second")
        data=dict(sources=[other,yt],engine="OpenAI web_search",search_queries=["fabric film"])
        c=invoke(works.FIND,question="为什么动？",work_query=query,visual_query="",motion_question="运动方向")
        for on in (True,False):
            s=project("做一个 15s 的 TVC")
            s["ref"]["scout"]=on
            with patch.object(loop,"request",AsyncMock(side_effect=[[c],answer()])) as model, \
                 patch.object(works.web,"web",AsyncMock(return_value=(data,[]))) as search, \
                 patch.object(works.players,"watch",AsyncMock(return_value=[])) as player:
                await loop.loop(self.root,s,0)
            first=model.await_args_list[0].args[2]
            self.assertEqual("自动加载 · "+loop.guidance.SCOUT in first["instructions"],on)
            row=s["studies"][0]
            self.assertEqual(row.get("skill"),loop.guidance.SCOUT if on else None)
            self.assertEqual(row.get("skill_origin"),"auto" if on else None)
            self.assertEqual(row["video_search"]["original"],query)
            self.assertEqual(row["video_search"]["queries"],["fabric film"])
            search.assert_awaited_once_with(works.YT_PREFIX+query+" 15s",video=True,target_seconds=15)
            self.assertEqual(row["video_search"]["target_seconds"],15)
            self.assertEqual(row["video_search"]["fit"],"unavailable")
            self.assertEqual(player.await_args.args[0],[yt])
            (self.root/"tool-01-01.json").unlink()

    def test_only_disclosed_provider_queries_are_recorded(self):
        actions=[dict(type="search",queries=["first","second","first",None]),
                 dict(type="search",query="third"),dict(type="open_page",query="ignored"),
                 dict(type="search",query="sk-"+"8"*27)]
        self.assertEqual(works.web.action_queries(actions),["first","second","third"])
        self.assertEqual(works.web.action_queries([dict(type="search")]),[])
