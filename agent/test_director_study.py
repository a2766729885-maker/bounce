"""Offline run of the project loop. No calls to a model, search provider or image service."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import actions
import board
import decisions
import development
import director_study as study
import film_study
import reference
import works
from api import read
from react_agent import vision
from test_board import invoke
from test_development import develop
import test_guided
from test_guided import URL, CLIP
from test_loop import answer
from test_reference import query, selection
from test_scout import project


def observation(**updates):
    return dict(dict(source="E01-01", frames=[13, 14, 15],
                     observe="双人全身中间插入落脚特写，再回到两人。",
                     effect="观众把重心变化归因于脚下的动作。",
                     without="跳过特写就只会注意到两个人的位置变化。",
                     principle="在重心转换处切细节，随后让全身动作兑现它。"), **updates)


def read_work(**changes):
    return invoke(study.NAME, findings=[observation(**changes)], rejected="")


def direct(number=1):
    fields = json.loads(develop()["arguments"])
    for k in ("source", "number", "principle", "observation"):
        del fields[k]
    return invoke(development.NAME, finding=number, choice="用刹车时的支点代替舞步，能看清相互扶稳的动作", **fields)


def layout(**options):
    a = json.loads(selection(13, 1)["arguments"])
    a["cards"][0].update(role="原理")
    a["cards"][1].update(source="E03-01", role="产品")
    a.update(product="鞋", reject_production="", film_beats=[
        dict(finding=0, until_s=3, adapt="先交代车厢"),
        dict(finding=1, until_s=7, adapt="刹车时脚跟支住地面"),
        dict(finding=1, until_s=12, adapt="回到全身看相互扶稳的乘客"),
        dict(finding=0, until_s=15, adapt="产品定帧")])
    return invoke(board.SET, **{**a, **options})


def render(phase=2):
    return invoke("render_image", reason="产品试帧", cards=[2], product_visible=True,
                  reference="", prompt="车窗边", beats=[phase], ratio="16:9")


class StudyFirst(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(vision, "CACHE", self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient", side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session", side_effect=AssertionError("network")))
        self.s = project("给鞋履品牌做15s TVC")
        # Projects with a saved pre-shot-design manifest keep the old board and prompt.
        self.s["ref"].pop("shot_design", None)
        self.groups = [
            (dict(title="原片", url=CLIP, level="视频抽帧"),
             [dict(time=n-.72, **test_guided.Guided.static((n,40,30))) for n in range(1,60)]),
            (dict(title="第二支片", url=CLIP+"b", level="视频抽帧"),
             [dict(time=60., **test_guided.Guided.static("blue"))]),
            (dict(title="独立摄影", url=URL, level="摄影候选"), [test_guided.Guided.static("white")]),
            (dict(title="播放器", url=CLIP, level="播放器页面配图"), [test_guided.Guided.static("green")])]
        self.first = works.assemble(self.groups, "动作的起因")
        self.second = works.assemble([(dict(title="产品",url=URL,level="产品候选"),
                                       [test_guided.Guided.static("red")])], "核实鞋型")

    def found(self):
        c = query()
        d, pics = decisions.tag(self.s, 1, 1, c, self.first)
        self.s.update(turn=1)
        reference.collect(self.s, 1, c, d)
        self.s["items"].append(dict(_visuals=pics))

    def study(self, call):
        row = loop.prepare(self.root, self.s, [call])[1][0]
        reference.collect(self.s, 2, call, row)
        self.s.update(turn=2)
        return row

    async def test_loop_reads_then_proposes_then_renders_and_resumes(self):
        model = AsyncMock(side_effect=[[query()], [read_work()], [direct()], [layout(),render()]])
        with patch.object(loop, "request", model), patch.object(
                works,"find",AsyncMock(side_effect=[self.first, self.second])) as search:
            await loop.loop(self.root,self.s,0)
        self.assertEqual(search.await_count,2)
        calls = [c.args[2] for c in model.await_args_list]
        self.assertEqual(calls[0]["tool_choice"],"required")
        self.assertEqual({t["name"] for t in calls[0]["tools"]},{works.FIND,"load_skill"})
        allowed = {t["name"] for t in calls[1]["tools"]}
        self.assertTrue({study.NAME, "rewatch_film"} <= allowed)
        self.assertFalse({development.NAME, board.SET, "render_image"}.intersection(allowed))
        self.assertEqual(calls[1]["tool_choice"],"required")
        self.assertFalse(calls[1]["parallel_tool_calls"])
        self.assertNotIn("本片情境",calls[1]["instructions"])
        self.assertNotIn(development.NAME,[t["name"] for t in calls[0]["tools"]])
        self.assertNotIn(board.SET,[t["name"] for t in calls[2]["tools"]])
        self.assertIn(development.NAME,[t["name"] for t in calls[2]["tools"]])
        tools = {t["name"]:t["parameters"] for t in calls[3]["tools"]}
        self.assertNotIn("film_range",tools[board.SET]["properties"])
        self.assertNotIn("principle",tools[development.NAME]["properties"])
        self.assertEqual(set(tools[board.SET]["properties"]["film_beats"]["items"]["properties"]),
                         {"adapt","finding","until_s"})
        result = json.loads(calls[2]["input"][-1]["output"])
        f = result["findings"][0]
        self.assertEqual(f["frames"], [13,14,15])
        self.assertEqual(f["times"], [12.28,13.28,14.28])
        state = read(self.root/"state.json")
        self.assertEqual(state["turn"],3)
        b = state["pending_board"]
        self.assertEqual(len(b["film_keys"]),3)
        self.assertEqual(b["development"]["number"],13)
        self.assertEqual(b["development"]["observation"],f["observe"])
        self.assertEqual(b["cards"][0]["observe"],f["observe"])
        def image_count(request):
            return sum(block["type"]=="input_image" for item in request["input"]
                       if isinstance(item.get("content"),list) for block in item["content"])
        self.assertEqual([image_count(req) for req in calls], [0,62,6,7])
        self.assertIn("自主设计",b["timing"])
        self.assertIn("发现 1",b["timing"])
        self.assertEqual([r["turn"] for r in state["studies"]],[1,2,3])
        pending = read(self.root/"pending.json")[1]
        payload = json.loads(pending["arguments"])
        self.assertIn(f["effect"],payload["prompt"])
        self.assertIn("刹车时脚跟",payload["prompt"])
        self.assertNotIn("产品定帧",payload["prompt"])
        self.assertEqual(payload["reference"],b["cards"][1]["file"])
        (self.root/"image-01.png").write_bytes((self.root/payload["reference"]).read_bytes())
        with patch.object(loop,"request",AsyncMock(side_effect=[[layout(),render()],answer()])), \
                patch.object(actions,"request",AsyncMock(return_value=[dict(file="image-01.png")])) as send:
            await loop.loop(self.root,state,1)
        send.assert_awaited_once()
        self.assertEqual(state["status"],"review")
        self.assertEqual(state["renders"][0]["beats"],[2])
        sent_keys={k for r in reference.context(state) for _,k in r.get("_visuals",[])}
        self.assertEqual(sent_keys.intersection(state["evidence"]["E01-01"]["visuals"]),set(f["keys"]))
        self.assertEqual(len(state["evidence"]["E01-01"]["media"]),62)
        check=film_study.edit_check(b["film_beats"], [[0,15,"image-01.png"]],state["renders"])
        self.assertEqual(check["phases"][1]["effect"],f["effect"])
        self.assertEqual(check["phases"][0]["finding"],0)

    async def test_no_premature_or_same_call_generation(self):
        self.found()
        with patch.object(works,"find",AsyncMock()) as search, patch.object(actions,"request",AsyncMock()) as paid:
            calls=[read_work(),direct(),layout(),render()]
            errors=await loop.batch(self.root,self.s,calls)
            self.assertTrue(all(d.get("no_charge") and d.get("not_sent") for d,_ in errors))
            self.assertFalse(study.prior(self.s))
            for c in [direct(),develop()]:
                data,_=await development.search(self.root,self.s,json.loads(c["arguments"]))
                self.assertTrue(data["not_sent"])
            search.assert_not_awaited()
            paid.assert_not_awaited()

    def test_reject_invented_or_cross_film_observations(self):
        self.found()
        for override in (dict(source="E10-02"),dict(frames=[0]),dict(frames=[True]),
                         dict(frames=[14,13]),dict(frames=[59,60]),dict(frames=[60,61]),
                         dict(frames=[62]),dict(frames=[]),dict(frames=[63]),dict(without="")):
            err=loop.prepare(self.root,self.s,[read_work(**override)])[1][0]
            self.assertIn("error",err,override)
        self.s["ref"]["skip"]=[self.s["evidence"]["E01-01"]["visuals"][13]]
        self.assertIn("error",loop.prepare(self.root,self.s,[read_work()])[1][0])

    def test_study_does_not_force_full_coverage_or_take_caller_observation(self):
        self.found()
        self.study(read_work(frames=[3,5,14]))
        self.assertFalse(reference.reading(self.s))
        a=json.loads(direct()["arguments"])
        d=development.plan(self.s,dict(a,observation="擅自改写",principle="事后概括"))
        self.assertEqual(d["observation"],observation()["observe"])
        self.assertEqual(d["number"],5)
        with self.assertRaises(ValueError):
            development.plan(self.s,dict(a,finding=99))
        b=dict(development=d,timing="本片节奏")
        beats=json.loads(layout()["arguments"])["film_beats"]
        for bad in ([],[dict(beats[0],finding=True)], [dict(beats[0],finding=5)], [beats[0]],
                    [beats[1],beats[0]],[dict(beats[1],until_s=float("nan"))]):
            with self.assertRaises(ValueError):
                study.map_beats(self.s,b,bad)
        study.map_beats(self.s,b,beats)
        self.assertEqual(len(b["film_keys"]),3)
        self.s["ref"]["skip"]=b["film_keys"][:1]
        self.assertTrue(reference.reading(self.s))
        with self.assertRaises(ValueError):
            study.finding(self.s,1)

    def test_reject_all_then_search_again_and_static_evidence(self):
        self.found()
        self.assertIn("error",loop.prepare(self.root,self.s,[read_work(frames=[61])])[1][0])
        self.study(invoke(study.NAME,findings=[],rejected="视频只见片尾，照片是目录"))
        self.assertTrue(study.declined(self.s))
        self.assertEqual(reference.request_options(self.s),{})
        self.assertFalse(reference.reading(self.s))
        c=query("different")
        data,_=decisions.tag(self.s,3,1,c,self.second)
        reference.collect(self.s,3,c,data)
        self.s["turn"]=3
        self.assertTrue(reference.reading(self.s))
        row=study.study(self.s,dict(findings=[observation(source="E03-01",frames=[1])],
                                    rejected="早前影片不适合学习时序"))
        self.assertEqual(row["findings"][0]["times"],[])

    def test_non_production_and_old_runs(self):
        for brief in ("给鞋子做一张海报", "制作一条TVC不要联网", "只研究这支广告 "+CLIP, "只是聊天"):
            self.assertFalse(study.enabled(project(brief)))
        self.found()
        self.s["ref"].pop("study_first")
        self.assertFalse(reference.reading(self.s))
        self.assertNotIn(study.NAME,loop.instructions(self.s))
        self.assertNotIn(study.NAME,[t["name"] for t in reference.tools(loop.TOOLS,develop=True)])
        self.assertIn("error",loop.prepare(self.root,self.s,[read_work()])[1][0])

    def test_tvc_uses_a_verified_sequence_before_a_photo(self):
        self.found()
        self.s["studies"][0]["works"][0]["seconds"]=59
        findings=[observation(use="广告整体",frames=[2,22,54]),
                  observation(use="仅视觉",frames=[61]),
                  observation(use="广告片段",frames=[54,55])]
        r=self.study(invoke(study.NAME,findings=findings,rejected=""))
        self.assertEqual(r["film_candidates"],[1])
        for n in (2,3):
            with self.assertRaisesRegex(ValueError,"广告时序"):
                development.plan(self.s,json.loads(direct(n)["arguments"]))
        d=development.plan(self.s,json.loads(direct()["arguments"]))
        self.assertEqual(d["primary_use"],"广告整体")
        self.assertEqual(d["primary_keys"],r["findings"][0]["keys"])
        b=dict(development=d,timing="本片")
        with self.assertRaisesRegex(ValueError,"最后一段"):
            study.map_beats(self.s,b,[dict(finding=0,adapt="动作",until_s=12),
                                     dict(finding=1,adapt="尾标",until_s=15)])
        study.map_beats(self.s,b,json.loads(layout()["arguments"])["film_beats"])
        self.assertIn("主参考 · 原片 · 广告整体",b["timing"])
        self.s["ref"].pop("tvc_primary")
        self.assertEqual(development.plan(self.s,json.loads(direct(2)["arguments"]))["number"],61)

    def test_tvc_prefers_complete_match_and_keeps_short_spot_visible(self):
        self.groups[0][0].update(seconds=15)
        self.groups[0][1][:]=self.groups[0][1][:15]
        self.first=works.assemble(self.groups,"15 秒广告")
        self.found()
        r=self.study(read_work(frames=[1,7,14],use="广告整体"))
        f=r["findings"][0]
        self.assertEqual(f["use"],"广告整体")
        self.assertEqual(study.candidates(self.s,[dict(f,id=2,duration=45),f]),[1])
        self.assertFalse(study.unused_samples(self.s))
        self.s["studies"][0]["works"][0]["partial"]=True
        self.assertEqual(study.study(self.s,dict(findings=[observation(frames=[1,7,14],
            use="广告整体")]))["findings"][0]["use"],"广告片段")

    def test_tvc_rejects_still_as_sequence_and_can_decline_unsuitable_footage(self):
        self.found()
        for n in (60,61):
            self.assertIn("error",loop.prepare(self.root,self.s,[read_work(frames=[n],use="广告片段")])[1][0])
        args=dict(findings=[observation(frames=[61],use="仅视觉")],rejected="视频是教程，未见广告")
        r=self.study(invoke(study.NAME,**args))
        self.assertEqual(r["film_candidates"],[])
        d=development.plan(self.s,json.loads(direct()["arguments"]))
        self.assertEqual(d["primary_use"],"仅视觉")
        b=dict(development=d,timing="创作")
        study.map_beats(self.s,b,json.loads(layout()["arguments"])["film_beats"])
        self.assertIn("镜头节奏自主设计",b["timing"])

    async def test_user_supplied_picture_can_be_studied_without_a_film(self):
        path=self.root/"assets"/"user.png"
        path.parent.mkdir()
        path.write_bytes(vision.preview_bytes(self.first[1][60][1]))
        self.s["ref"]["assets"]=["assets/user.png"]
        self.s["items"][0]["content"]+="，保留这双鞋"
        await reference.initialize(self.root,self.s)
        self.assertEqual(reference.request_options(self.s)["tool_choice"]["name"],works.FIND)
        self.s["ref"]["attempts"]=2  # No usable TVC after the two searches.
        self.assertTrue(reference.reading(self.s))
        c=read_work(source="E00-01",frames=[1],observe="深色鞋面突出白色鞋带")
        result=loop.prepare(self.root,self.s,[c])[1]
        self.assertEqual(result[0]["findings"][0]["times"],[])
        reference.record(self.s,[c],[result],1)
        self.s["turn"]=1
        self.assertEqual(reference.request_options(self.s)["tool_choice"]["name"],development.NAME)
        d=development.plan(self.s,dict(json.loads(direct()["arguments"]),keep="保留这双鞋"))
        self.assertEqual(d["source"],"E00-01")
        self.s["studies"].append(dict(development=d,turn=2,source="E02-01"))
        self.s["turn"]=2
        self.assertTrue(development.active(self.s))
        self.s["ref"]["skip"]=[d["key"]]
        self.assertIsNone(development.active(self.s))
