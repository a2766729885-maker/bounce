"""Offline regression coverage. No user run or network required."""
import json
import unittest
from unittest.mock import patch

import loop
import direction
import reference
import guidance
import board
from test_board import invoke
from test_scout import project


def candidate():
    return dict(direction="换我来", turn=4, film_beats=[
        dict(camera_from=0,edit_from=0,adapt="她停了一下"),
        dict(adapt="背向镜头靠右，左侧留白",edit="品牌叠字")],
        cards=[dict(role="产品",file="assets/shoe.jpg")],
        design=dict(cast="只见背影，匿名舞者"),
        creative=dict(ending="定格或留白",signature="她转身，别人都停下",styling="红色连身裤和白手套",payoff="她侧目回望"))


class Creative(unittest.TestCase):
    def setUp(self):
        self.s=project("15s TVC 有代言人出镜")
        self.s['turn']=3
        self.s['studies']=[dict(findings=[dict(methods=["摄影"])])]

    def test_preflight_risks_are_specific_bounded_and_before_production(self):
        s=self.s
        draft=candidate()
        chosen=invoke(board.SET,creative=draft["creative"])
        with patch("board.stage",side_effect=lambda *args:{1:({"board":draft},[])}):
            first=reference.prepare(None,s,[chosen])
            feedback=first[1][0]
            self.assertTrue(feedback["not_sent"])
            self.assertEqual(len(feedback["direction_note"]["risks"]),4)
            self.assertNotIn("board",feedback)
            board.observe(None,s,[chosen],[first[1]],4)
            reference.record(s,[chosen],[first[1]],4)
            self.assertFalse(board.active_boards(s))
            self.assertIn("board",reference.prepare(None,s,[chosen])[1][0])
            self.assertEqual(s.get("used",0),0)

    def test_requested_packshot_and_product_only(self):
        s=project("只拍鞋，15s TVC 需要最后3秒独立尾板")
        self.assertIsNone(direction.challenge(s,candidate()))
        self.assertNotIn('cast_query',direction.prepare_search(s,dict(product_query='shoes',treatment='切镜衔接')))

    def test_active_last_moment_does_not_need_a_text_card(self):
        b=candidate()
        b["film_beats"][0]["camera_from"]=1
        b["film_beats"][-1].update(adapt="倒影里最后一个人也转了过来",edit="不切独立尾板，踏步声截断")
        b["creative"]["ending"]="随动作结束"
        b["design"]["cast"]="全身，戴宽檐帽，朝镜头抬眼"
        b["cards"].append(dict(role="美术",file="assets/style.jpg"))
        self.assertIsNone(direction.challenge(self.s,b))

    def test_type_hold_without_explicit_tail_label(self):
        b=candidate()
        b["creative"]["ending"]="随动作结束"
        b["film_beats"][-1].update(adapt="右侧人物只剩呼吸，左侧固定排两行文案",edit="持至结束")
        self.s["items"]=[dict(role="user",content="不想再做独立尾板")]
        self.assertTrue(any("收尾" in x for x in direction.risks(self.s,b)))

    def test_parallel_search_has_distinct_style_reference_and_preserves_explicit_choice(self):
        s=project("给某个品牌做 15s TVC 代言人是小紫")
        req=dict(space="新置景",treatment="切镜衔接",photo_query="theatre",visual_retry="stage lighting",intent=dict(photo="核对空间"))
        extra=direction.prepare_search(s,req)
        self.assertNotIn("小紫",extra["cast_query"])
        self.assertTrue(extra["intent"]["cast"])
        self.assertEqual(extra["intent"]["visual"],"核对空间")
        self.assertNotIn("cast_query",req)
        self.assertEqual(direction.prepare_search(s,dict(req,cast_query="vintage suit"))["cast_query"],"vintage suit")
        self.assertNotIn("cast_query",direction.prepare_search(s,{"treatment":"镜内连续"}))
        s["studies"]=[{"queries":{"cast":"earlier"}}]
        self.assertNotIn("cast_query",direction.prepare_search(s,req))

    def test_portrait_does_not_close_wardrobe_search(self):
        s=project("给小紫做一支15秒圣诞TVC，演员见图")
        s["ref"]["assets"]=["assets/private-cast.jpg"]
        req=dict(treatment="镜内连续",visual_query="winter arcade",intent=dict(visual="场景",cast=""))
        extra=direction.prepare_search(s,req)
        self.assertIn("full look",extra["cast_query"])
        self.assertNotIn("小紫",extra["cast_query"])
        self.assertNotIn("private-cast",str(extra))
        self.assertNotIn("cast_query",req)
        themed=dict(req,cast_query="holiday sportswear editorial full looks",product_query="brand shoe")
        self.assertEqual(direction.prepare_search(s,themed),themed)
        existing=dict(req,intent=dict(cast="用图三已定的整套搭配"))
        self.assertNotIn("cast_query",direction.prepare_search(s,existing))
        for note in ("保留图里的整套穿搭","衣服不要换","不用找造型","照图穿"):
            with self.subTest(note=note):
                s["items"]=[dict(role="user",content=note)]
                self.assertNotIn("cast_query",direction.prepare_search(s,req))
        s["items"]=[]
        for option in ("offline","draft_only"):
            state=dict(s,ref={**s["ref"],option:True})
            self.assertNotIn("cast_query",direction.prepare_search(state,req))

    def test_production_and_review_keep_the_board_wardrobe_after_portrait_upload(self):
        b=candidate()
        b["design"]["cast"]="短款灯芯绒夹克配高腰长裤"
        s=self.s
        s.update(boards=[b],turn=5,studies=[],person_material=dict(files=["assets/portrait.jpg"]))
        for phase in ("在线制作","核对画面"):
            if phase=="核对画面":
                s["renders"]=[dict(turn=5)]
            text,trace=guidance.build(s)
            self.assertEqual(trace["phase"],phase)
            self.assertIn(b["design"]["cast"],text)

    def test_failed_tool_argument_does_not_erase_later_search_gaps(self):
        s=self.s
        call={"name":"develop_reference"}
        reference.collect(s,4,call,{"error":"bad arguments"})
        self.assertEqual(s["ref"]["bad_development"],1)
        reference.collect(s,5,call,{"development":{"scene":"room"}})
        self.assertNotIn("bad_development",s["ref"])

    def test_review_changes_next_action(self):
        s=self.s
        s.update(boards=[candidate()],turn=5,comparisons={"C":{"turn":4}})
        s["studies"]=[]
        c=invoke(board.REVIEW,comparison="C",difference="失去眼神",action="调整人物关系",
                 person_check="仅表演",verdict="keep",impact="方向失效")
        result=reference.prepare(None,s,[c])[1]
        self.assertEqual(result[0]["review"]["verdict"],"revise")
        board.observe(None,s,[c],[result],6)
        s["items"].append(c)
        s["turn"]=6
        policy,trace=guidance.build(s)
        self.assertEqual(trace['phase'],"重审创作选择")
        self.assertIn("红色连身裤",policy)
        self.assertIn("侧目回望",policy)

    def test_new_contracts_and_legacy_tools(self):
        definitions=reference.tools(loop.TOOLS,film=True,develop=True,guided=True,study_first=True,shot_design=True)
        def fields(name):
            spec=next(t["parameters"] for t in definitions if t["name"]==name)
            self.assertEqual(set(spec["properties"]), set(spec["required"]))
            return spec["properties"]
        self.assertIn("payoff", fields(board.SET)["creative"]["properties"])
        self.assertIn("alternative", fields("develop_reference"))
        self.assertIn("impact", fields(board.REVIEW))
        self.assertNotIn("creative", next(t["parameters"] for t in loop.TOOLS if t["name"]==board.SET)["properties"])
