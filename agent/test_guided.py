"""Public reference discovery through to the outgoing image payload, without API calls."""
import base64
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

import loop, actions, board, decisions, film_study, photos, players, reference, works
from project import Image
from react_agent import vision
from test_board import invoke
from test_players import picture
from test_scout import project


URL="https://brand.example.org/newsroom/collection"
CLIP="https://www.youtube.com/watch?v=abcdefghijk"


def intent():
    return dict(basis="用户指定品牌和片长",open="人物关系还是材质表现",brand="核查系列",
                work="比较人物调度",visual="看环境光对材质的影响",photo="")


def beats():
    return [dict(through=frame,observe="观察"+str(frame),logic="动作呼应",adapt=change,until_s=end)
            for frame,change,end in [(4,"建立空间",2),(11,"回应手势",12),(15,"回到产品",15)]]


class Guided(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("unexpected request")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("unexpected request")))
        self.s=project("给品牌做个 15s TVC")

    @staticmethod
    def static(color):
        buffer=io.BytesIO()
        Image.new("RGB",(360,250),color).save(buffer,"PNG")
        return dict(preview=vision.cache_preview(buffer.getvalue()),source=URL)

    async def test_same_turn_brand_recovery_and_wider_visual_query(self):
        brand=self.static("blue")
        alt={**self.static("red"),"engine":"图片服务"}
        page=dict(url=URL,title="brand",level="作品页配图")
        results=({"sources":[dict(url=URL,title="new collection")],"engine":"Bing","fallback":"HTTP 503"},[])
        calls=AsyncMock(side_effect=[(dict(images=[],notes=["HTTP 429"]),[]),(dict(images=[alt]),[])])
        with patch.object(works,"discover",AsyncMock(return_value=([],[]))), \
             patch.object(works.web,"web",AsyncMock(return_value=results)), \
             patch.object(works,"page_photos",AsyncMock(return_value=[(page,[brand])])) as opened, \
             patch.object(works.web,"images",calls):
            data,pics=await works.find(self.root,"看产品","campaign","fabric shadow",brand_query="brand",
                intent=intent(),visual_retry="textile")
        opened.assert_awaited_once()
        self.assertEqual([x.args[0] for x in calls.await_args_list],["fabric shadow","textile"])
        self.assertEqual({k for _,k in pics},{alt["preview"],brand["preview"]})
        self.assertEqual(data["image_search"][0]["notes"],["HTTP 429"])
        self.assertEqual(data["brand_history"]["fallback"],"HTTP 503")
        self.assertEqual(data["intent"],intent())
        self.assertEqual([x["numbers"] for x in data["works"]],[[1],[2]])

    async def test_undisclosed_goals_and_private_terms_not_sent(self):
        for extra in [dict(intent={}),dict(product_query="sk-"+"8"*28),dict(visual_retry="sk-"+"9"*26)]:
            data,_=await works.find(self.root,"比较","shoe campaign","studio",**extra)
            self.assertTrue(data["not_sent"])

    async def test_skip_unrelated_music_but_keep_ad(self):
        rows=[dict(url=CLIP,title="Solo [Official Video]"),
              dict(url="https://youtu.be/bbbbbbbbbbb",title="Shoe campaign film")]
        with patch.object(works.web,"web",AsyncMock(return_value=({"sources":rows},[]))), \
             patch.object(players,"watch",AsyncMock(return_value=[])) as watch:
            trace={}
            await works.discover(works.YT_PREFIX+"solo runners commercial",watch=True,trace=trace)
            self.assertEqual(watch.await_args.args[0],rows[1:])
            self.assertEqual(trace["rejected"],[rows[0]["title"]])

    def test_coverage_requires_each_second_not_a_frame_count(self):
        info,_=players.overview([(i+.2,picture(i%3)) for i in range(15)],15,[],"")
        self.assertFalse(info["partial"])
        partial,_=players.overview([(i+.2 if i!=8 else 7.6,picture(i%3)) for i in range(15)],15,[],"")
        self.assertTrue(partial["partial"])
        self.assertEqual(partial["coverage"]["missing"],[8])

    async def test_seek_failed_second_only(self):
        from unittest.mock import MagicMock
        import sys
        page=MagicMock()
        video=page.frame_locator.return_value.locator.return_value.first
        video.evaluate=AsyncMock(return_value=15)
        video.wait_for=AsyncMock()
        samples=[(i+.23,picture(i%3)) for i in range(15) if i!=6]
        with patch.object(players,"sample_window",AsyncMock(return_value=samples)) as initial, \
             patch.object(players,"capture",AsyncMock(return_value=(6.5,picture(1)))) as recover:
            info,pics=await players.sample(page,{},15)
            self.assertEqual(initial.await_args.args[-1]["count"],15)
            self.assertEqual(recover.await_count,1)
            self.assertEqual(len(pics),15)
            self.assertFalse(info["partial"])

    async def test_partial_playback_survives_timeout(self):
        from unittest.mock import MagicMock
        import sys
        page=MagicMock()
        video=page.frame_locator.return_value.locator.return_value.first
        video.evaluate=AsyncMock(return_value=80)
        video.wait_for=AsyncMock()
        async def interrupted(page,duration,window):
            window["observed"].extend((i+.22,picture(i%3)) for i in range(20))
            raise TimeoutError
        with patch.object(players,"sample_window",interrupted), \
             patch.object(players,"capture",AsyncMock(return_value=None)):
            info,pics=await players.sample(page,{},80)
        self.assertTrue(info["partial"])
        self.assertEqual(len(pics),20)
        self.assertEqual(info["coverage"]["covered"],20)

    def production(self):
        # Resume projects whose frozen manifest still uses film_range and through.
        self.s["ref"].pop("study_first",None)
        media=[dict(time=i+.23,preview=vision.cache_preview(picture(i%3))) for i in range(15)]
        groups=[(dict(title="short film",level="视频抽帧",url=CLIP),media),
                (dict(title="campaign",level="作品页配图",url=URL),[self.static("white")])]
        newer=[(dict(title="street",level="摄影候选",url=URL),[self.static("blue"),self.static("green")])]
        for n,group in enumerate((groups,newer),1):
            call=invoke("find_references" if n==1 else "develop_reference")
            data,pics=works.assemble(group,"test")
            if n==2:
                data["development"]=dict(source="E01-01",number=1,key=media[0]["preview"],
                    scene="街头",principle="空间关系",drop="背景",test="可见",keep="")
            data,_=decisions.tag(self.s,n,1,call,(data,pics))
            reference.collect(self.s,n,call,data)
        self.s.update(turn=2)
        cards=[dict(source=receipt,number=index,role=role,shot="02",observe="可见",adapt="保留"+role,
               exclude="人物身份",check="材质") for receipt,index,role in [
               ("E01-01",1,"原理"),("E01-01",16,"产品"),("E02-01",1,"场景"),("E02-01",2,"美术")]]
        return dict(product="白色跑服",direction="新的广告",insight="对比",timing="按动作组织",
                    cards=cards,film_range="E01-01 1-15",film_beats=beats())

    def test_whole_film_transfer_and_real_time_check(self):
        args=self.production()
        for change in (dict(film_range="E01-01 12-15"),dict(film_beats=[]),dict(film_beats=beats()[:-1]),
                       dict(film_beats=[*beats()[:2],dict(beats()[-1],until_s=11)])):
            staged=loop.prepare(self.root,self.s,[invoke(board.SET,**{**args,**change})])
            self.assertIn("error",staged[1][0])
        edit=film_study.edit_check(beats_with_starts(),[[0,2,"a"],[2,14,"b"]],[dict(file="a",beats=[1]),dict(file="b",beats=[2])])
        self.assertEqual(edit["delta_s"],-1)
        self.assertEqual(edit["phases"][2]["check_match"],["b"])

    async def test_shot_receives_exact_photos_and_own_beats(self):
        args=self.production()
        shot=invoke("render_image",prompt="新的画面",ratio="16:9",reason="测试",
                    cards=[1,3,4],product_visible=True,beats=[2],reference="")
        calls=[invoke(board.SET,**args),shot]
        staged=loop.prepare(self.root,self.s,calls)
        self.assertNotIn(2,staged)
        b=staged[1][0]["board"]
        self.assertFalse(b["cards"][0]["file"])
        self.assertIn("回应手势",b["timing"])
        with patch.object(actions,"request",AsyncMock(return_value=[])) as send:
            await actions.tool(self.root,shot,1,[])
        parts=send.await_args.args[2]["input"][0]["content"]
        pictures=[base64.b64decode(p["image_url"].split(",")[1]) for p in parts if p["type"]=="input_image"]
        self.assertEqual(len(pictures),3)
        self.assertEqual([Image.open(io.BytesIO(x)).getpixel((0,0))[:3] for x in pictures],
                         [(0,0,255),(0,128,0),(255,255,255)])
        self.assertIn("回应手势",parts[0]["text"])
        self.assertNotIn("回到产品",parts[0]["text"])
        self.assertEqual(json.loads(shot["arguments"])["cards"],[1,3,4,2])
        self.s.update(boards=[b],turn=3)
        (self.root/b["cards"][1]["file"]).write_bytes(b"changed")
        self.assertTrue(loop.prepare(self.root,self.s,[shot])[1][0]["no_charge"])

    async def test_person_attachment_and_review_scope(self):
        plan=self.production()
        plan["cards"][3]["role"]="人物"
        b=loop.prepare(self.root,self.s,[invoke(board.SET,**plan)])[1][0]["board"]
        self.s.update(boards=[b],turn=3)
        def shot(mode):
            return invoke("render_image",prompt="一人走入光区",ratio="16:9",reason="走位",
                          cards=[3],person_use=mode,product_visible=False,beats=[2],reference="")
        c=shot("对照外观")
        self.assertEqual(loop.prepare(self.root,self.s,[c]),{})
        args=json.loads(c["arguments"])
        self.assertEqual(args["cards"],[3,4])
        self.assertEqual(args["reference"].split("|"),[b["cards"][2]["file"],b["cards"][3]["file"]])
        with patch.object(actions,"request",AsyncMock(return_value=[])) as send:
            await actions.tool(self.root,c,1,[],authored=True)
        self.assertEqual(send.await_args.kwargs["image_settings"]["references"][-1],b["cards"][3]["file"])
        alt=shot("替身试位")
        self.assertEqual(loop.prepare(self.root,self.s,[alt]),{})
        self.assertEqual(json.loads(alt["arguments"])["cards"],[3])
        for mode,check,expected in [("替身试位","不涉及","limited"),("对照外观","无法核对","limited"),
                                    ("对照外观","外观符合","keep")]:
            self.s["comparisons"]={"C01":dict(turn=2,person_use=mode)}
            review=invoke(board.REVIEW,comparison="C01",verdict="keep",difference="走位可见",action="待定",person_check=check)
            self.assertEqual(board.stage(self.root,self.s,[review])[1][0]["review"]["verdict"],expected)
        b["cards"][3]["file"]=""
        self.assertTrue(loop.prepare(self.root,self.s,[shot("对照外观")])[1][0]["no_charge"])

    def test_reject_bad_product_and_frame_as_attachment(self):
        args=self.production()
        for role in ("原理","人物"):
            altered=copy.deepcopy(args)
            altered["cards"][1]["role"]=role
            self.assertIn("error",loop.prepare(self.root,self.s,[invoke(board.SET,**altered)])[1][0])
        with self.assertRaises(ValueError):
            photos.use_seen_photo(self.root,dict(role="场景",url=CLIP,level="视频抽帧",time=0))
        with self.assertRaises(ValueError):
            photos.use_seen_photo(self.root,dict(role="产品",url=URL,level="作品页配图",key=vision.cache_preview(picture(1))))

    def test_strict_schemas_and_legacy_compatibility(self):
        def check(node):
            if node["type"]=="object":
                self.assertEqual(set(node["properties"]),set(node["required"]))
                for v in node["properties"].values():
                    check(v)
            if node["type"]=="array":
                check(node["items"])
        for guided in (True,False):
            definitions=reference.tools(loop.TOOLS,film=True,develop=True,playback=True,scout=True,guided=guided)
            for tool in definitions:
                check(tool["parameters"])
                if tool["name"]==board.SET:
                    self.assertEqual("film_beats" in tool["parameters"]["properties"],guided)
        self.assertNotIn("role",board.CARD)


def beats_with_starts():
    return [dict(b,start_s=t) for b,t in zip(beats(),[0,2,12])]
