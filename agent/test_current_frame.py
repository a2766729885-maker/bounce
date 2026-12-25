"""Offline checks for the production brief after a new board or cast photo."""
import unittest
from copy import deepcopy

from test_scout import project
import guidance


class CurrentFrame(unittest.TestCase):
    def setUp(self):
        self.s=project("做一支 15 秒 TVC，指定一位主演")
        self.book=dict(turn=27, cards=[], design=dict(cast="单人",setting="新场景"),
                       creative=dict(signature="主角与道具",styling="夹克",payoff="对视"))
        self.s.update(turn=30, boards=[self.book], video=dict(required=True),
                      renders=[], comparisons={}, reviews=[])

    def frame(self, name, turn, board_turn=27, mode="对照外观", refs=(), layer="镜头画面",
              verdict="keep", person_check="外观符合"):
        self.s["renders"].append(dict(file=name, board_turn=board_turn, turn=turn,
                                      layer=layer, person_use=mode, references=list(refs)))
        self.s["comparisons"][name]=dict(file=name, board_turn=board_turn, turn=turn)
        if verdict:
            self.s["reviews"].append(dict(comparison=name, turn=turn+1, verdict=verdict,
                                          person_check=person_check, impact="成立"))

    def test_new_board_after_four_old_frames_and_portrait_upload(self):
        for n,turn in enumerate((8,10,22,24)):
            self.frame(f"old-{n}",turn,7 if turn<20 else 21,
                       mode="原创人物" if n%2 else "替身试位")
        self.s["person_material"]=dict(board_turn=27,turn=30,files=["portrait.jpg"])
        before=deepcopy(self.s)
        text,trace=guidance.build(self.s)
        self.assertEqual(before,self.s)
        self.assertEqual(trace["phase"],"在线制作")
        self.assertIn("第27轮方案、第30轮后补充的人物照",text)
        self.assertIn("优先试一张关键画面",text)
        self.assertIn("若直接准备视频草稿",text)
        self.assertIsNone(guidance.current_frame(self.s,self.book))

    def test_only_reviewed_current_portrait_counts_after_upload(self):
        self.book["cards"]=[dict(role="人物",file="prior.jpg")]
        self.frame("pre-upload",28,refs=["prior.jpg"])
        self.assertEqual(guidance.current_frame(self.s,self.book),"pre-upload")
        self.s["person_material"]=dict(board_turn=27,turn=30,files=["portrait.jpg"])
        self.frame("same-turn",30,refs=["portrait.jpg"])
        self.frame("wrong-reference",31,refs=["prior.jpg"])
        self.frame("supporting-cast",32,mode="原创人物")
        self.frame("stand-in",33,mode="替身试位",refs=["portrait.jpg"])
        self.frame("unconfirmed",34,refs=["portrait.jpg"],person_check="无法核对")
        self.frame("unseen",35,refs=["portrait.jpg"],verdict=None)
        self.frame("limited",36,refs=["portrait.jpg"],verdict="limited")
        self.assertIsNone(guidance.current_frame(self.s,self.book))
        self.frame("current",37,refs=["portrait.jpg"])
        self.s["turn"]=38
        self.assertIn("本版已复核可用画面 current",guidance.build(self.s)[0])
        self.s["reviews"].append(dict(turn=39,comparison="current",verdict="revise"))
        self.assertIsNone(guidance.current_frame(self.s,self.book))

    def test_scene_change_and_product_only_projects(self):
        self.s["ref"]["cast_focus"]=False
        self.frame("old",26,board_turn=25,mode="不出镜")
        self.frame("background",28,mode="不出镜",layer="场景底板")
        self.assertIsNone(guidance.current_frame(self.s,self.book))
        self.frame("product",29,mode="不出镜",person_check="不涉及")
        self.assertEqual(guidance.current_frame(self.s,self.book),"product")
        self.s["ref"]["cast_focus"]=True
        self.assertIsNone(guidance.current_frame(self.s,self.book))

    def test_do_not_override_user_scope_or_missing_photo(self):
        for patch in [dict(video=dict(required=True,preview=True)),
                      dict(person_notice=dict(reason="缺主角本人照片")),
                      dict(material_gap=dict(kind="person"))]:
            self.assertNotIn("本版尚无可确认核心设计的试帧",guidance.build({**self.s,**patch})[0])
        self.assertNotIn("若直接准备视频草稿",
                         guidance.build(dict(self.s,video=dict(required=False)))[0])
        self.book["production_route"]=dict(mode="本地制作")
        self.assertNotIn("本版尚无可确认核心设计的试帧",guidance.build(self.s)[0])
