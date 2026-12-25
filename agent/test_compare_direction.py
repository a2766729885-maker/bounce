"""Offline regression: the closing shot needs the reaction frame, not a product close-up."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_board import invoke
import board
from project import Image
from react_agent import vision


class DirectionReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(vision, "CACHE", self.root / "cache"))
        keys = []
        for i in range(7):
            path = self.root / f"image-{i:02}.png"
            Image.new("RGB", (40, 40), (i * 30, 45, 60)).save(path)
            keys.append(vision.cache_preview(path.read_bytes()))
        self.detail, self.reaction, product, self.final, self.wide = keys[:5]
        self.layout = dict(
            turn=11,
            development=dict(key=self.detail, test="让人看懂她在故意改变节拍", drop="原作的地点"),
            creative=dict(signature="队伍的节拍", styling="袖口颜色呼应鞋边", payoff="她笑着看向同伴"),
            cards=[dict(key=k, role=role, shot="造型", adapt="保持神态", check="视线")
                   for k, role in [(self.detail, "原理"), (product, "产品"), (self.reaction, "原理")]],
            film_beats=[dict(finding=3, adapt="切近产品"),
                        dict(finding=0, adapt="抬头", camera_from=5),
                        dict(finding=0, adapt="她向同伴微笑", transfer="视线完成回应", edit_from=4)],
        )
        self.s = dict(turn=12, ref=dict(study_first=True), boards=[self.layout], studies=[
            dict(turn=4, findings=[
                dict(id=3, source="E03-01", frames=[14], keys=[self.detail], effect="产品进入注意中心"),
                dict(id=4, source="E03-01", frames=[29, 30], keys=[self.reaction, self.final],
                     effect="人物表情让动作有了结果"),
                dict(id=5, source="E03-01", frames=[9], keys=[self.wide], effect="保留旁人反应"),
            ])])

    def render(self, file, beats):
        call = invoke("render_image", cards=[2], beats=beats, reference="product.png")
        original = call.copy()
        results = [({"file": file}, [["原图", file]])]
        result, pics = board.observe(self.root, self.s, [call], results, self.s["turn"] + 1)[0]
        self.assertEqual(call, original)  # Only review inputs can gain extra frames.
        self.s["turn"] += 1
        return result, [key for label, key in pics]

    def test_auto_comparison_tracks_new_beats_even_with_same_product(self):
        first, keys = self.render("image-05.png", [1])
        self.assertIn(self.detail, keys)
        self.assertNotIn("payoff", first["comparison"]["direction_check"]["creative"])
        last, keys = self.render("image-06.png", [2, 3])
        check = last["comparison"]["direction_check"]
        self.assertEqual(check["creative"]["payoff"], "她笑着看向同伴")
        self.assertEqual(check["goals"][-1]["target"], "她向同伴微笑")
        self.assertEqual(check["references"][0]["effect"], "人物表情让动作有了结果")
        self.assertEqual(keys[1:-1], [self.reaction, self.wide])
        self.assertNotIn(self.detail, keys)
        repeated, _ = self.render("image-06.png", [2, 3])
        self.assertNotIn("comparison", repeated)

    def test_manual_compare_uses_current_board_and_deduplicates(self):
        self.s["renders"] = [dict(board_turn=11, file="image-06.png", beats=[1, 2, 3])]
        call = invoke(board.COMPARE, file="image-06.png", numbers=[2, 3], before="")
        result, pics = board.stage(self.root, self.s, [call])[1]
        self.assertEqual(len(result["direction_check"]["references"]), 2)
        self.assertEqual([key for _, key in pics].count(self.reaction), 1)
        self.s["renders"][0]["board_turn"] = 8
        result, _ = board.stage(self.root, self.s, [call])[1]
        self.assertNotIn("direction_check", result)
        self.assertIn("transfer_check", result)

    def test_vetoed_or_missing_frames_do_not_invalidate_render(self):
        self.s["ref"]["skip"] = [self.wide]
        (vision.CACHE / self.reaction).unlink()
        last, keys = self.render("image-06.png", [2, 3])
        self.assertEqual(keys[1:-1], [self.final])
        self.assertEqual(last["comparison"]["direction_check"]["references"][0]["number"], 30)

    def test_failed_correction_must_not_pass_as_keep(self):
        import direction
        self.s["renders"]=[dict(board_turn=11, file="image-05.png")]
        call=invoke("render_image", cards=[2], beats=[3], reference="image-05.png", repair="六位伴舞分两排")
        result=board.observe(self.root,self.s,[call],[({"file":"image-06.png"},[["新图","image-06.png"]])],13)[0]
        comp=result[0]["comparison"]
        self.assertEqual(comp["repair"]["before"],"image-05.png")
        self.assertIn("修改前",result[1][-2][0])
        data=dict(review=dict(comparison=comp["comparison_id"],verdict="keep",impact="成立",repair_result="仍有偏差"))
        direction.review(data,self.s)
        self.assertEqual(data["review"]["verdict"],"limited")
        self.assertIn("六位伴舞",data["review"]["limit"])
        data=dict(review=dict(comparison=comp["comparison_id"],verdict="keep",impact="成立",repair_result="已解决"))
        direction.review(data,self.s)
        self.assertEqual(data["review"]["verdict"],"keep")
