"""Offline fixtures for the first timed search, player measurements and fallbacks."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import loop, film_length, players, reference, works
from test_board import invoke
from test_scout import project
from test_players import A, B, V


class DurationSearch(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.root = Path(tmp.name)
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch("fieldwork.hosted", side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session", side_effect=AssertionError("network")))

    def test_brief_and_no_implicit_fifteen(self):
        for brief, seconds in [
            ("能不能给ugg的新品做一个15s的tvc 代言人可以选宋雨琦", 15),
            ("参考76秒的广告，给我做一支 15 秒 TVC，前3秒看鞋", 15),
            ("30-second commercial", 30), ("五秒的广告片", 5),
            ("十五秒的广告片",15), ("广告片时长 00:30",30),
            ("做一支1分30秒的短片",90), ("做一支一分钟的广告片",60),
            ("做一支9:16的TVC", None), ("做一个广告片，前3秒看到鞋", None),
            ("做15秒和30秒两版TVC", None), ("海报，15s", None),
            ("品牌15s TVC 不要联网", None),
            ("只研究这支广告 https://youtu.be/abcdefghijk 15s", None),
        ]:
            with self.subTest(brief=brief):
                self.assertEqual(film_length.first_target(project(brief)), seconds)

    def test_scope_and_suffix(self):
        for term in ("site:vimeo.com dance ad", "site:youtube.com dance ad", "shoe "*90):
            result=works.work_terms(term,watch=True,target_seconds=30)
            self.assertTrue(result.endswith(" 30s"))
            self.assertTrue(result.startswith("site:vimeo.com " if "vimeo" in term else works.YT_PREFIX))
            self.assertLessEqual(len(result),170)
        for term in ("15s ad", "15 second commercial", "TVC 15秒"):
            self.assertEqual(works.work_terms(term,watch=True,target_seconds=15),works.YT_PREFIX+term)
        self.assertEqual(works.work_terms("shoe studio",watch=False,target_seconds=15),"shoe studio")
        self.assertEqual(works.work_terms("",watch=True,target_seconds=15),"")

    async def test_static_search_does_not_consume_preference(self):
        state=project("30s 短片")
        search=AsyncMock(return_value=(dict(sources=[]),[]))
        with patch.object(works.web,"web",search):
            calls=[invoke(works.FIND,question="美术",work_query="shoe studio",visual_query=""),
                   invoke("search_videos",query="shoe commercial"),
                   invoke("search_videos",query="transition tutorial")]
            for number,call in enumerate(calls,1):
                data,_=(await loop.batch(self.root,state,[call]))[0]
                reference.collect(state,number,call,data)
                state["turn"]=number
        self.assertEqual([c.args[0] for c in search.await_args_list],
                         ["shoe studio","site:youtube.com shoe commercial 30s","site:youtube.com transition tutorial"])

    async def test_tvc_initial_scout_tries_playback_and_keeps_duration_on_retry(self):
        state=project("30s TVC")
        search=AsyncMock(return_value=(dict(sources=[]),[]))
        with patch.object(works.web,"web",search):
            for turn,term in enumerate(["shoe studio","streetwear ad"],1):
                call=invoke(works.FIND,question="镜头关系",work_query=term,visual_query="",motion_question="")
                data,_=(await loop.batch(self.root,state,[call]))[0]
                reference.collect(state,turn,call,data)
                state["turn"]=turn
                self.assertTrue(data["motion_question"])
        self.assertEqual([c.args[0] for c in search.await_args_list],
                         ["site:youtube.com shoe studio commercial 30s","streetwear ad 30s"])
        self.assertFalse(reference.missing_motion(state))

    async def test_runtime_hints_then_actual_length(self):
        rows=[dict(title="Long campaign 76s",url=A),dict(title="Unknown",url=B),
              dict(title="Cutdown",snippet="Official film (0:15)",url=V)]
        # In an expanded search, even a runtime claim in a title can be incorrect.
        wrong=(dict(title="Cutdown",url=V,seconds=76,level="视频抽帧"),[dict(preview="long",time=.01)])
        right=(dict(title="Unknown",url=B,seconds=15,level="视频抽帧"),
               [dict(preview=str(n),time=n+.2) for n in range(15)])
        with patch.object(works.web,"web",AsyncMock(return_value=(dict(sources=rows),[]))), \
             patch.object(players,"watch",AsyncMock(return_value=[wrong,right])) as player:
            result,pics=await works.find(self.root,"节奏","shoe commercial","",film=True,
                                         motion_question="什么时候转到人脸",expand=True,target_seconds=15)
        self.assertEqual([s["url"] for s in player.await_args.args[0]],[V,B,A])
        self.assertEqual(result["video_search"]["fit"],"matched")
        self.assertEqual(result["video_search"]["measured_seconds"],15)
        self.assertEqual(len(pics),15)
        self.assertEqual(result["works"][0]["numbers"],[])
        self.assertIn("实测 15 秒",result["notes"][0])

    async def probe(self,durations,*,target=15):
        # Exercise real selection and deferral with only browser I/O substituted.
        import sys
        rows=players.candidates([dict(title="shoe ad",url=u) for u in durations])
        ctx=MagicMock(route=AsyncMock(),new_page=AsyncMock(return_value=MagicMock()),close=AsyncMock())
        browser=MagicMock(new_context=AsyncMock(return_value=ctx))

        async def opened(page,row):
            return durations[row["url"]],row["title"]

        sampled=[]
        async def sample(page,row,seconds):
            sampled.append(seconds)
            return {"partial":False},[dict(time=i+.1,preview=str(i)) for i in range(int(seconds))]

        with patch.object(players,"open_player",opened),patch.object(players,"sample",sample):
            records=await players.probe(browser,rows,target_seconds=target)
        self.assertEqual(ctx.close.await_count,browser.new_context.await_count)
        return [r["seconds"] for r,pics in records if pics],sampled

    async def test_long_first_results_yield_to_next_pair(self):
        self.assertEqual(await self.probe({A:76,B:45,V:14.98}),([14.98],[14.98]))
        chosen,_=await self.probe({A:18,B:15})
        self.assertEqual(chosen,[15])
        self.assertEqual(await self.probe({A:76,B:30},target=30),([30],[30]))

    async def test_long_only_falls_back_for_technique(self):
        self.assertEqual(await self.probe({A:76,B:41}),([41],[41]))
        self.assertEqual(await self.probe({A:76}),([76],[76]))
        trace={}
        note=film_length.describe(trace,dict(seconds=76,partial=True),15)
        self.assertEqual(trace["fit"],"different")
        self.assertIn("局部",note)
        self.assertFalse(film_length.complete_match(dict(seconds=15,partial=True),15))
        self.assertIn("缺口",film_length.describe(trace,dict(seconds=15,partial=True),15))
        self.assertEqual(trace["fit"],"partial")
        self.assertFalse(film_length.complete_match(dict(seconds=90,duration_s=142,truncated=True),90))
