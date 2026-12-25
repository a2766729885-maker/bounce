"""Exercise comparison and close viewing offline, without opening a browser or API."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import loop
import api
import decisions
import director_study
import players
import reference
import rewatch
import works
from react_agent import vision
from test_board import invoke
from test_director_study import observation
from test_players import A, B, V, picture
from test_scout import project


class FilmCandidates(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("network")))
        self.frames=[vision.cache_preview(picture(n)) for n in range(4)]

    def film(self,url,seconds):
        return (dict(url=url,title=url,level="视频抽帧",mode="player",seconds=seconds),
                [dict(time=i+.2,preview=self.frames[i%4]) for i in range(seconds)])

    async def test_measured_duration_orders_sampling_without_throwing_away_long_clips(self):
        durations={A:91,B:30,V:34,"https://youtu.be/ccccccccccc":61}
        rows=players.candidates([dict(url=url,title="film") for url in durations])
        page=MagicMock()
        video=page.frame_locator.return_value.locator.return_value.first
        video.wait_for=AsyncMock()
        ctx=MagicMock(route=AsyncMock(),new_page=AsyncMock(return_value=page),close=AsyncMock())
        browser=MagicMock(new_context=AsyncMock(return_value=ctx))

        async def opened(page,row):
            if row["url"]==B:
                await asyncio.sleep(.01)
            return durations[row["url"]],row["title"]

        async def overview(page,row,seconds):
            return {"partial":False},self.film(row["url"],seconds)[1]

        async def capture(page,video,target,seconds):
            return target+.23,picture(round(3*target/(seconds-.9)))

        with patch.object(players,"open_player",side_effect=opened), \
             patch.object(players,"sample",side_effect=overview) as dense, \
             patch.object(players,"capture",side_effect=capture) as sparse:
            records=await players.probe(browser,rows,target_seconds=15)
        self.assertEqual(ctx.close.await_count,4)
        self.assertEqual(dense.await_count,1)
        self.assertEqual(sparse.await_count,8)
        self.assertEqual({r["seconds"]:len(p) for r,p in records},{30:30,34:4,61:4,91:0})
        for row,pics in records:
            if len(pics)==4:
                self.assertTrue(row["partial"] and row["preview_only"])
                self.assertTrue(all(p["preview_only"] for p in pics))

    async def test_contact_sheet_rejects_frozen_player(self):
        page=MagicMock()
        page.frame_locator.return_value.locator.return_value.first.wait_for=AsyncMock()
        with patch.object(players,"capture",side_effect=[(n,picture(0)) for n in range(4)]):
            with self.assertRaises(ValueError):
                await players.sample_preview(page,15)

    async def test_failed_primary_keeps_the_other_verified_preview(self):
        rows=players.candidates([dict(url=url,title="film") for url in (A,B,V)])
        async def playback(browser,row):
            if row["url"]==V:
                return dict(url=V,level="播放器不可用"),[]
            if row.get("select") and await row["select"](15 if row["url"]==A else 30):
                return players.film_length.preview(*self.film(B,30))
            return dict(url=row["url"],level="播放器不可用"),[]
        with patch.object(players,"one",side_effect=playback):
            records=await asyncio.wait_for(players.probe(None,rows,target_seconds=15),timeout=1)
        self.assertEqual([(r["url"],r["preview_only"]) for r,p in records if p],[(B,True)])

    def test_duplicate_sources_do_not_crowd_out_alternatives(self):
        first=self.film(A,15)
        other=self.film(B,30)
        other[0].update(cuts=[3,5],audio={"rise_s":[2]})
        groups,_=works.screen_films([first,first,other,self.film(V,45)],15)
        self.assertEqual([len(pics) for _,pics in groups],[15,0,4,4])
        self.assertNotIn("cuts",groups[2][0])
        self.assertNotIn("audio",groups[2][0])

    async def test_first_pass_and_rewatch_have_distinct_evidence(self):
        state=project("15s TVC")
        source=[self.film(A,15),self.film(B,16),self.film(V,55)]
        with patch.object(works,"discover",AsyncMock(return_value=([],source))):
            result=await works.find(self.root,"人物如何展示衣服","ad","",film=True,
                                    motion_question="怎样剪接",target_seconds=15)
        def collect(turn,call,result):
            data,pics=decisions.tag(state,turn,1,call,result)
            reference.collect(state,turn,call,data)
            state["turn"]=turn
            state["items"].append({"_visuals":loop.history_add(state,call,(data,pics))})
            return data
        data=collect(1,invoke(works.FIND,question="人物如何展示衣服"),result)
        sent=api.hydrate(reference.context(state),self.root)[-1]["content"]
        self.assertEqual(sum(item["type"]=="input_image" for item in sent),23)
        self.assertEqual([c["sampling"] for c in data["video_search"]["candidates"]],["逐秒","预览","预览"])
        self.assertEqual(data["works"][1]["coverage"]["covered"],4)
        self.assertIn("rewatch_film",data["next"])
        self.assertIn("预览",result[1][15][0])
        def finding(source,frames):
            return director_study._read(state,observation(source=source,frames=frames,
                use="广告整体",fit="主体",performance_frames=frames,camera="固定",
                edit="由全景切近景",methods=["整片节奏"]),1)
        self.assertEqual(finding("E01-01",[16,17,19])["use"],"仅视觉")
        args=dict(source="E01-01",group=2,start_s=0,end_s=16,fps=1,
                  before="人物和产品同框",question="确认是否连续")
        with patch.object(players,"watch",AsyncMock(return_value=[source[1]])) as watch:
            replay=await rewatch.run(self.root,state,args)
        self.assertEqual(watch.await_args.args[0][0]["url"],B)
        again=collect(2,invoke(rewatch.NAME,**args),replay)
        self.assertTrue(again["rewatch"]["from_preview"])
        self.assertFalse(again["works"][0]["partial"])
        self.assertEqual(finding("E02-01",[1,7,16])["use"],"广告整体")
        partial=(source[1][0],source[1][1][:5])
        with patch.object(players,"watch",AsyncMock(return_value=[partial])):
            fragment=await rewatch.run(self.root,state,{**args,"end_s":5})
        checked=collect(3,invoke(rewatch.NAME,**args),fragment)
        self.assertTrue(checked["works"][0]["partial"])
        self.assertEqual(finding("E03-01",[1,3,5])["use"],"广告片段")
