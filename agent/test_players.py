"""Offline coverage of optional public-player playback. Does not contact any provider."""
import asyncio
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

import loop,players,reference,works,api,decisions
from test_board import invoke
from project import Image
from react_agent import vision

A="https://www.youtube.com/watch?v=abcdefghijk"
B="https://youtu.be/zyxwvutsrqp"
V="https://player.vimeo.com/video/12345678"

def picture(n):
    im=Image.new("RGB",(120,90),"black")
    im.paste("white",(12+n*18,10,44+n*18,70))
    b=io.BytesIO()
    im.save(b,"JPEG")
    return b.getvalue()

class Playback(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.hits=[dict(url=u,title="film") for u in (A,A+"&utm_source=test",B,V)]
        self.pics=[dict(time=i+0.5,preview=vision.cache_preview(picture(i))) for i in range(3)]
        self.ok=(dict(url=A,title="film",level="视频抽帧",mode="player",seconds=3),self.pics)

    def test_ids_embeds_and_origins(self):
        self.assertEqual(players.identity(A),players.identity("https://www.youtube.com/embed/abcdefghijk"))
        for x in ["https://www.youtube.com.example.org/watch?v=abcdefghijk",V+"?h=private",
                  "https://127.0.0.1/a","http://youtu.be/abcdefghijk","file:///secret"]:
            self.assertIsNone(players.identity(x))
        self.assertFalse(players.allowed("https://player.vimeo.com.fake.org/video/12345678"))
        self.assertTrue(players.allowed("https://player.vimeo.com/api/player.js"))
        record={"title":"film"}
        works.player_lead('<iframe src="'+V+'"></iframe>',"https://example.org",record)
        self.assertEqual(len(players.candidates([],[(record,[])])),1)
        self.assertEqual(len(players.candidates(self.hits)),3)
        self.assertEqual(len(players.candidates(self.hits,exclude=[A])),2)

    def test_cover_never_counts_as_video(self):
        self.assertFalse(players.distinct([(n,picture(0)) for n in range(5)]))
        self.assertTrue(players.distinct([(n,picture(n)) for n in range(3)]))

    def test_stalled_tail_does_not_erase_partial_evidence(self):
        samples=[(t,picture(i)) for i,t in enumerate((15.85,31.4,46.98))]
        info,pics=players.overview(samples,111,[62.16],"缓冲至约 60 秒")
        self.assertTrue(info["partial"])
        self.assertEqual([p["time"] for p in pics],[15.85,31.4,46.98])
        self.assertIn("未覆盖片尾",info["note"])
        with self.assertRaises(ValueError):
            players.overview([(t,picture(0)) for t,_ in samples],111,[],"")
        with self.assertRaises(ValueError):
            players.overview(samples[:2],111,[],"")

    def test_targets_reserve_time_for_last_frame(self):
        for duration in (3,6,15,30.061,110.241,300):
            ts=players.overview_targets(duration)
            self.assertEqual(ts,sorted(set(ts)))
            self.assertLess(ts[-1],min(duration,180))
        self.assertLess(players.overview_targets(30.061)[-1],29)

    async def test_broader_coverage_wins_and_partial_frames_survive(self):
        rows=players.candidates(self.hits)
        async def attempt(browser,row):
            return dict(url=row["url"],partial=row["url"]!=V),self.pics
        with patch.object(players,"one",side_effect=attempt):
            got=await players.probe(None,rows)
        self.assertEqual([r["url"] for r,p in got],[V,A])
        self.assertFalse(got[0][0]["partial"])
        self.assertTrue(got[1][0]["partial"])

    async def test_playback_speed_does_not_decide_winning_film(self):
        async def attempt(browser,row):
            if row["url"]==A:
                await asyncio.sleep(.015)
            return dict(url=row["url"],partial=False),self.pics
        with patch.object(players,"one",side_effect=attempt):
            got=await players.probe(None,players.candidates(self.hits))
        self.assertEqual(got[0][0]["url"],A)

    async def test_automatic_only_when_needed(self):
        state=reference.configure("品牌15s TVC",[],develop=True)
        self.assertTrue(state["playback"])
        self.assertFalse(reference.configure("做广告片，不要联网",[],develop=True)["playback"])
        defs=reference.tools(loop.TOOLS,film=True,develop=True,playback=True)
        for name in ("find_references","develop_reference"):
            params=next(d["parameters"] for d in defs if d["name"]==name)
            self.assertIn("motion_question",params["required"])
        with patch.object(works.web,"web",AsyncMock(return_value=(dict(sources=self.hits),[]))), \
             patch.object(works,"inspect_link",AsyncMock(return_value=(dict(url=A,title="页",level="未取得画面"),[]))), \
             patch.object(players,"watch",AsyncMock(return_value=[self.ok])) as player:
            data,_=await works.find(self.root,"空间","film","",film=True)
            self.assertNotEqual(data["level"],"视频抽帧")
            player.assert_not_awaited()
            data,pics=await works.find(self.root,"空间","film","",film=True,motion_question="何时回头？")
            self.assertEqual(data["motion_question"],"何时回头？")
            self.assertEqual(data["works"][0]["times"],[.5,1.5,2.5])
            self.assertEqual(len(pics),3)
            self.assertEqual(await works.with_playback(self.hits,[self.ok]),[self.ok])
            player.assert_awaited_once()

    async def test_failed_first_candidate_does_not_hide_success(self):
        async def attempt(browser,row):
            if row["url"]==B:
                await asyncio.sleep(.01)
                return self.ok
            return dict(url=row["url"],level="播放器不可用"),[]
        with patch.object(players,"one",side_effect=attempt):
            got=await players.probe(None,players.candidates(self.hits))
        self.assertEqual(got[-1],self.ok)
        self.assertFalse(got[0][1])

    async def test_search_to_next_input_and_board(self):
        s=dict(items=[],ref=reference.configure("TVC 15s",[],develop=True),turn=0,urls=[],used=0)
        call=invoke("search_videos",query="street dance film")
        with patch.object(works.web,"web",AsyncMock(return_value=(dict(sources=self.hits),[]))), \
             patch.object(players,"watch",AsyncMock(return_value=[self.ok])):
            out=await loop.batch(self.root,s,[call])
        data,pics=decisions.tag(s,1,1,call,out[0])
        reference.collect(s,1,call,data)
        s["items"].append({"_visuals":loop.history_add(s,call,(data,pics))})
        b=dict(timing="",cards=[],turn=2)
        reference.attach_film(s,b,"E01-01 1-3")
        s["boards"]=[b]
        m=api.hydrate(reference.context(s),self.root)[-1]
        self.assertEqual(sum(i["type"]=="input_image" for i in m["content"]),3)
        self.assertEqual(len(b["film_keys"]),3)
        self.assertTrue(reference.has_film(s))
        self.assertIn("E01-01",b["timing"])
        self.assertIn(A,s["urls"])
