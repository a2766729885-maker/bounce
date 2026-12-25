"""No network: exercise the complete prompt/receipt path for a newly created TVC."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import actions
import board
import development
import director_study as study
import reference
import works
from api import read
from react_agent import skills, vision
from test_board import invoke
from test_director_study import observation, direct, layout
import test_guided
from test_guided import CLIP, URL
from test_loop import answer
from test_reference import query
from test_scout import project


BRIEF = "能不能给adidas original最近的新品做一个15s的tvc 代言人可以选宋雨琦"


def film(name, url, duration):
    pics = [dict(time=i+.25, **test_guided.Guided.static((30, i, duration))) for i in range(duration)]
    return works.assemble([(dict(title=name, url=url, seconds=duration, level="视频抽帧"), pics)], "怎么拍")


def read_film(source="E01-01", people=(), **extra):
    args = dict(source=source, frames=[1, 7, 15], use="广告整体", fit="主体",
                performance_frames=list(people), camera="机位不确定", edit="全景切到单品再回到全景")
    return invoke(study.NAME, findings=[observation(**{**args, **extra})], rejected="")


def planned():
    return [dict(finding=2, until_s=5, adapt="人从暗处走入光区，露出夹克",
                 camera="固定全景，保留暗处", edit="脚步停下时切近", transfer="用暗处代替群像"),
            dict(finding=0, until_s=15, adapt="袖口占前景，人物走过留下镜中倒影",
                 camera="从袖口横移至镜面读出轮廓", edit="倒影离开就结束", transfer="由镜面完成揭示")]


def plan(beats=None, source="E03-01", product="E05-01"):
    body=json.loads(layout()["arguments"])
    body["cards"][0].update(source=source, number=7)
    body["cards"][1].update(source=product, number=1)
    return invoke(board.SET, **{**body, "film_beats":planned() if beats is None else beats})


def still():
    return invoke("render_image", reason="第一镜起幅，首帧", cards=[1,2], product_visible=True,
                  reference="", prompt="全景。人物刚到光区边缘，附件1仅参考夹克。", beats=[1], ratio="16:9")


def proposal(**fields):
    args=json.loads(direct()["arguments"])
    args.update(space="新置景", treatment="切镜衔接", visual_query="", photo_query="",
                work_query="", motion_question="", product_query="checked jacket")
    args.update(fields)
    return invoke(development.NAME, **args)


class ShotDesign(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision, "CACHE", self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.s=project(BRIEF)
        self.first=film("15s 无人产品陈列", CLIP, 15)
        self.second=film("人物穿着", CLIP+"b", 45)
        self.product=works.assemble([(dict(title="产品",url=URL,level="产品候选"),
                                      [test_guided.Guided.static("red")])], "实物")

    async def simulate(self, script, groups, limit=0):
        model=AsyncMock(side_effect=script)
        search=AsyncMock(side_effect=groups)
        with patch.object(loop,"request",model), patch.object(works,"find",search):
            await loop.loop(self.root,self.s,limit)
        return [c.args[2] for c in model.await_args_list], search.await_args_list

    def test_casting_is_a_search_preference_only(self):
        self.assertTrue(study.cast_focus(self.s))
        for text in ("不需要代言人", "代言人只配音", "纯产品，无人出镜", "只拍鞋", "走极简风","让产品当主角"):
            self.assertFalse(study.cast_focus(project("15s TVC "+text)), text)
        q=dict(work_query="athlete wearing sportswear commercial", motion_question="")
        self.assertEqual(reference.search_args(self.s,q)["work_query"],q["work_query"])
        restricted = dict(q,work_query="site:youtube.com jacket campaign")
        self.assertTrue(reference.search_args(self.s,restricted)["work_query"].startswith("site:youtube.com "))
        self.assertFalse(study.shots(project(BRIEF+" 不要联网")))
        self.assertNotIn("宋雨琦",reference.search_args(self.s,q)["work_query"])

    async def test_research_before_design_and_single_authored_still(self):
        look=read_film("E03-01",[1,7],frames=[1,7,15,37],camera="前景遮挡后人物入光")
        summary=dict(subject="格纹外套",cast="只拍肩膀以下",setting="从门洞跨进阳光",
                     lighting="冷灰配暖侧光",sound="拉链声",open="待核对款号")
        board_call = plan()
        board_call["arguments"]=json.dumps({**json.loads(board_call["arguments"]), "design":summary})
        script=[[query("sneaker footwork commercial")],[read_film()],[query("model wearing sportswear")],
                [look],[direct(2)],[board_call],[still()]]
        requests, searches=await self.simulate(script,[self.first,self.second,self.product])
        self.assertEqual(len(searches),3)
        self.assertIn("model",searches[0].kwargs["work_query"])
        self.assertEqual(searches[1].kwargs["target_seconds"],15)
        self.assertIn(CLIP,searches[1].kwargs["exclude"])
        self.assertFalse(searches[1].kwargs["expand"])
        self.assertIn("## 看片",requests[1]["instructions"])
        self.assertNotIn(skills.load_skill(loop.guidance.SCOUT)["instructions"],requests[1]["instructions"])
        self.assertEqual(requests[2]["tool_choice"],"required")
        self.assertEqual({t["name"] for t in requests[2]["tools"]},{works.FIND,"load_skill"})
        self.assertEqual(requests[3]["tool_choice"],"required")
        self.assertNotIn("render_image",{t["name"] for t in requests[5]["tools"]})
        self.assertIn("render_image",{t["name"] for t in requests[6]["tools"]})
        self.assertEqual(self.s["studies"][1]["findings"][0]["fit"],"辅助")
        self.assertEqual(self.s["studies"][3]["film_candidates"],[2])
        self.assertTrue(self.s["studies"][2]["fit_search"])
        self.assertFalse(study.retry_fit(self.s))
        with self.assertRaisesRegex(ValueError,"广告时序"):
            development.plan(self.s,json.loads(direct(1)["arguments"]))
        b=self.s["boards"][0]
        spec=next(t for t in requests[5]["tools"] if t["name"]==board.SET)["parameters"]
        self.assertEqual(set(spec["properties"]["design"]["required"]),set(summary))
        self.assertIn("design",spec["required"])
        self.assertEqual(read(self.root/"state.json")["boards"][0]["design"],summary)
        self.assertIn("从门洞跨进阳光",json.dumps(requests[6]["input"],ensure_ascii=False))
        self.assertEqual(b["development"]["work"],"人物穿着")
        self.assertIn("倒影离开就结束",b["timing"])
        self.assertEqual(b["film_beats"][0]["camera"],planned()[0]["camera"])
        pending=json.loads(read(self.root/"pending.json")[0]["arguments"])
        prompt=json.loads(still()["arguments"])["prompt"]
        self.assertEqual(pending["prompt"],prompt)
        self.assertEqual(pending["reference"],b["cards"][1]["file"])
        self.assertFalse(b["cards"][0]["file"])
        # Re-open the pending charge with the same raw call. The outgoing body is captured locally.
        (self.root/"image-01.png").write_bytes((self.root/pending["reference"]).read_bytes())
        with patch.object(actions,"request",AsyncMock(return_value=[
                dict(file="image-01.png",revised_prompt="不同的内容")])) as send:
            await self.simulate([[still()],answer()],[],limit=1)
        self.assertEqual(send.await_count,1)
        body=send.await_args.args[2]
        self.assertNotIn("Chinese",body["instructions"])
        blocks=body["input"][0]["content"]
        self.assertEqual([x["text"] for x in blocks if x["type"]=="input_text"],[prompt,"参考图 1"])
        self.assertEqual(len([x for x in blocks if x["type"]=="input_image"]),1)
        self.assertEqual(send.await_args.kwargs["image_settings"]["prompt"],prompt)
        self.assertIn("prompt_check",read(self.root/"tool-07-01.json")[0])
        self.assertEqual(self.s["renders"][0]["prompt"],prompt)
        self.assertEqual(self.s["used"],1)
        errors=loop.prepare(self.root,self.s,[plan(),still()])
        self.assertTrue(errors[2][0]["no_charge"])
        for changed in (dict(camera=""),dict(edit=""),dict(transfer=""),dict(until_s=12)):
            beats=planned()
            beats[-1].update(changed)
            self.assertIn("error",loop.prepare(self.root,self.s,[plan(beats)])[1][0])

    async def test_unmatched_second_film_is_never_promoted(self):
        script=[[query()],[read_film()],[query("other model")],[read_film("E03-01",[1])],
                [direct(1)],answer()]
        requests, searches=await self.simulate(script,[self.first,self.second,self.product])
        self.assertEqual(len(searches),3)
        self.assertFalse(study.retry_fit(self.s))
        self.assertNotIn("tool_choice",requests[4])
        self.assertEqual(study.candidates(self.s,study.prior(self.s).values()),[])
        self.assertEqual(development.active(self.s)["development"]["primary_use"],"局部借鉴")
        b=dict(development=development.active(self.s)["development"],timing="自主设计")
        study.map_beats(self.s,b,[dict(planned()[1],finding=0)])
        self.assertIn("自主设计",b["timing"])

    async def test_no_frames_on_retry_does_not_repeat_search(self):
        script=[[query()],[read_film()],[query("second")],[direct(1)],answer()]
        _, searches=await self.simulate(script,[self.first,works.assemble([], "无"),self.product])
        self.assertEqual(len(searches),3)
        self.assertEqual(development.active(self.s)["development"]["primary_use"],"局部借鉴")

    async def test_rejects_invented_or_incomplete_motion_evidence(self):
        await self.simulate([[query()],answer()],[self.first])
        for fields in (dict(performance_frames=[2,3]),dict(performance_frames=[1,1]),
                       dict(performance_frames=[1,True]),dict(camera=""),dict(edit="")):
            call=read_film(**fields)
            self.assertIn("error",loop.prepare(self.root,self.s,[call])[1][0])
        # A product-only brief permits a film with no actor.
        self.s["ref"]["cast_focus"]=False
        self.assertEqual(loop.prepare(self.root,self.s,[read_film()])[1][0]["film_candidates"],[1])

    async def test_action_reference_does_not_settle_cuts_or_location(self):
        # The first film shows blocking. The requested cut and the set are still missing.
        first=read_film(people=[1,7],methods=["表演调度","镜内连续"],edit="同框走位")
        follow=proposal(work_query="sportswear match cut commercial",visual_query="bowling hall interiors",
                        product_query="")
        second=read_film("E04-01",people=[],methods=["切镜衔接","摄影"],fit="辅助")
        beats=planned()
        beats[0].update(finding=1,camera_from=2,edit_from=2,join="切镜衔接")
        beats[1].update(camera_from=0,edit_from=0,join="结尾")
        layout_call=plan(beats,"E01-01","E03-01")
        script=[[query()],[first],[proposal()],[follow],[second],[layout_call],answer()]
        req,searches=await self.simulate(script,[self.first,self.product,film("剪辑示例",CLIP+"b",15)])
        self.assertEqual(len(searches),3)
        self.assertIn("切镜衔接、场景与走位",req[3]["instructions"])
        self.assertNotIn(board.SET,{t["name"] for t in req[3]["tools"]})
        self.assertEqual(searches[-1].kwargs["target_seconds"],15)
        self.assertIn("切镜衔接",searches[-1].kwargs["motion_question"])
        self.assertEqual(searches[-1].args[3],"bowling hall interiors")
        self.assertIn("study_reference",{t["name"] for t in req[4]["tools"]})
        self.assertNotIn(board.SET,{t["name"] for t in req[4]["tools"]})
        self.assertIn(board.SET,{t["name"] for t in req[5]["tools"]})
        b=self.s["boards"][-1]
        self.assertEqual(b["film_beats"][0]["edit_from"],2)
        self.assertEqual(b["film_beats"][0]["camera_from"],2)
        self.assertEqual(b["film_beats"][0]["finding"],1)
        self.assertEqual(b["production"],[2])
        self.assertTrue(set(study.finding(self.s,2)["keys"]).issubset(b["film_keys"]))

    async def test_no_extra_round_for_continuous_action_or_partial_search_failure(self):
        first=read_film(people=[1,7],methods=["镜内连续","表演调度"])
        beats=planned()
        beats[0].update(finding=1,join="镜内连续",camera_from=0,edit_from=1)
        beats[1].update(join="结尾",camera_from=0,edit_from=0)
        q=proposal(treatment="镜内连续",visual_query="train interior window seat")
        req,searches=await self.simulate([[query()],[first],[q],[plan(beats,"E01-01","E03-01")],answer()],
                                        [self.first,self.product])
        self.assertEqual(len(searches),2)
        self.assertIn(board.SET,{t["name"] for t in req[3]["tools"]})
        self.assertFalse(searches[-1].kwargs["motion_question"])
        self.assertEqual(self.s["boards"][0]["film_beats"][0]["edit_from"],1)

    async def test_partial_clip_cannot_attest_to_whole_film_or_unobserved_cut(self):
        self.first[0]["works"][0]["coverage"]={"missing":[7,8,9]}
        first=read_film(people=[1,7],frames=[1,7,12],methods=["表演调度","整片节奏","结尾"])
        q=proposal(work_query="action match cut",visual_query="train station platform")
        beats=planned()
        beats[0].update(finding=1,join="切镜衔接",camera_from=1,edit_from=1)
        beats[1].update(join="结尾",camera_from=0,edit_from=0)
        saved=plan(beats,"E01-01","E03-01")
        saved["arguments"]=json.dumps({**json.loads(saved["arguments"]),"timing_from":1})
        req,searches=await self.simulate([[query()],[first],[q],[saved],answer()],[self.first,self.product])
        self.assertEqual(len(searches),2)
        self.assertIn(board.SET,{t["name"] for t in req[3]["tools"]})
        self.assertEqual(study.finding(self.s,1)["methods"],["表演调度"])
        b=self.s["boards"][0]
        self.assertTrue(b["timing_unverified"])
        self.assertEqual(b["timing_from"],0)
        self.assertEqual(b["film_beats"][0]["unsupported"],["摄影","切镜衔接"])
        self.assertEqual(b["film_beats"][0]["edit_from"],0)

    async def test_rejected_extra_clip_does_not_discard_main_or_force_another_lookup(self):
        first=read_film(people=[1,7],methods=["表演调度"])
        reject=invoke(study.NAME,findings=[],rejected="拍法不合适")
        q=proposal(space="自主构成",work_query="dance match cut")
        more=film("补充片段",CLIP+"b",15)
        self.s["ref"]["concept_only"]=True
        req,searches=await self.simulate([[query()],[first],[q],[reject],answer()],[self.first,more])
        self.assertEqual(len(searches),2)
        self.assertFalse(study.declined(self.s))
        self.assertEqual(list(study.prior(self.s)),[1])
        self.assertIn(board.SET,{t["name"] for t in req[-1]["tools"]})

    async def test_ready_receipts_need_no_search_and_no_recovery_turn(self):
        self.s["ref"]["concept_only"]=True
        first=read_film(people=[1,7],methods=["镜内连续","整片节奏"])
        q=proposal(space="自主构成",treatment="镜内连续",product_query="")
        req,searches=await self.simulate([[query()],[first],[q],answer()],[self.first])
        self.assertEqual(len(searches),1)
        self.assertEqual(study.finding(self.s,1)["methods"],["镜内连续","整片节奏"])
        self.assertIn(board.SET,{t["name"] for t in req[-1]["tools"]})
        self.assertFalse(development.pending_research(self.s))
        mixed=loop.prepare(self.root,self.s,[query(),plan()])
        self.assertNotIn(1,mixed)
        self.assertTrue(mixed[2][0]["not_sent"])

    async def test_close_view_can_resolve_a_cut_without_a_new_film(self):
        from test_rewatch import revisit
        first=read_film(people=[1,7],methods=["表演调度"])
        close=revisit(source="E01-01",start_s=3,end_s=4,fps=4)
        images=[dict(time=t,**test_guided.Guided.static((100,15,i))) for i,t in enumerate((3,3.25,3.5,3.75))]
        meta=dict(title="原片复看",url=CLIP,level="视频抽帧",seconds=15)
        detail=read_film("E04-01",frames=[1,2,4],use="广告片段",methods=["切镜衔接"])
        with patch("rewatch.read_window",AsyncMock(return_value=(meta,images))) as watch:
            req,searches=await self.simulate([[query()],[first],[proposal(space="自主构成")],[close],
                                              [detail],answer()],[self.first,self.product])
        watch.assert_awaited_once()
        self.assertEqual(len(searches),2)
        self.assertIn("rewatch_film",{t["name"] for t in req[3]["tools"]})
        self.assertNotIn(board.SET,{t["name"] for t in req[4]["tools"]})
        self.assertIn(board.SET,{t["name"] for t in req[5]["tools"]})
        self.assertFalse(development.pending_research(self.s))
        self.assertEqual(study.finding(self.s,2)["times"],[3,3.25,3.75])
