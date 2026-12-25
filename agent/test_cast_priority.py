"""Actor material and the first production decision. No API or project writes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop
from loop import person_material, video_agent


def media(name="render_image", **args):
    return dict(name=name, arguments=json.dumps(args))


class CastPriority(unittest.TestCase):
    def setUp(self):
        self.state = dict(video=dict(required=True), items=[dict(role="user", content="指定女主出演")],
                          person_notice=person_material.request("待补人物素材", 3))
        self.standin = media(person_use="替身试位", reason="检查双人站位")
        self.support = media(person_use="原创人物", reason="配角单人镜头")

    def test_missing_portrait_is_not_permission_to_change_people(self):
        for call in (self.standin, self.support):
            self.assertIn("待补人物素材", person_material.blocked_trial(self.state, [call]))
        self.state["items"].append(dict(role="user", content="喜欢第1张 老狮馆，照这个方向做。"))
        self.assertTrue(person_material.blocked_trial(self.state, [self.support]))
        self.state.pop("person_notice")
        self.assertFalse(person_material.blocked_trial(self.state, [self.support]))

    def test_independent_research_products_and_scenes_still_allowed(self):
        calls = [media("develop_reference"), media("set_reference_board"),
                 media(person_use="不出镜", reason="产品图，不用替身试位"),
                 media("render_video", reason="只拍外套，不需要女主素材，不做配角单人镜头")]
        self.assertFalse(person_material.blocked_trial(self.state, calls))
        self.assertTrue(person_material.blocked_trial(self.state, calls+[self.standin]))

    def test_video_uses_the_actual_stills_and_declared_purpose(self):
        self.state["renders"] = [dict(person_use="原创人物", file="image-02.png")]
        calls = [media("render_video", images=["image-02.png"], reason="第三镜的回答")]
        self.assertIn("配角", person_material.blocked_trial(self.state, calls))
        self.assertIn("替身", person_material.blocked_trial(
            self.state, [media("render_video", images=[], reason="先用替身试位")]))
        self.assertIn("配角", person_material.blocked_trial(
            self.state, [media("render_video", images=[], reason="准备配角单人镜头")]))

    def test_explicit_preference_is_specific_and_beats_story_selection(self):
        for text in ("我选 A，女主教配角", "不要先拍配角", "为什么要先做配角？",
                     "喜欢第1张 先做配角，照这个方向做。"):
            self.state["items"].append(dict(role="user", content=text))
            self.assertTrue(person_material.blocked_trial(self.state, [self.support]))
        self.state["items"].append(dict(role="user", content="先试配角"))
        self.assertFalse(person_material.blocked_trial(self.state, [self.support]))
        self.assertTrue(person_material.blocked_trial(self.state, [self.standin]))
        self.state["items"].append(dict(role="user", content="我允许先用替身试位"))
        self.assertFalse(person_material.blocked_trial(self.state, [self.standin]))

    def test_upload_does_not_force_a_video_draft(self):
        self.state.pop("person_notice")
        self.state["person_material"] = dict(files=["assets/cast.jpg"])
        prompt = video_agent.status(self.state)
        self.assertIn("assets/cast.jpg", prompt)
        self.assertIn("先试关键画面", prompt)
        self.assertIn("直接用多参考", prompt)
        self.assertNotIn("优先通过 render_video", prompt)


class CastPause(unittest.IsolatedAsyncioTestCase):
    async def test_wait_before_any_auto_charge_or_video_approval(self):
        for call in (media(person_use="替身试位"), media("render_video", reason="配角单人试拍")):
            brief = "给品牌做 15 秒 TVC，指定女主演员"
            s = dict(status="active", turn=3, used=0, urls=[], items=[dict(role="user", content=brief)],
                     video=dict(required=True, models=["doubao-seedance-2.0-mini"]),
                     ref=dict(loop.reference.configure(brief, [], develop=True), draft_only=True))
            reply = [dict(type="message", content=[dict(type="output_text", text="待补人物素材")]),
                     dict(call, type="function_call", call_id="trial")]
            with (tempfile.TemporaryDirectory() as tmp,
                  patch("api.httpx.AsyncClient", side_effect=AssertionError("network")),
                  patch.object(loop, "request", AsyncMock(return_value=reply)) as request,
                  patch.object(loop, "tool", AsyncMock(side_effect=AssertionError("unexpected tool"))),
                  patch.object(video_agent, "approval", side_effect=AssertionError("unexpected draft"))):
                root = Path(tmp)
                await loop.loop(root, s, float("inf"))
                request.assert_awaited_once()
                self.assertEqual((s["status"], s["turn"], s["used"]), ("answered", 4, 0))
                self.assertEqual(s["material_gap"]["kind"], "person")
                self.assertFalse((root / "pending.json").exists())
                self.assertNotIn("pending_video", s)
