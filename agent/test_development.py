"""Exercise the production path offline. Real FFmpeg, simulated retrieval/LLM/image endpoint."""
import hashlib
import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch, AsyncMock
import loop, development, works, reference, decisions, board, actions, film_study
import imageio_ffmpeg
from project import Image
from api import read, write
from react_agent import vision
from test_board import invoke
from test_loop import answer
from test_reference import query, selection, render

def develop(source="E01-01",**changes):
    a=dict(source=source,number=1,observation="客厅里几个人互相看，脚伸进同一片前景",
           principle="视线把朋友连在一起，重复的鞋使群体感和产品同时可见",
           drop="客厅、地毯、围坐构图",scene="夜班车刹停，几双鞋前后错开，朋友互相扶稳",
           test="即使遮住标识，能从脚步配合和视线读出默契",
           keep="",work_query="transit commercial night group",visual_query="bus interior passengers",
           photo_query="night bus")
    return invoke(development.NAME,**{**a,**changes})

def select(original="E01-01",new="E02-01",reject=""):
    a=json.loads(selection(1,2)["arguments"])
    a.update(film_range="",reject_production=reject)
    a["cards"][0].update(source=original,adapt="让几双鞋共同入画")
    if new:
        a["cards"][1].update(source=new,number=1,adapt="车窗反光划过鞋面")
    else:
        a["cards"].pop()
    return invoke(board.SET,**a)

class Transfer(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.brief="做一支 15s TVC"
        self.s=dict(items=[dict(role="user",content=self.brief)],used=0,turn=0,urls=[],status="active",
                    ref=reference.configure(self.brief,[],develop=True))
        # Preserve the original two-search protocol for interrupted pre-study projects.
        self.s["ref"].pop("study_first",None)
        (self.root/"assets").mkdir()
        self.groups=[]
        for color in ("red","blue","yellow"):
            name="assets/"+color+".png"
            path=self.root/name
            Image.new("RGB",(120,160),color).save(path)
            raw=path.read_bytes()
            self.groups.append((dict(title=color,level="可附图照片",url="https://example.org/"+color),
                [dict(preview=vision.cache_preview(raw),file=name,sha256=hashlib.sha256(raw).hexdigest())]))
        self.first=works.assemble(self.groups[:1],"看作品")
        self.second=works.assemble(self.groups[1:2],"找实景")
        self.second[0]["notes"]=[]

    def collect(self,c,data):
        self.s["turn"]+=1
        turn=self.s["turn"]
        d,_=decisions.tag(self.s,turn,1,c,data)
        reference.collect(self.s,turn,c,d)

    async def test_two_searches_then_real_board_and_approval(self):
        shot=render(2)
        args=json.loads(shot["arguments"])
        # Even an explicit filename in the model's render call should not leak the inspiration.
        shot["arguments"]=json.dumps({**args,"reference":"assets/red.png"})
        batch=[select(),shot]
        outputs=[[query()],[develop()],deepcopy(batch),deepcopy(batch),answer()]
        fake_model=AsyncMock(side_effect=outputs)
        for i,calls in enumerate(outputs[:3],1):
            write(self.root/f"turn-{i:02}.json",dict(output=calls))
        (self.root/"image-01.png").write_bytes((self.root/"assets/yellow.png").read_bytes())
        with patch.object(loop,"request",fake_model),patch.object(works,"find",AsyncMock(side_effect=[self.first,self.second])) as find,\
             patch.object(actions,"request",AsyncMock(return_value=[dict(file="image-01.png")])) as paid:
            await loop.loop(self.root,self.s,0)
            paid.assert_not_awaited()
            self.assertEqual(self.s["turn"],2)
            self.assertEqual(find.await_args.args[2],"transit commercial night group")
            self.assertTrue(find.await_args.kwargs["film"])
            self.assertEqual(find.await_args.kwargs["exclude_keys"],{self.first[1][0][1]})
            for i,name in enumerate((works.FIND,development.NAME)):
                request=fake_model.await_args_list[i].args[2]
                self.assertEqual(request["tool_choice"],"required")
                allowed={name,"load_skill"}
                if name==development.NAME:
                    allowed.add(reference.CHOICE)
                self.assertEqual({t["name"] for t in request["tools"]},allowed)
            self.assertNotIn("tool_choice",fake_model.await_args_list[2].args[2])
            self.assertEqual(self.s["pending_board"]["production"],[2])
            args=json.loads(read(self.root/"pending.json")[1]["arguments"])
            self.assertEqual(args["reference"],"assets/blue.png")
            for term in ("视线","夜班车","客厅","脚步配合","车窗反光"):
                self.assertIn(term,args["prompt"])
            await loop.loop(self.root,self.s,1)
            self.assertEqual(find.await_count,2)
            self.assertEqual(paid.await_count,1)
            self.assertEqual(self.s["status"],"review")
            self.assertEqual(self.s["renders"][0]["references"],["assets/blue.png"])
            self.assertIn("transfer_check",next(iter(self.s["comparisons"].values())))
            self.assertEqual(self.s["studies"][-1]["development"]["number"],1)

    async def test_user_asset_gets_targeted_research_and_requested_identity(self):
        self.s["ref"]["assets"]=["assets/red.png"]
        self.s["items"][0]["content"]+="，保留这双鞋"
        await reference.initialize(self.root,self.s)
        self.assertEqual(reference.request_options(self.s)["tool_choice"]["name"],development.NAME)
        c=develop("E00-01",keep="保留这双鞋")
        with patch.object(works,"find",AsyncMock(return_value=self.second)):
            self.collect(c,(await loop.batch(self.root,self.s,[c]))[0])
        shot=render(1,2)
        staged=loop.prepare(self.root,self.s,[select("E00-01","E01-01"),shot])
        self.assertIn("board",staged[1][0])
        self.assertEqual(json.loads(shot["arguments"])["reference"],"assets/red.png|assets/blue.png")

    async def test_product_supplement_does_not_require_a_second_campaign(self):
        self.collect(query(),self.first)
        a=json.loads(develop(work_query="",visual_query="",photo_query="",product_query="brand release",
                            intent=dict(basis="品牌",open="具体款式",product="看细节"))["arguments"])
        photo=dict(preview=self.groups[1][1][0]["preview"],source="https://example.org/coat")
        with patch.object(works,"discover",AsyncMock()) as discover, \
                patch.object(works.web,"images",AsyncMock(return_value=({"images":[photo]},[]))) as images:
            data,pics=await development.search(self.root,self.s,a)
            self.assertEqual(len(pics),1)
            self.assertIn("development",data)
            images.assert_awaited_once_with("brand release")
            discover.assert_not_awaited()
            self.assertNotIn("video_search",data)
            self.assertTrue((await development.search(self.root,self.s,dict(a,product_query="")))[0]["not_sent"])

    async def test_no_fake_sources_and_no_original_only_render(self):
        self.first[0]["queries"]={"work":"transit commercial night group","visual":"old room"}
        self.collect(query(),self.first)
        with patch.object(works,"find",AsyncMock(return_value=self.second)) as find:
            for c in (develop("E99-01"),develop(number=4),develop(keep="照抄照片"),develop(scene=""),
                      develop(visual_query="old room")):
                data,_=await development.search(self.root,self.s,json.loads(c["arguments"]))
                self.assertTrue(data["not_sent"])
            find.assert_not_awaited()
            c=develop()
            self.collect(c,await development.search(self.root,self.s,json.loads(c["arguments"])))
        staged=loop.prepare(self.root,self.s,[select(new=None),render(1)])
        self.assertIn("error",staged[1][0])
        self.assertTrue(staged[2][0]["no_charge"])
        staged=loop.prepare(self.root,self.s,[select(),render(1)])
        self.assertTrue(staged[2][0]["no_charge"])
        staged=loop.prepare(self.root,self.s,[select(new=None,reject="只有外景，无法推断车内调度")])
        self.assertIn("未采用",staged[1][0]["board"]["insight"])

    async def test_player_cover_is_not_a_film_or_an_anchor(self):
        group=({**self.groups[0][0],"player":"Vimeo","level":"播放器页面配图"},self.groups[0][1])
        user=invoke("user_media")
        data,_=decisions.tag(self.s,0,1,user,works.assemble([group],"用户链接"))
        reference.collect(self.s,0,user,data)
        self.assertFalse(reference.has_film(self.s))
        self.assertFalse(reference.available(self.s))
        self.assertEqual(reference.request_options(self.s)["tool_choice"]["name"],works.FIND)
        self.assertIn("片名",loop.instructions(self.s))
        with self.assertRaises(ValueError):
            development.plan(self.s,json.loads(develop("E00-01")["arguments"]))

    async def test_duplicate_only_and_offline(self):
        self.collect(query(),self.first)
        with patch.object(works,"discover",AsyncMock(return_value=([],self.groups[:1]))),\
             patch.object(works.web,"images",AsyncMock(return_value=({},[]))),\
             patch.object(works.photos,"find",AsyncMock(return_value=({},[]))):
            c=develop()
            data,pics=await development.search(self.root,self.s,json.loads(c["arguments"]))
            self.assertFalse(pics)
            self.assertIn("未找到不同",data["notes"][-1])
            self.collect(c,(data,pics))
            self.assertEqual(reference.request_options(self.s),{})
        self.s["ref"]=reference.configure("制作短片，别联网",[],develop=True)
        self.assertFalse(self.s["ref"]["develop"])
        self.assertEqual(reference.request_options(self.s),{})
        self.assertIn("error",loop.prepare(self.root,self.s,[develop()])[1][0])

class Film(unittest.TestCase):
    def test_public_sources_and_player_boundary(self):
        page="https://example.org/film/"
        record={}
        embed='<title>Test film</title><iframe src="https://player.vimeo.com/video/123"></iframe>'
        works.player_lead(embed,page,record)
        self.assertEqual(record["title"],"Test film")
        self.assertIn("未读到原片",record["note"])
        self.assertEqual(works.films(embed,page),[])
        self.assertFalse(works.player("https://notyoutube.com/film"))
        self.assertEqual(works.player("https://youtu.be/123"),"YouTube")
        graph='<script type="application/ld+json">{"@graph":[{"@type":"VideoObject","contentUrl":"./stream"}]}</script>'
        self.assertEqual(works.films(graph,page),[page+"stream"])
        self.assertFalse(works.films('<video src="https://www.youtube.com/embed/123">',page))

    def test_timed_motion_and_noise_not_music(self):
        with tempfile.TemporaryDirectory() as d,patch.object(vision,"CACHE",Path(d)/"cache"):
            path=Path(d)/"clip.mp4"
            cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error",
                "-f","lavfi","-i","testsrc2=s=320x180:r=25:d=1",
                "-f","lavfi","-i","color=white:s=320x180:r=25:d=1",
                "-f","lavfi","-i","anoisesrc=d=0.15:r=8000:seed=5,adelay=1000,apad=whole_dur=2",
                "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]","-map","2:a",
                "-c:v","libx264","-c:a","aac",str(path)]
            subprocess.run(cmd,check=True,timeout=12,capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            meta,pics=works.frames(path)
            self.assertIn(1.,meta["cuts"])
            self.assertGreaterEqual(len(meta["dense_s"]),4)
            self.assertLess(max(meta["dense_s"]),1)
            self.assertTrue(set(meta["dense_s"]).issubset({p["time"] for p in pics}))
            self.assertLessEqual(len(pics),18)
            self.assertTrue(any(abs(row["rise"]-1)<.1 for row in meta["audio"]["near_cuts"]))
            self.assertEqual(film_study.energy(bytes(8000),[.1])["status"],"音轨接近静音")
            self.assertEqual(film_study.audio(path,1,[],"")["status"],"无音轨")
