"""Offline V5.4S contract tests. No paid requests, searches, or API keys."""
import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
from copy import deepcopy

import loop, reference, works, board, fieldwork, actions, decisions, photos
from api import read,write
from project import Image
from react_agent import vision
from test_board import invoke
from test_loop import answer
from bridge import config,connect

URL="https://example.org/work"
def query(term="summer film"):
    return invoke("find_references",question="片头如何引导注意力？",work_query=term,
                  visual_query="portrait",photo_query="denim")
def selection(*numbers):
    return invoke("set_reference_board",direction="从人物看向衣角",
        insight="借作品中手与背景的反差，把从头到尾盯住鞋改为先看人物",
        timing="自主设计，开场3秒，随后揭示，最后停留2秒",
        cards=[dict(source="E01-01",number=n,shot="转折",observe="光从背后照进来",
                    adapt="保留逆光"+str(n),exclude="原人物和商标",check="手有轮廓") for n in numbers])
def render(*numbers):
    return invoke("render_image",cards=list(numbers),reason="转折的首帧",prompt="新场景",ratio="16:9",reference="")

class References(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        brief="能不能给 adidas original 做15s的tvc"
        self.s=dict(items=[dict(role="user",content=brief)],used=0,turn=0,urls=[],status="active",
                    ref=reference.configure(brief,[]))
        path=self.root/"assets"
        path.mkdir()
        self.raw=[]
        for i,color in enumerate(["blue","orange","green"]):
            p=path/f"sample{i}.png"
            Image.new("RGB",(320,240),color).save(p)
            self.raw.append(p.read_bytes())
        self.names=[vision.cache_preview(raw) for raw in self.raw]
        self.results=works.assemble([
            (dict(title="作品",level="作品页配图",url=URL),[dict(preview=self.names[0])]),
            (dict(title="动作",level="可附图照片",url=URL),[dict(preview=self.names[1],
               file="assets/sample1.png",sha256=hashlib.sha256(self.raw[1]).hexdigest())])],"主角在哪里？")

    def found(self):
        data,pics=decisions.tag(self.s,1,1,query(),self.results)
        reference.collect(self.s,1,query(),data)
        self.s.update(turn=1)

    def test_route(self):
        self.assertEqual(reference.request_options(self.s)["tool_choice"]["name"],works.FIND)
        self.assertFalse(reference.configure("什么是TVC？",[])["enabled"])
        self.assertTrue(reference.configure("做一个品牌海报",[])["enabled"])
        self.assertTrue(reference.configure("给我做一支TVC，不要联网",[])["offline"])
        self.assertFalse(reference.configure("没有参考图，给我做TVC",[])["offline"])
        self.assertNotIn("assess_decision",[t["name"] for t in reference.tools(loop.TOOLS)])

    async def test_loop_approval_binding_and_web_summary(self):
        # Replay the exact same board and image request across the approval boundary.
        self.s["ref"]=reference.configure("设计一幅品牌海报",[])
        batch=[selection(1,2),render(1,2)]
        fake_model=AsyncMock(side_effect=[[query()],deepcopy(batch),deepcopy(batch),answer()])
        write(self.root/"turn-01.json",dict(output=[query()]))
        write(self.root/"turn-02.json",dict(output=batch))
        (self.root/"image-01.png").write_bytes(self.raw[2])
        with patch.object(loop,"request",fake_model),patch.object(works,"find",AsyncMock(return_value=self.results)) as find,\
             patch.object(actions,"request",AsyncMock(return_value=[dict(file="image-01.png")])) as paid:
            await loop.loop(self.root,self.s,0)
            self.assertEqual(self.s["turn"],1)
            first=fake_model.await_args_list[0].args[2]
            self.assertEqual(first["tool_choice"],"required")
            self.assertEqual({t["name"] for t in first["tools"]},{works.FIND,"load_skill"})
            self.assertNotIn("tool_choice",fake_model.await_args_list[1].args[2])
            self.assertTrue(self.s["pending_board"]["insight"])
            self.assertEqual(self.s["used"],0)
            paid.assert_not_awaited()
            args=json.loads(read(self.root/"pending.json")[1]["arguments"])
            self.assertEqual(args["reference"],"assets/sample1.png")
            self.assertIn("保留逆光1",args["prompt"])
            self.assertIn("附件1",args["prompt"])
            await loop.loop(self.root,self.s,1)
            find.assert_awaited_once()
            paid.assert_awaited_once()
            pixels=paid.await_args.args[2]["input"][0]["content"]
            self.assertEqual(pixels[0]["text"],args["prompt"])
            self.assertEqual(sum(z["type"]=="input_image" for z in pixels),1)
            self.assertEqual(self.s["status"],"review")
            self.assertEqual(self.s["renders"][0]["cards"],[1,2])
            self.assertEqual(len(self.s["comparisons"]),1)
            self.assertEqual(self.s["versions"][0]["files"],["image-01.png"])
            self.assertIn("只取得静态参考",self.s["answer"])
            self.assertIn("没有从原片核实剪辑节奏",self.s["answer"])
            self.assertNotIn("pending_board",self.s)
            self.assertTrue((self.root/"研究资料.html").is_file())

    async def test_no_pixels_research_again_and_hold(self):
        empty=(dict(sources=[dict(url=URL)],images=[],works=[]),[])
        with patch.object(works,"find",AsyncMock(return_value=empty)),\
             patch.object(loop,"request",AsyncMock(side_effect=[[query()],[query("other")],[render()],answer()])) as model,\
             patch.object(actions,"request",AsyncMock()) as paid:
            await loop.loop(self.root,self.s,12)
        self.assertTrue(model.await_args_list[1].args[2].get("tool_choice"))
        self.assertNotIn("tool_choice",model.await_args_list[2].args[2])
        paid.assert_not_awaited()
        self.assertIn("没有读到",self.s["answer"])
        self.assertFalse((self.root/"pending.json").exists())

    async def test_local_file_comes_first(self):
        self.s["ref"]=reference.configure("请用这图拍TVC",["assets/sample0.png"])
        await reference.initialize(self.root,self.s)
        self.assertFalse(reference.request_options(self.s))
        a=json.loads(selection(1)["arguments"])
        a["cards"][0]["source"]="E00-01"
        c=render(1)
        staged=loop.prepare(self.root,self.s,[invoke(board.SET,**a),c])
        self.assertNotIn(2,staged)
        self.assertEqual(json.loads(c["arguments"])["reference"],"assets/sample0.png")

    def test_wrong_source_cannot_reach_model(self):
        self.found()
        for choice,request in [(selection(1),render(7)),(selection(9),render(1)),(selection(1),render())]:
            self.assertTrue(loop.prepare(self.root,self.s,[choice,request])[2][0]["no_charge"])
        (self.root/"assets/sample1.png").write_bytes(self.raw[0])
        self.assertIn("变化",loop.prepare(self.root,self.s,[selection(2),render(1)])[2][0]["error"])

    def test_look(self):
        self.found()
        ask=invoke("ask_look",options=[dict(source="E01-01",number=i,title=str(i),change="调度") for i in [1,2]])
        out=loop.prepare(self.root,self.s,[ask])[1]
        reference.record(self.s,[ask],[out],2)
        self.assertEqual(self.s["status"],"choosing")
        written=deepcopy(self.s)
        reference.select(written,None,"第二张的光不错，但我想换个场景")
        self.assertEqual(written["status"],"active")
        self.assertNotIn("look",written)
        self.assertEqual(written["items"][-1]["content"],"第二张的光不错，但我想换个场景")
        skipped=deepcopy(self.s)
        reference.select(skipped,-1,"")
        self.assertIn("error",loop.prepare(self.root,skipped,[ask])[1][0])
        reference.select(self.s,2,"")
        self.assertIn("error",loop.prepare(self.root,self.s,[selection(1)])[1][0])
        self.assertIn("board",loop.prepare(self.root,self.s,[selection(2)])[1][0])

    def test_written_feedback_after_delivery(self):
        key="a"*32
        root=self.root/"runs"/key
        root.mkdir(parents=True)
        self.s.update(turn=2,renders=[dict(id="图 1",file="first.png",turn=1)])
        self.s["answer"]=reference.finish(root,self.s,"交付第一版")
        write(root/"state.json",self.s)

        def reply(text):
            execute=AsyncMock()
            with patch.object(loop,"ROOT",self.root),patch.object(loop.official,"configure"),\
                 patch.object(loop.official,"enabled",return_value=True),\
                 patch("sys.argv",["loop.py","--run",key,"--base","1","--reply="+text]):
                loop.main(execute)
            execute.assert_awaited_once()
            path,state,limit=execute.await_args.args
            self.assertEqual((path,limit),(root,0))
            self.assertEqual(state["items"][-1],dict(role="user",content=text))
            self.assertEqual(reference.request_options(state),{})
            return state

        # This is direction on a delivered version. Pure questions use the
        # separate no-tool exchange covered in test_video_question.
        feedback="开场感觉太短了。"
        state=reply(feedback)
        state.update(turn=3,status="answered")
        state["answer"]=reference.finish(root,state,"为了突出后面的人物动作。")
        self.assertEqual(state["change"]["feedback"],feedback)
        self.assertEqual(state["current_version"],1)
        self.assertEqual(len(state["versions"]),1)
        self.assertEqual(state["status"],"review")
        write(root/"state.json",state)

        feedback="喜欢开场，但最后两秒放慢。"
        state=reply(feedback)
        self.assertNotIn("change",state)
        state.update(turn=5,status="answered",edits=[dict(turn=4,file="new.mp4")])
        reference.finish(root,state,"已调整")
        self.assertEqual(state["current_version"],2)
        self.assertEqual(state["versions"][-1]["change"]["feedback"],feedback)
        self.assertEqual(state["versions"][-1]["base"],1)
        self.assertNotIn("revision",state)

    async def test_find_discovery_static_and_credit(self):
        photoset=dict(images=[dict(source=URL,file="assets/sample1.png",preview=self.names[1],author="photo")])
        still=dict(images=[dict(source=URL,preview=self.names[2])])
        search=([dict(url=URL)],[(dict(title="work",url=URL,level="作品页配图"),[dict(preview=self.names[0])])])
        with patch.object(works,"discover",AsyncMock(return_value=search)),patch.object(fieldwork,"images",AsyncMock(return_value=(still,[]))),\
             patch.object(photos,"find",AsyncMock(return_value=(photoset,[]))):
            d,v=await actions.tool(self.root,query(),None,[])
        self.assertEqual(len(v),3)
        self.assertEqual(d["images"][2]["author"],"photo")
        self.assertNotIn("file",d["images"][0])
        self.assertEqual(d["level"],"静态参考")
        self.assertIn("error",(await actions.tool(self.root,invoke("inspect_work",url=URL),None,[]))[0])
        self.assertIn("error",(await works.find(self.root,"why","sk-"+"8"*23,"pic"))[0])

    async def test_take_real_timing_from_local_cut(self):
        # Generate a silent fixture from three test colours with the production MCP.
        clips=[dict(file=f"assets/sample{i}.png",seconds=n) for i,n in enumerate([2,4,9])]
        async with connect(self.root,{"studio":config()["studio"]}) as registry:
            data,pics=await registry.call("mcp__studio__edit_timeline",
                            dict(clips=clips,width=320,height=240,fps=25,out="demo.mp4"))
        self.assertEqual(data["seconds"],15)
        meta,frames=works.frames(self.root/data["file"])
        self.assertEqual(meta["cuts"],[2.,6.])
        self.assertEqual(meta["seconds"],15.)
        self.assertEqual(meta["coverage"],dict(total=15,covered=15,missing=[]))
        self.assertEqual({int(x["time"]) for x in frames},set(range(15)))
        detail,ordered=works.frames(self.root/data["file"],dict(start_s=1.5,end_s=2.5,fps=10,count=10))
        self.assertEqual(len(ordered),10)
        self.assertEqual(detail["cuts"],[2.])
        self.assertTrue(all(1.5<=f["time"]<2.5 for f in ordered))
        self.assertNotEqual(ordered[0]["preview"],ordered[-1]["preview"])
        self.assertGreater(len(frames),3)
        self.assertEqual(works.films('<video><source src="/clip.mp4"></video>',URL),["https://example.org/clip.mp4"])
        self.assertFalse(works.films('<video src="http://127.0.0.1/secret.mp4">',URL))
        self.assertFalse(works.films('<iframe src="https://vimeo.com/123"></iframe>',URL))

    def test_rank_and_diversify(self):
        rows=[dict(url="https://foo.example/image",title="catalog"),
              dict(url=URL,title="Director studio commercial film"),
              dict(url=URL+"2",title="copy")]
        self.assertEqual(works.candidates(rows),[rows[1],rows[0]])

    def test_alternate_requires_single_image_credit_and_explicit_license(self):
        url="https://negativespace.co/coast/"
        raw='<h1 class="entry-title">Coast Free Stock Photo</h1> By Author in Nature. Download Coast with a CC0 license. <meta property="og:image" content="https://negativespace.co/wp-content/uploads/2022/02/negative-space-coast.jpg">'
        self.assertEqual(photos.photo_info(url,raw)["creator"],"Author")
        for invalid in (raw.replace("CC0","other"),raw.replace("negativespace.co","example.org"),raw.replace("By Author","")):
            self.assertIsNone(photos.photo_info(url,invalid))
        self.assertIsNone(photos.photo_info("https://example.org",raw))

    def test_seek_work_if_only_stock_and_keep_selected_pictures(self):
        self.found()
        self.s["evidence"]["E01-01"]["media"][0]["level"]="摄影候选"
        self.assertTrue(reference.needs(self.s))
        self.s["ref"]["attempts"]=2
        self.assertFalse(reference.needs(self.s))
        self.s["items"].append({"_visuals":self.results[1]})
        self.s["boards"]=[loop.prepare(self.root,self.s,[selection(2)])[1][0]["board"]]
        self.assertEqual(len(reference.context(self.s)[-1]["_visuals"]),1)
        self.assertEqual(len(self.s["items"][-1]["_visuals"]),2)

    def test_edit_feedback_uses_the_clip_lengths(self):
        self.found()
        self.s["boards"]=[loop.prepare(self.root,self.s,[selection(2)])[1][0]["board"]]
        call=invoke("mcp__studio__edit_timeline",clips=[
            dict(file="image-01.png",seconds=3.5),dict(file="image-02.png",seconds=11.5)])
        data=dict(file="output/demo.mp4",seconds=15)
        reference.record(self.s,[call],[(data,[])],3)
        self.assertIn("自主设计",data["reference_check"]["plan"])
        self.assertEqual(data["reference_check"]["actual"][-1][:2],[3.5,15])
        self.assertTrue(self.s["edits"][0]["stills_only"])

    async def test_no_lost_photos_when_work_query_too_long(self):
        with patch.object(works,"discover",AsyncMock(return_value=([],[]))) as work,\
             patch.object(fieldwork,"images",AsyncMock(return_value=({},[]))),\
             patch.object(photos,"find",AsyncMock(return_value=({"error":"照片服务限流"},[]))) as photo:
            data,_=await works.find(self.root,"导演如何调度","a"*171,"b","c"*150)
            self.assertEqual(len(work.await_args.args[0]),170)
            self.assertEqual(len(photo.await_args.args[1]),140)
            self.assertIn("照片服务限流",data["notes"])
            bad,_=await works.find(self.root,"导演如何调度","a"*171+" sk-"+"8"*24,"b")
            self.assertTrue(bad["not_sent"])
            reference.collect(self.s,1,query(),bad)
            self.assertEqual(self.s["ref"].get("attempts",0),0)
            work.assert_awaited_once()

    async def test_look_beyond_first_four_without_research_call(self):
        hits=[dict(url=f"https://studio{i}.example/film",title="commercial") for i in range(6)]
        async def check(hit):
            if hit==hits[4]:
                return dict(**hit,level="视频抽帧"),[{"time":1,"preview":self.names[0]}]
            return dict(**hit,level="作品页配图"),[]
        with patch.object(fieldwork,"web",AsyncMock(return_value=({"sources":hits},[]))) as q,\
             patch.object(works,"inspect_link",check):
            _,results=await works.discover("production",film=True,exclude=[hits[5]["url"]])
        self.assertEqual(len(results),5)
        self.assertEqual(results[4][0]["level"],"视频抽帧")
        q.assert_awaited_once()

    def test_tvc_uses_verified_sequence_not_two_unrelated_pictures(self):
        self.found()
        self.assertTrue(reference.primary(self.s))
        self.assertEqual(reference.request_options(self.s)["tool_choice"]["name"],works.FIND)
        self.assertIn("补搜",loop.instructions(self.s))
        with self.assertRaises(ValueError):
            reference.attach_film(self.s,{},"E01-01 1-2")
        data,pics=works.assemble([(dict(url=URL,title="片段",level="视频抽帧"),
            [dict(time=i,preview=self.names[i]) for i in (0,1)]),
            (dict(url=URL+"2",title="别的片",level="视频抽帧"),
            [dict(time=2,preview=self.names[2])])],"手势")
        decisions.tag(self.s,2,1,query(),(data,pics))
        self.s["turn"]=2
        self.assertEqual(reference.request_options(self.s),{})
        args=json.loads(selection(1)["arguments"])
        for invalid in ("","E02-01 1-3","E02-01 1-1","E04-01 1-2"):
            out=loop.prepare(self.root,self.s,[invoke(board.SET,film_range=invalid,**args),render(1)])
            self.assertIn("error",out[1][0])
            self.assertTrue(out[2][0]["no_charge"])
        b=loop.prepare(self.root,self.s,[invoke(board.SET,film_range="E02-01 1-2",**args)])[1][0]["board"]
        self.assertEqual(b["film_keys"],self.names[:2])
        self.assertIn("0–1 秒",b["timing"])
        self.assertIn("board",loop.prepare(self.root,self.s,[invoke(board.SET,film_range="舍弃",**args)])[1][0])

    def test_preserve_existing_approval(self):
        self.found()
        self.s["ref"].pop("film")
        self.assertFalse(reference.needs(self.s))
        self.assertNotIn("film_range",next(t for t in reference.tools(loop.TOOLS)
                       if t["name"]==board.SET)["parameters"]["properties"])
        self.assertIn("board",loop.prepare(self.root,self.s,[selection(1)])[1][0])
