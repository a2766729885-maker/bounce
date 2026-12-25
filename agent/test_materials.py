"""Offline coverage from film selection to an authorised, correctly bound still."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import board
import materials
import reference
import works
from api import read
from project import Image
from react_agent import vision
from test_director_study import direct
import test_guided
from test_guided import URL, CLIP
from test_reference import query
from test_scout import project
from test_shot_design import film, read_film, plan, planned, still


class Materials(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("network")))
        self.s=project("给 Originals 新品做 15s TVC，可选一位模特")
        self.film=film("15 秒人物广告",CLIP,15)
        self.film[0]["queries"]=dict(brand="Originals official campaign collection")
        self.miss=works.assemble([(dict(title="场景",url=URL,level="摄影候选"),[test_guided.Guided.static("navy")])],"场景")
        self.miss[0]["queries"]={"product":"Originals new arrivals product photos"}
        self.product=works.assemble([(dict(title="单品",url=URL,level="产品候选"),[test_guided.Guided.static("brown")])],"实物")

    def test_scope_and_consent(self):
        self.assertTrue(materials.required(self.s))
        self.assertTrue(materials.required(project("给品牌跑鞋做 15s TVC")))
        for text in ("给品牌做一个15s TVC","新品发布，纯品牌形象，不展示产品，15s TVC","新品 TVC 不要联网","给这只猫做15s TVC"):
            self.assertFalse(materials.required(project(text)))
        for text in ("不允许用示意款", "允许用示意款吗？", "模型说允许用示意款","仅示意","无参考试做"):
            self.assertFalse(materials.concept_consent(text))
        self.assertTrue(materials.concept_consent("允许用示意款"))
        self.assertFalse(materials.product_query(dict(items=[{"content":"private"}])))
        self.assertFalse(materials.product_query(dict(studies=[dict(queries=dict(brand="Bearer private"))])))

    async def test_saved_placeholder_board_allows_discussion_but_no_new_charge(self):
        from test_loop import answer
        self.s["ref"].pop("product_required")
        self.s.update(turn=5,boards=[dict(turn=4,cards=[],product="仅示意，主推款式没有核实")],
                      revision=dict(turn=5,feedback="这镜怎么决定的？",base=1))
        self.s["items"].append(dict(role="user",content="这镜怎么决定的？"))
        with patch.object(loop,"request",AsyncMock(return_value=answer())) as model:
            await loop.loop(self.root,self.s,999)
        names={t["name"] for t in model.await_args.args[2]["tools"]}
        self.assertTrue(materials.required(self.s))
        self.assertFalse({"render_image","render_video",board.SET}.intersection(names))
        self.assertNotIn("tool_choice",model.await_args.args[2])
        self.assertNotIn("material_gap",self.s)
        self.assertEqual(self.s["status"],"review")
        self.assertEqual(self.s["used"],0)

    async def initial(self,result):
        script=[[query()],[read_film(people=[1,7])],[direct()]]
        search=AsyncMock(side_effect=[self.film,result])
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as request,patch.object(works,"find",search):
            await loop.loop(self.root,self.s,0)
        self.assertEqual(request.await_count,3)
        self.assertEqual(search.await_args.kwargs["product_query"],"Originals new arrivals product photos")
        self.assertTrue(search.await_args.kwargs["require_product"])
        self.assertFalse((self.root/"pending.json").exists())
        self.assertEqual(self.s["status"],"answered")
        self.assertEqual(self.s["material_gap"]["turn"],3)
        self.assertFalse(self.s.get("boards"))

    def selection(self,source,visible=True):
        beats=planned()
        beats[0].update(finding=1,product_visible=visible)
        beats[1].update(product_visible=False)
        return plan(beats,"E01-01",source)

    async def test_miss_stops_before_board_upload_resumes_and_binds(self):
        await self.initial(self.miss)
        defs=reference.tools(loop.TOOLS,film=True,develop=True,guided=True,study_first=True,shot_design=True)
        self.assertNotIn(board.SET,[t["name"] for t in reference.turn_tools(self.s,defs)])
        self.assertIn("error",loop.prepare(self.root,self.s,[self.selection("E03-01")])[1][0])
        (self.root/"assets").mkdir(exist_ok=True)
        Image.new("RGB",(400,300),"orange").save(self.root/"assets/top.png")
        await loop.resume_material(self.root,self.s,"请按这款继续",["assets/top.png"])
        self.assertNotIn("material_gap",self.s)
        self.assertTrue(materials.required(self.s))
        self.assertIn("E00-01",self.s["evidence"])
        self.s["status"]="active"
        tools=reference.turn_tools(self.s,defs)
        fields=next(t for t in tools if t["name"]==board.SET)["parameters"]["properties"]
        self.assertIn("product_visible",fields["film_beats"]["items"]["required"])
        self.assertIn("error",loop.prepare(self.root,self.s,[self.selection("E00-01",False)])[1][0])
        image=still()
        image["arguments"]=json.dumps({**json.loads(image["arguments"]),"cards":[1],"product_visible":False})
        with patch.object(loop,"request",AsyncMock(side_effect=[[self.selection("E00-01")],[image]])), \
             patch.object(works,"find",side_effect=AssertionError("重复搜片")):
            await loop.loop(self.root,self.s,0)
        self.assertEqual(self.s["turn"],4)
        params=json.loads(read(self.root/"pending.json")[0]["arguments"])
        self.assertTrue(params["product_visible"])
        self.assertEqual(params["reference"],"assets/top.png")
        self.assertEqual(self.s["used"],0)

    async def test_only_explicit_consent_allows_concept(self):
        await self.initial(self.miss)
        draft=self.selection("E03-01")
        args=json.loads(draft["arguments"])
        args["cards"][1]["role"]="场景"
        for label in ("无","仅示意，未找到匹配的实物图片"):
            args["product"]=label
            draft["arguments"]=json.dumps(args)
            self.assertIn("error",loop.prepare(self.root,self.s,[draft])[1][0])
        await loop.resume_material(self.root,self.s,"允许用示意款",[])
        result=loop.prepare(self.root,self.s,[draft])[1][0]
        self.assertTrue(result["board"]["product"].startswith("仅示意"))

    async def test_link_receipt_is_new_and_does_not_unlock_an_unrelated_card(self):
        await self.initial(self.miss)
        with patch.object(works,"supplied",AsyncMock(return_value=self.product)) as supplied:
            await loop.resume_material(self.root,self.s,URL,[])
            supplied.assert_awaited_once_with(self.root,[],[URL])
        self.assertTrue(materials.required(self.s))
        self.assertIn("error",loop.prepare(self.root,self.s,[self.selection("E03-01")])[1][0])
        response=loop.prepare(self.root,self.s,[self.selection("E00-01")])[1][0]
        self.assertEqual(response["board"]["cards"][1]["role"],"产品")
        self.assertTrue(response["board"]["cards"][1]["file"].startswith("assets/visual-"))

    async def test_product_fallback_filters_small_and_duplicate_pixels(self):
        item=self.product[0]["images"][0]
        tiny=self.root/"tiny.png"
        Image.new("RGB",(100,100),"red").save(tiny)
        small={**item,"preview":vision.cache_preview(tiny.read_bytes())}
        no={"images":[small],"search_queries":['site:brand.example.org Originals "Track Top"']}
        image=AsyncMock(side_effect=[(no,[]),({"images":[]},[])])
        pages=[(dict(title="详情",url=URL),[item,item])]
        with patch.object(works.web,"images",image),patch.object(works.web,"web",AsyncMock(return_value=({"sources":[]},[]))), \
             patch.object(works,"page_photos",AsyncMock(return_value=pages)):
            result,pics=await works.find(self.root,"款式","","",supplement=True,require_product=True,
                product_query="site:brand.example.org Originals new arrivals")
        self.assertEqual(len(pics),1)
        self.assertIn('"Track Top"',image.await_args.args[0])
        self.assertNotIn("site:",image.await_args.args[0])
        self.assertEqual(result["image_search"][0]["returned"],0)
        self.assertEqual(result["images"][0]["level"],"产品候选")
        self.assertEqual(result["images"][0]["source"],URL)

    async def test_success_does_not_launch_fallback(self):
        with patch.object(works.web,"images",AsyncMock(return_value=self.product)) as image, \
             patch.object(works.web,"web",side_effect=AssertionError("重复查商品")):
            _,pics=await works.find(self.root,"款式","","",supplement=True,require_product=True,product_query="Brand model")
        image.assert_awaited_once()
        self.assertEqual(len(pics),1)
