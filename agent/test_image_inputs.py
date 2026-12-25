"""Check the actual still payload without sending requests or writing to projects."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop
import actions
import board
import reference
import video_inputs
from project import Image
from react_agent import vision
from test_board import invoke
from test_scout import project


class ImageInputs(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.state = project("给品牌做一支15秒圣诞TVC")
        (self.root/"assets").mkdir()
        cards = []
        for i,role in enumerate(["原理","产品","产品","人物","场景"],1):
            file = f"assets/visual-{i}.png"
            Image.new("RGB",(120,90),(i*35,40,70)).save(self.root/file)
            key = vision.cache_preview((self.root/file).read_bytes())
            cards.append(dict(key=key,role=role,file=file if i>1 else "",source="E",number=i,
                              check="检查空间",adapt="保留低窗台",shot="试镜"))
        d = dict(key=cards[0]["key"],keep="",source="E",number=1,finding=1)
        self.book = dict(cards=cards,turn=8,development=d,production=[2,3,4,5],
                         film_beats=[dict(asset_cards=[4,5],product_visible=False,adapt="人物站在橱窗前"),
                                     dict(asset_cards=[2,3,5],product_visible=True,adapt="鞋与水面倒影同框")])
        self.state.update(turn=17,boards=[self.book],evidence={"E":{"media":[],"turn":4}},
                          studies=[dict(turn=4,findings=[dict(id=1,keys=[d["key"]],times=[])]),
                                   dict(turn=5,development=d)])

    def still(self,**kwargs):
        args = dict(reason="第2段空景合成底板",prompt="只有街边石板和水中倒影",ratio="16:9",
                    beats=[2],person_use="不出镜",product_visible=False,reference="",cards=[])
        return invoke("render_image",**{**args,**kwargs})

    def ready(self,call):
        self.assertEqual(loop.prepare(self.root,self.state,[call]),{})
        return json.loads(call["arguments"])

    def blocked(self,call):
        result = loop.prepare(self.root,self.state,[call])[1][0]
        self.assertTrue(result["not_sent"] and result["no_charge"])
        return result["error"]

    async def test_set_plate_uses_scene_only_through_payload_and_review(self):
        call = self.still(layer="场景底板")
        args = self.ready(call)
        self.assertEqual(args["cards"],[5])
        self.assertFalse(args["product_visible"])
        self.assertTrue(self.book["film_beats"][1]["product_visible"])
        self.assertEqual(self.ready(call),args)
        with patch.object(actions,"request",AsyncMock(return_value=[dict(file="image-01.png")])) as send:
            result = await actions.tool(self.root,call,1,[],authored=True)
        self.assertEqual(send.await_args.kwargs["image_settings"]["references"],["assets/visual-5.png"])
        (self.root/"image-01.png").write_bytes((self.root/args["reference"]).read_bytes())
        observed = board.observe(self.root,self.state,[call],[result],18)
        comp = observed[0][0]["comparison"]
        self.assertEqual([c["card"] for c in comp["checks"]],[5])
        self.assertNotIn("direction_check",comp)
        self.assertIn("仅验收背景",comp["next"])
        reference.record(self.state,[call],observed,18)
        self.assertIn("场景底板",self.state["renders"][0]["reference_use"])
        self.state["reviews"]=[dict(comparison=comp["comparison_id"],verdict="keep")]
        video = dict(mode="first",inputs=[dict(file="image-01.png")],beats=[2],reason="鞋",prompt="落脚")
        missing,_,warnings = video_inputs.inspect(self.state,self.book,video)
        self.assertEqual(set(missing),{2,3})
        self.assertIn("空景底板",warnings[0])

    def test_legacy_plate_omissions_and_missing_beats(self):
        for i,reason in [(2,"尾镜的原创空景合成底板试稿，这次不附公开下载照"),
                         (1,"开场未点灯的原创置景底板，不发送任何公开网络图片")]:
            args = self.ready(self.still(beats=[i],reason=reason))
            self.assertEqual((args["layer"],args["cards"],args["reference"]),("纯文字底板",[],""))
        error = self.blocked(self.still(beats=[]))
        for detail in ("参考板已选","beats","场景底板","5场景","2→[2, 3, 5]"):
            self.assertIn(detail,error)
        self.assertNotIn("set_reference_board",error)
        self.state["items"].append(dict(role="user",content="不要使用场景参考图"))
        self.assertEqual(self.ready(self.still(layer="场景底板"))["reference"],"")
        self.assertIn("纯文字底板",self.blocked(self.still(layer="纯文字底板",cards=[5])))

    def test_frame_cannot_opt_out_of_product_by_omitting_visibility(self):
        args = self.ready(self.still(layer="镜头画面",reason="成片最后一帧"))
        self.assertEqual(args["cards"],[2,3,5])
        self.assertTrue(args["product_visible"])
        self.assertEqual(self.ready(self.still(layer="镜头画面",cards=[3]))["cards"],[3])
        self.assertEqual(self.ready(self.still(beats=[1],person_use="对照外观",reason="全景"))["cards"],[4])
        self.assertIn("仅画空背景",self.blocked(self.still(layer="场景底板",product_visible=True)))
        self.assertIn("仅画空背景",self.blocked(self.still(layer="场景底板",cards=[4])))
        self.assertIn("仅画空背景",self.blocked(self.still(layer="纯文字底板",person_use="对照外观")))
        self.book["film_beats"][1].pop("asset_cards")
        self.assertIn("产品卡",self.blocked(self.still(layer="镜头画面")))

    def test_tool_contract_tracks_active_board_without_mutating_manifest(self):
        tools = reference.tools(loop.TOOLS,film=True,guided=True,study_first=True,
                                shot_design=True,subject_checks=True)
        def schema(entries):
            return next(t["parameters"] for t in entries if t["name"]=="render_image")
        params = schema(reference.turn_tools(self.state,tools))
        self.assertIn("layer",params["required"])
        self.assertEqual(params["properties"]["beats"]["minItems"],1)
        self.assertEqual(params["properties"]["beats"]["items"]["enum"],[1,2])
        self.assertIn("5场景",params["properties"]["beats"]["description"])
        self.assertNotIn("layer",schema(tools)["required"])

    async def test_unapproved_plate_stops_before_image_request(self):
        with patch.object(loop,"refresh_research",AsyncMock()), \
             patch.object(loop,"request",AsyncMock(return_value=[self.still(layer="场景底板")])), \
             patch.object(actions,"request",side_effect=AssertionError("image submission")):
            await loop.loop(self.root,self.state,0)
        pending = loop.read(self.root/"pending.json")
        self.assertEqual(json.loads(pending[0]["arguments"])["reference"],"assets/visual-5.png")
        self.assertEqual(self.state["used"],0)
