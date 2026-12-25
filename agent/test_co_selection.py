"""Offline tests of the V5.4V request boundary, including saved T receipts when available."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop
import board
import co_selection
import guidance
import reference
import works
from project import Image
from react_agent import vision
from test_director_study import direct
import test_guided
from test_guided import URL
from test_loop import answer
from test_reference import query
from test_shot_design import BRIEF, CLIP, film, read_film
from test_user_choices import ask
from test_board import invoke


def project():
    return dict(ref=reference.configure(BRIEF,[],develop=True,interactive=True),turn=0,
                status="active", used=0, urls=[], items=[dict(role="user",content=BRIEF)])


class DecisionFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("api.httpx.AsyncClient",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("network")))

    async def test_film_then_idea_then_whole_scene_pool(self):
        s=project()
        scenes=[test_guided.Guided.static((12,i*15,30)) for i in range(11)]
        results=works.assemble([(dict(title="置景",level="摄影候选",url=URL),scenes)],"两代人怎么同框")
        script=[[query()],[read_film(people=[1,7])],[ask()],[ask()],[direct()],answer()]
        with patch.object(loop,"request",AsyncMock(side_effect=script)) as model, \
             patch.object(works,"find",AsyncMock(side_effect=[film("人物广告",CLIP,15),results])):
            await loop.loop(self.root,s,0)
            self.assertEqual(s["look"]["pool"],"films")
            self.assertEqual(len(s["look"]["options"]),1)
            await loop.loop(self.root,s,0)
            self.assertEqual(model.await_count,1)
            reference.select(s,1,"看结尾的节奏")
            await loop.loop(self.root,s,0)
            self.assertEqual(s["look"]["topic"],"创意方向")
            req=model.await_args_list[2].args[2]
            self.assertEqual([t["name"] for t in req["tools"]],["ask_choice"])
            self.assertEqual(req["tool_choice"],"required")
            reference.select(s,-1,"不要坐着")
            await loop.loop(self.root,s,0)
            self.assertEqual(s["look"]["topic"],"创意方向")
            reference.select(s,None,"改成祖孙俩模仿彼此的动作。")
            await loop.loop(self.root,s,0)
            self.assertEqual(s["status"],"choosing")
            self.assertEqual(s["look"]["pool"],"images")
            self.assertEqual(model.await_count,5)
            self.assertEqual(len(s["look"]["options"]),11)
            s=loop.read(self.root/"state.json")
            reference.select(s,[11,2],"只借配色，不保留沙发")
            await loop.loop(self.root,s,0)
            req=model.await_args_list[-1].args[2]
            self.assertIn("E05-01 图11、E05-01 图2",req["instructions"])
            self.assertIn("只借配色",str(req["input"]))
            self.assertFalse(any("pool_turn" in i for i in req["input"]))
            self.assertNotIn("pending_video",s)
            self.assertEqual([x["answer"]["picks"] for x in s["pool_history"]],[[1],[11,2]])
            self.assertEqual(s["used"],0)

    async def test_decline_does_not_accept_previous_film(self):
        s=project()
        with patch.object(loop,"request",AsyncMock(side_effect=[[query()],[query("new spot")]])) as model, \
             patch.object(works,"find",AsyncMock(side_effect=[film("原片",CLIP,15),({},[])])):
            await loop.loop(self.root,s,0)
            with self.assertRaises(ValueError):
                reference.select(s,[1,1],"")
            reference.select(s,-1,"换一组")
            await loop.loop(self.root,s,0)
            self.assertEqual(s["status"],"answered")
            self.assertEqual(s["pool_empty"],"films")
            self.assertEqual([x["name"] for x in model.await_args_list[-1].args[2]["tools"]],["find_references"])
            self.assertFalse(reference.has_sequence(s))

    async def test_revision_waits_for_new_look_before_any_production(self):
        s=project()
        s.update(turn=14,boards=[dict(turn=7,cards=[])],revision=dict(turn=14,feedback="首先场景就不太行",base=1),
                 visual_choice=dict(turn=4,chosen=[]),visual_feedback=14,versions=[dict(id=1)])
        s["items"].append(dict(role="user",content="首先场景就不太行"))
        pics=[test_guided.Guided.static((50,i*30,60)) for i in range(3)]
        result=(dict(images=pics),[[str(n),p["preview"]] for n,p in enumerate(pics)])
        calls=[invoke("search_images",query="lion dance workshop"),invoke("render_image"),invoke("render_video")]
        with patch.object(loop,"request",AsyncMock(return_value=calls)) as request, \
             patch.object(loop,"tool",AsyncMock(return_value=result)) as tool:
            await loop.loop(self.root,s,3)
            self.assertIn("真实置景",request.await_args.args[2]["instructions"])
            self.assertEqual(tool.await_count,1)
            self.assertEqual(tool.await_args.args[1]["name"],"search_images")
            self.assertEqual(s["status"],"choosing")
            self.assertNotIn("pending_video",s)
            self.assertEqual(s["used"],0)
            self.assertEqual(len(board.active_boards(s)),1)
            reference.select(s,2,"只取空间，人物不变")
            self.assertFalse(board.active_boards(s))
            self.assertIn("E15-01 图2",guidance.build(s)[0])
            self.assertEqual(len(s["versions"]),1)

    def test_text_and_questions(self):
        self.assertEqual(co_selection.typed("选第十一张和第2张",12),[11,2])
        self.assertEqual(co_selection.typed("我选B，这次换成蓝色",2),[2])
        self.assertEqual(co_selection.typed("不要第2张",3),[])
        self.assertEqual(co_selection.typed("A和B都不喜欢",2),[-1])
        self.assertTrue(loop.discussing_choice(dict(project(),status="choosing"),"选第二张会不会太暗？"))
        self.assertFalse(loop.discussing_choice(dict(project(),status="choosing"),"第二张，只取景深"))


class Revisions(unittest.TestCase):
    def test_finished_projects_accept_new_material(self):
        base=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(vision,"CACHE",base/"cache"))
        self.enterContext(patch.object(loop,"ROOT",base))
        self.enterContext(patch.object(loop.official,"configure"))
        self.enterContext(patch.object(loop.official,"enabled",return_value=True))
        pic=base/"location.png"
        Image.new("RGB",(400,320),"red").save(pic)
        for n,status in enumerate(("answered","review","accepted","stopped"),1):
            with self.subTest(status=status):
                key=str(n)*32
                root=base/"runs"/key
                root.mkdir(parents=True)
                s=dict(project(),status=status,turn=14,answer="已交付",boards=[dict(turn=6,cards=[])],
                       versions=[dict(id=1),dict(id=2)],current_version=2,accepted_version=2)
                loop.write(root/"state.json",s)
                runner=AsyncMock()
                with patch.object(sys,"argv",["loop","--run",key,"--base=1","--asset",str(pic),"--reply=换成照片里的老狮馆"]):
                    loop.main(runner)
                state=runner.await_args.args[1]
                self.assertEqual(state["status"],"active")
                self.assertEqual(state["revision"]["base"],1)
                self.assertNotIn("accepted_version",state)
                self.assertEqual(len(state["versions"]),2)
                self.assertEqual(state["evidence"]["E00-01"]["turn"],14)
                self.assertEqual(len(state["evidence"]["E00-01"]["visuals"]),1)
                self.assertIn("老狮馆",str(reference.context(state)))
                self.assertFalse(board.active_boards(state))
                self.assertNotIn("pending_video",state)

    def test_historical_scene_receipts(self):
        import os
        fixture = os.getenv("BOUNCE_SCENE_FIXTURE")
        if not fixture:
            self.skipTest("Optional local replay fixture is not configured")
        root = Path(fixture).resolve()
        old = root.parents[1]
        if not (root/"state.json").exists():
            self.skipTest("历史项目未安装")
        self.enterContext(patch.object(vision,"CACHE",old/"backend"/".references"))
        original=loop.read(root/"state.json")
        s=project()
        for turn in (4,18):
            source=f"E{turn:02}-01"
            s.update(turn=turn,evidence={source:original["evidence"][source]})
            receipt=loop.read(root/f"tool-{turn:02}-01.json")
            # decisions.tag supplies this ID after raw tool results are saved.
            receipt[0]["evidence_id"]=source
            if turn==18:
                s.update(visual_feedback=15,revision=dict(turn=15),boards=[dict(turn=7)])
            co_selection.offer(s,[dict(name="develop_reference")],[receipt])
            options=s["look"]["options"]
            expected={n for row in receipt[0]["scene_options"] for n in row["numbers"]}
            self.assertEqual(len(expected),11 if turn==4 else 12)
            self.assertTrue(expected.issubset({o["number"] for o in options}))
            self.assertTrue(all(not o["change"] for o in options))
            real_board=next(b for b in original["boards"] if b["turn"]==(7 if turn==4 else 21))
            card=next(c for c in real_board["cards"] if c["role"]=="场景")
            position=next(i for i,o in enumerate(options,1) if o["key"]==card["key"])
            reference.select(s,[position],"按用户反馈调整场景")
            self.assertFalse(board.active_boards(s))
            self.assertIn(f"{source} 图{card['number']}",co_selection.prompt(s))
        self.assertIn("E18-01 图2",co_selection.prompt(s))
        self.assertNotIn("E04-01 图42",co_selection.prompt(s))
