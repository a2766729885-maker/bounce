"""No remote requests. Follow production cards through draft, edit and local payload."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop
import director_study
import video_agent
import video_draft
import video_inputs as inputs
import video_models
from project import Image
from test_video import action, MINI


class VideoInputs(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.submit=self.enterContext(patch("video88.generate",new_callable=AsyncMock))
        self.upload=self.enterContext(patch("video88.material",new_callable=AsyncMock))
        (self.root/"assets").mkdir()
        self.shoe,self.shop,self.person=["assets/"+x+".png" for x in ("shoe","shop","cast")]
        for f in [self.shoe,self.shop,self.person,"image-01.png"]:
            Image.new("RGB",(128,72),"green").save(self.root/f)
        self.book=dict(turn=7,cards=[
            dict(role="原理",file="",key="a"),
            dict(role="产品",file=self.shoe,key="b",shot="鞋侧特写和之后的全景"),
            dict(role="场景",file=self.shop,key="c",shot="全片同一空间"),
            dict(role="人物",file=self.person,key="d",shot="看镜头")],
            film_beats=[
                dict(start_s=0,until_s=2,product_visible=False,adapt="看镜头，轻抬眉"),
                dict(start_s=2,until_s=5,product_visible=True,adapt="鞋侧近景，鞋尖点地"),
                dict(start_s=5,until_s=15,product_visible=True,adapt="全景，树亮后转身微笑")])
        inputs.link_beats(self.book,[dict(asset_cards=x) for x in [[3,4],[3],[2,3,4]]])
        brief="15秒 TVC，固定机位"
        self.s=dict(items=[dict(role="user",content=brief)],turn=12,status="active",used=2,
            boards=[self.book],ref=dict(loop.reference.configure(brief,[],develop=True),draft_only=True),
            video=dict(required=True,models=[MINI]),urls=[])

    def tearDown(self):
        self.submit.assert_not_awaited()
        self.upload.assert_not_awaited()

    def draft(self,beats=(2,),files=(),**kwargs):
        args=dict(mode="reference" if files else "text",images=list(files),beats=list(beats),
                  reason="试验鞋面读图",prompt="足尖点地",purpose="成片",omissions=[])
        return action(**{**args,**kwargs})

    def proposal(self,*calls):
        return video_agent.approval(self.root,self.s,list(calls))

    def test_uploaded_cast_photo_applies_only_to_matching_shots_and_board(self):
        self.s["person_material"]=dict(board_turn=7,files=["assets/upload.png"])
        Image.new("RGB",(128,72),"orange").save(self.root/"assets/upload.png")
        def inspect(beat, files):
            plan=self.proposal(self.draft((beat,),files))["plans"][0]
            return inputs.inspect(self.s,self.book,plan)
        missed,_,warnings=inspect(1,[self.shop,self.person])
        self.assertIn("补充的人物照片",warnings[0])
        self.assertEqual(missed[4]["file"],"assets/upload.png")
        self.assertFalse(inspect(1,[self.shop,"assets/upload.png"])[0])
        self.assertFalse(inspect(2,[self.shop,self.shoe])[2])
        self.book["turn"]=8
        self.assertFalse(inspect(1,[self.shop,self.person])[0])
        self.assertEqual(self.book["cards"][3]["file"],self.person)

    def test_card_contract_and_product_backfill(self):
        item=director_study.beat_schema(True)["items"]
        self.assertIn("asset_cards",item["required"])
        self.assertIn("product_visible",item["required"])
        self.assertEqual(set(inputs.expected(self.book,[2])),{2,3})
        self.assertEqual(set(inputs.expected(self.book,[1])),{3,4})
        for pick in [True,1,5]:
            with self.assertRaises(ValueError):
                inputs.link_beats(self.book,[dict(asset_cards=[pick])])
        self.book["cards"].append(dict(role="产品",file="assets/other.png"))
        with self.assertRaisesRegex(ValueError,"产品卡"):
            inputs.link_beats(self.book,[dict(asset_cards=[]),dict(asset_cards=[3])])

    async def test_return_incomplete_proposal_and_preview_corrected_files(self):
        missing=[self.draft([1],[self.shop])]
        corrected=[self.draft([1],[self.person,self.shop])]
        with patch.object(loop,"request",AsyncMock(side_effect=[missing,corrected])) as model:
            await loop.loop(self.root,self.s,0)
        self.assertEqual(model.await_count,2)
        note=loop.read(self.root/"tool-13-01.json")[0]
        self.assertTrue(note["not_sent"])
        self.assertIn(self.person,note["notice"])
        self.assertNotIn(self.shop,note["notice"])
        self.assertNotIn(self.shoe,note["notice"])
        plan=self.s["pending_video"]["plans"][0]
        self.assertEqual([x["file"] for x in plan["inputs"]],[self.person,self.shop])
        self.assertEqual(self.s["used"],2)
        data=video_models.payload(plan,["cast","set"])
        self.assertEqual(data["images"],["cast","set"])
        self.assertNotIn("purpose",data)
        self.assertNotIn("omissions",data)

    async def test_autobind_before_first_preview_and_stable_resume(self):
        with patch.object(loop,"request",AsyncMock(return_value=[self.draft()])) as model:
            await loop.loop(self.root,self.s,0)
        self.assertEqual(model.await_count,1)
        self.assertFalse((self.root/"tool-13-01.json").exists())
        pending=self.s["pending_video"]
        self.assertEqual([x["file"] for x in pending["plans"][0]["inputs"]],[self.shoe,self.shop])
        self.assertEqual(pending["plans"][0]["mode"],"reference")
        self.assertTrue(pending["plans"][0]["prompt"].startswith("足尖点地\n参考图1"))
        self.assertIn("参考图2",pending["plans"][0]["prompt"])
        self.assertEqual(video_agent.approval(self.root,self.s,pending["calls"],edited=True),pending)
        await loop.loop(self.root,self.s,0)
        self.assertEqual(self.s["pending_video"],pending)

    async def test_rights_review_at_approval_and_manual_removal_is_final(self):
        self.s["items"].append(dict(role="user",content="不要让我手动补产品图，不要因为使用权限就不用商品图"))
        c=self.draft([2],[self.shop],omissions=[dict(card=2,reason="商品图权限未核实，改用文字")])
        with patch.object(loop,"request",AsyncMock(return_value=[c])) as model:
            await loop.loop(self.root,self.s,0)
        self.assertEqual(model.await_count,1)
        pending=self.s["pending_video"]
        plan=pending["plans"][0]
        self.assertEqual([x["file"] for x in plan["inputs"]],[self.shop,self.shoe])
        self.assertEqual(plan["omissions"],[])
        self.assertIn("参考图2",plan["prompt"])
        advice=video_draft.catalog(self.root,self.s)["advice"][0]
        self.assertEqual([x["card"] for x in advice["attachments"]],[3,2])
        self.assertFalse(advice["warnings"])
        self.assertEqual(video_models.payload(plan,["set","product"])["images"],["set","product"])
        edit=json.loads(pending["calls"][0]["arguments"])
        edit["images"]=[self.shop]
        video_draft.apply(self.root,self.s,dict(action="edit_video",clip=0,edit=edit,videoToken=pending["token"]))
        await loop.loop(self.root,self.s,0)
        updated=self.s["pending_video"]
        self.assertNotEqual(updated["token"],pending["token"])
        self.assertEqual([x["file"] for x in updated["plans"][0]["inputs"]],[self.shop])
        self.assertEqual(updated["plans"][0]["prompt"],"足尖点地")

    def test_damaged_product_does_not_block_another_angle(self):
        side="assets/side.png"
        Image.new("RGB",(128,72),"blue").save(self.root/side)
        self.book["cards"].append(dict(role="产品",file=side))
        self.book["film_beats"][1]["asset_cards"]=[3,2,5]
        self.book["cards"][1]["sha256"]="changed"
        calls=[self.draft(omissions=[dict(card=2,reason="未核权"),dict(card=5,reason="未授权")])]
        result,_=video_agent.review_proposal(self.root,self.s,calls,self.proposal(*calls))
        plan=result["plans"][0]
        self.assertEqual([x["file"] for x in plan["inputs"]],[side,self.shop])
        self.assertEqual([o["card"] for o in plan["omissions"]],[2])

    def test_two_angles_remain_numbered_after_an_edit(self):
        side="assets/side.png"
        Image.new("RGB",(128,72),"blue").save(self.root/side)
        self.book["cards"].append(dict(role="产品",file=side))
        self.book["film_beats"][1]["asset_cards"]=[3,2,5]
        calls=[self.draft(files=[self.shop],prompt="参考图只用窗框位置",
                          omissions=[dict(card=2,reason="待核权"),dict(card=5,reason="用文字描述")])]
        result,_=video_agent.review_proposal(self.root,self.s,calls,self.proposal(*calls))
        plan=result["plans"][0]
        self.assertTrue(plan["prompt"].startswith("参考图1只用窗框位置\n参考图2、3仅还原"))
        files=[x["file"] for x in plan["inputs"]]
        self.assertEqual(files,[self.shop,self.shoe,side])
        self.assertEqual(plan["omissions"],[])
        self.assertEqual(inputs.update_captions(plan["prompt"],files,[self.shop,side]),
                         plan["prompt"].replace("2、3","2"))
        self.assertEqual(inputs.update_captions(plan["prompt"],files,[self.shop]),"参考图1只用窗框位置")

    def test_bound_capacity_prioritizes_product_over_set(self):
        self.s["video"]["models"]=["kling-3.0-omni"]
        calls=[self.draft([3],[self.person],model="kling-3.0-omni",resolution="1080p")]
        result=inputs.complete_inputs(self.s,calls,self.proposal(*calls),root=self.root)
        self.assertEqual(json.loads(result[0]["arguments"])["images"],[self.person,self.shoe])
        self.assertEqual(inputs.excluded_roles("不要自己用商品图"),{"产品"})
        self.assertEqual(inputs.excluded_roles("不用我自己补产品图"),set())

    def test_repair_never_replaces_endpoints_or_includes_cast_or_omitted_cards(self):
        calls=[self.draft([1]),self.draft(files=[self.shop],mode="first"),
               self.draft([3],omissions=[dict(card=3,reason="布景已换")])]
        batch=self.proposal(*calls)
        change=inputs.complete_inputs(self.s,calls,batch)
        self.assertEqual(json.loads(change[0]["arguments"])["images"],[self.shop])
        self.assertEqual(change[1],calls[1])
        self.assertEqual(json.loads(change[2]["arguments"])["images"],[self.shoe])
        self.s["items"].append(dict(role="user",content="不要自动添加参考图"))
        self.assertEqual(inputs.complete_inputs(self.s,calls,batch),calls)

    def test_incompatible_model_does_not_switch_or_submit(self):
        self.s["video"]["models"]=["kling-3.0"]
        calls=[self.draft(model="kling-3.0",resolution="720p")]
        batch=self.proposal(*calls)
        with self.assertRaises(inputs.ReviewNeeded):
            video_agent.review_proposal(self.root,self.s,calls,batch)
        updated,notice=video_agent.review_proposal(self.root,self.s,calls,batch)
        self.assertEqual(batch,updated)
        self.assertIn("不满足补图要求",notice)

    def test_restricting_one_source_does_not_drop_independent_product_or_scene(self):
        self.assertEqual(inputs.excluded_roles("不用小李照片、肖像或既有试帧"),{"人物"})
        self.assertEqual(inputs.excluded_roles("不使用商品和场景参考图"),{"产品","场景"})
        calls=[self.draft([3],reason="不使用任何人物参考图或既有试帧")]
        result=inputs.complete_inputs(self.s,calls,self.proposal(*calls))
        self.assertEqual(json.loads(result[0]["arguments"])["images"],[self.shoe,self.shop])
        self.s["items"].append(dict(role="user",content="不要使用商品图"))
        result=inputs.complete_inputs(self.s,calls,self.proposal(*calls))
        self.assertEqual(json.loads(result[0]["arguments"])["images"],[self.shop])

    def test_legacy_advice_and_edits_require_new_approval(self):
        for b in self.book["film_beats"]:
            b.pop("product_visible")
            b.pop("asset_cards")
        rows=[action(mode="text",images=[],beats=beats,reason="技术预演",prompt="全程不露脸")
              for beats in [[2],[1],[3]]]
        self.s["pending_video"]=video_agent.approval(self.root,self.s,rows,edited=True)
        before=copy.deepcopy(self.s)
        advice=video_draft.catalog(self.root,self.s)["advice"]
        self.assertEqual(self.s,before)
        self.assertEqual([x["suggested"] for x in advice],
                         [[self.shoe,self.shop],[self.shop],[self.shoe,self.shop]])
        self.assertTrue(all(x["trial"] for x in advice))
        self.assertIn("表情","".join(advice[2]["warnings"]))
        old=before["pending_video"]["token"]
        edit=json.loads(rows[0]["arguments"])
        edit.update(mode="reference",images=advice[0]["suggested"])
        video_draft.apply(self.root,self.s,dict(action="edit_video",clip=0,edit=edit,videoToken=old))
        new=self.s["pending_video"]
        self.assertNotEqual(new["token"],old)
        self.assertEqual(new["plans"][1:],before["pending_video"]["plans"][1:])
        self.assertEqual(video_draft.catalog(self.root,self.s)["advice"][0]["suggested"],[])
        self.assertFalse(list(self.root.glob("v*.json")))

    def test_keyframe_can_carry_reviewed_sources_only(self):
        f="image-01.png"
        self.s.update(renders=[dict(file=f,turn=10,board_turn=7,references=[self.shoe,self.shop])],
                      reviews=[dict(comparison="C10",verdict="limited")],comparisons={"C10":{"file":f}})
        batch=self.proposal(self.draft(files=[f],mode="first"))
        self.assertTrue(inputs.feedback(self.s,batch))
        self.s["reviews"][0]["verdict"]="keep"
        self.assertFalse(inputs.feedback(self.s,batch))
        self.s["renders"][0]["board_turn"]=3
        self.assertTrue(inputs.feedback(self.s,batch))

    def test_per_card_exceptions_never_drop_other_elements(self):
        reason=[dict(card=4,reason="暂缓人物，只试场景灯光")]
        batch=self.proposal(self.draft([3],[self.shop],omissions=reason))
        note="".join(inputs.feedback(self.s,batch))
        self.assertNotIn(self.person,note)
        self.assertIn(self.shoe,note)
        with self.assertRaises(ValueError):
            self.proposal(self.draft(omissions=[dict(card=1,reason="跳过")]))
        self.s["items"].append(dict(role="user",content="这次只用文字"))
        self.assertFalse(inputs.feedback(self.s,self.proposal(self.draft())))

    def test_omitted_cards_are_explanations_not_four_additional_alerts(self):
        # A real draft shape: two product views, a cast photo and a different set crop.
        side,look,crop="assets/side.png","assets/coat.png","output/set.png"
        (self.root/"output").mkdir()
        for file in (side,look,crop):
            Image.new("RGB",(128,72),"green").save(self.root/file)
        self.book["cards"].extend([dict(role="产品",file=side),dict(role="美术",file=look)])
        self.book["film_beats"][2]["asset_cards"]=[2,3,4,5,6]
        omitted=[dict(card=n,reason=why) for n,why in
                 [(2,"型录图未用"),(3,"改用项目裁图"),(5,"零售图未用"),(6,"另做造型")]]
        initial=self.draft([3],[self.person,crop],omissions=omitted)
        self.s["pending_video"]=video_agent.approval(self.root,self.s,[initial],edited=True)
        original=copy.deepcopy(self.s)
        def advice():
            return video_draft.catalog(self.root,self.s)["advice"][0]
        row=advice()
        self.assertEqual(len(row["warnings"]),1)
        self.assertIn("产品图",row["warnings"][0])
        self.assertEqual([v["card"] for v in row["omitted"]],[2,3,5,6])
        self.assertEqual(row["suggested"],[])
        self.assertEqual(row["optionalProducts"],[self.shoe,side])
        self.assertEqual(self.s,original)
        def edit(**kwargs):
            batch=self.s["pending_video"]
            values=json.loads(batch["calls"][0]["arguments"])
            video_draft.apply(self.root,self.s,dict(action="edit_video",clip=0,
                videoToken=batch["token"],edit={**values,**kwargs}))
            self.assertNotEqual(self.s["pending_video"]["token"],batch["token"])
        edit(images=[self.person,crop,self.shoe,side])
        self.assertEqual(advice()["warnings"],[])
        self.assertEqual([v["card"] for v in advice()["omitted"]],[3,6])
        edit(images=[self.person,self.shoe,side])
        self.assertEqual(advice()["omitted"],[])
        self.assertIn("场景",advice()["warnings"][0])
        self.s=copy.deepcopy(original)
        edit(prompt="另一个布景")
        self.assertEqual(advice()["omitted"],[])
        self.s=original
        self.s["items"].append(dict(role="user",content="不要使用商品图"))
        self.assertEqual(advice()["optionalProducts"],[])
        self.assertFalse(advice()["warnings"])
        self.assertFalse(list(self.root.glob("v*.json")))

    def test_technical_preview_is_not_a_delivery(self):
        call=self.draft([2],[self.shoe,self.shop],purpose="技术预演")
        batch=self.proposal(call)
        res=dict(file="output/check.mp4",model=MINI,seconds=4,different_samples=4,receipt="id",audio=True)
        video_agent.record(self.s,[call],[(res,[])],13,batch["plans"])
        self.s["edits"]=[dict(turn=14,clips=[dict(file=res["file"])],verified=dict(seconds=15,different_samples=4))]
        self.assertIn("技术预演",video_agent.gap(self.s))

    def test_no_visual_dependency_no_forced_image(self):
        self.book["cards"][2]["shot"]="只有第二段"
        self.book["film_beats"][0].update(asset_cards=[],adapt="纯图形片头")
        self.assertFalse(inputs.feedback(self.s,self.proposal(self.draft([1]))))
