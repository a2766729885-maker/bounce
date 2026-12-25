"""End-to-end film receipt and director constraints without network or API calls."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop  # initialize local modules
import decisions
import director_study
import film_choice
import film_length
import reference
import rewatch
import works
from react_agent import vision
from test_director_study import observation
import test_guided
from test_scout import project


def group(url, color):
    return (dict(url=url, title="片名" + str(color), seconds=15, level="视频抽帧", mode="player"),
            [dict(time=t+.2, **test_guided.Guided.static((color, t*10, 100))) for t in range(15)])


def finding(source):
    return observation(source=source, frames=[1, 7, 15], use="广告整体", fit="主体",
                       camera="固定", edit="动作中切近", performance_frames=[], methods=["切镜衔接"])


class FilmChoice(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(vision, "CACHE", self.root/"cache"))
        self.enterContext(patch("fieldwork.public_session", side_effect=AssertionError("network")))
        self.s = project("做一支15秒 TVC")
        self.s["ref"]["interactive"] = True
        self.first = group(test_guided.CLIP, 25)
        self.alt = group("https://youtu.be/zbcdefghijk", 150)
        self.args = dict(source="E01-01", group=2, start_s=0, end_s=15, fps=1, before="留意人物出场",
                         question="观察动作和剪辑")
        self.save("find_references", works.assemble([self.first, film_length.preview(*self.alt),
                  group("https://youtu.be/abcdefghijk", 25),  # same film on another URL
                  (dict(title="封面", url="https://example.org", level="播放器页面配图"), self.alt[1][:3]),
                  (dict(title="单帧", url="https://example.org/2", level="视频抽帧"), self.alt[1][:1])], "看片"))

    def save(self, name, result):
        self.s["turn"] += 1
        call = dict(name=name, arguments="{}")
        data, _ = decisions.tag(self.s, self.s["turn"], 1, call, result)
        reference.collect(self.s, self.s["turn"], call, data)

    def test_display_and_decline(self):
        choices = film_choice.options(self.s)
        self.assertEqual([len(o["frames"]) for o in choices], [15, 4])
        self.assertEqual([o["group"] for o in choices], [1, 2])
        film_choice.decline(self.s, choices)
        self.assertEqual(film_choice.options(self.s), [])
        with self.assertRaisesRegex(ValueError, "换一组"):
            director_study.study(self.s, dict(findings=[finding("E01-01")]))
        self.save("find_references", works.assemble([self.first, group("https://youtu.be/qbcdefghijk", 80)], "补片"))
        self.assertEqual(len(film_choice.options(self.s)), 1)
        film_choice.delegate(self.s)
        self.assertEqual(film_choice.options(self.s), [])

    def test_stale_previews_not_offered(self):
        options = film_choice.options(self.s)
        invalid = set(options[1]["frames"])
        read = vision.preview_bytes
        def stale(key):
            if key in invalid:
                raise FileNotFoundError()
            return read(key)
        with patch.object(vision, "preview_bytes", stale):
            self.assertEqual(film_choice.options(self.s), options[:1])

    async def test_preferred_preview_rewatch_and_transfer(self):
        film_choice.choose(self.s, film_choice.options(self.s)[1])
        self.assertEqual(film_choice.options(self.s), [])
        tool = rewatch.tool()
        selected, options = film_choice.tools_for(self.s, [tool, {"name":"study_reference"}])
        self.assertEqual(options["tool_choice"], "required")
        self.assertNotIn("enum", tool["parameters"]["properties"]["group"])
        props = selected[0]["parameters"]["properties"]
        for field in ("source", "group", "start_s", "end_s", "fps"):
            self.assertEqual(props[field]["enum"], [self.args[field]])
        with self.assertRaisesRegex(ValueError, "先复看"):
            rewatch.resolve(self.s, dict(self.args, group=1))
        with patch.object(rewatch, "read_window", AsyncMock(return_value=self.alt)):
            self.save("rewatch_film", await rewatch.run(self.root, self.s, self.args))
        self.assertFalse(film_choice.issue(self.s))
        self.assertIn("E02-01", film_choice.guide(self.s))
        self.assertIsNone(film_choice.tools_for(self.s, [tool]))
        with self.assertRaisesRegex(ValueError, "用户选定"):
            director_study.study(self.s, dict(findings=[finding("E01-01")]))
        readings = director_study.study(self.s, dict(findings=[finding("E01-01"),finding("E02-01")]))
        self.assertEqual(readings["film_candidates"], [2])
        self.save("study_reference", (readings, []))
        with self.assertRaisesRegex(ValueError, "选择主参考"):
            director_study.transfer(self.s, dict(finding=1, choice="改用片一"))
        result = director_study.transfer(self.s, dict(finding=2, choice="主片动作承接"))
        self.assertEqual(result["source"], "E02-01")

    async def test_failed_rewatch_offers_retry_or_switch(self):
        film_choice.choose(self.s, film_choice.options(self.s)[1])
        with patch.object(rewatch, "read_window", AsyncMock(side_effect=ValueError("播放失败"))):
            self.save("rewatch_film", await rewatch.run(self.root, self.s, self.args))
        self.assertIn("复看", film_choice.issue(self.s))
        self.assertEqual(len(film_choice.options(self.s)), 2)
        film_choice.choose(self.s, film_choice.options(self.s)[0])
        self.assertFalse(film_choice.issue(self.s))
        self.assertIsNone(film_choice.tools_for(self.s, [rewatch.tool()]))
        with self.assertRaises(ValueError):
            director_study.study(self.s, dict(findings=[], rejected="不适合主体"))
        self.assertIn("主体", film_choice.issue(self.s))
        film_choice.delegate(self.s)
        self.assertFalse(film_choice.issue(self.s))
