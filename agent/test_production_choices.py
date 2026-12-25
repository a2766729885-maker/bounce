"""Exercise existing turn boundaries. No search service or inference request."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import loop
import api
import board
import decisions
import development
import direction
import director_study
import guidance
import reference
import rewatch
import video_agent as video
import works
from bridge import config, connect
from project import Image
from react_agent import vision
from test_board import invoke
from test_scout import project


class ProductionChoices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(vision,"CACHE",self.root/"cache"))
        self.enterContext(patch("fieldwork.public_session",side_effect=AssertionError("network")))
        self.enterContext(patch("fieldwork.hosted",side_effect=AssertionError("network")))

    async def test_two_settings_one_development_result(self):
        s=project("做一条15秒TVC")
        s["evidence"]={}
        def images(query):
            keys={"courtyard":"1234","rooftop":"1567"}[query]
            return dict(images=[dict(source="https://example.org/"+k,preview=k) for k in keys]),[]
        d=dict(key="opening",scene="转身传球",space="新置景",treatment="镜内连续")
        with patch.object(development,"plan",return_value=d),patch.object(works.web,"images",AsyncMock(side_effect=images)) as web:
            data,pics=await development.search(self.root,s,dict(visual_query="courtyard",
                visual_retry="rooftop",treatment=d["treatment"],intent=dict(basis="街球",open="转身",visual="空间")))
        self.assertEqual(web.await_count,2)
        self.assertEqual([k for _,k in pics],["1","5","2","6","3","7","4"])
        self.assertEqual([x["numbers"] for x in data["scene_options"]],[[1,3,5,7],[2,4,6]])
        self.assertEqual(data["development"]["scene_options"],data["scene_options"])
        self.assertIn("design.setting",data["next"])

    async def test_full_scene_and_styling_choices_reach_the_model_together(self):
        s=project("做一条15秒TVC")
        s["evidence"]={}
        def images(query):
            rows=[]
            for i in range(8):
                stream=io.BytesIO()
                Image.new("RGB",(240,240),({"steps":1,"street":2,"looks":3}[query]*60, i*30,0)).save(stream,"PNG")
                rows.append(dict(source=f"https://example.org/{query}/{i}",preview=vision.cache_preview(stream.getvalue())))
            return dict(images=rows),[]
        args=dict(visual_query="steps",visual_retry="street",cast_query="looks",treatment="镜内连续",
                  intent=dict(basis="街球",open="转身",visual="空间",cast="服装与姿态"))
        d=dict(key="opening",scene="转身传球",space="新置景",treatment=args["treatment"])
        with patch.object(development,"plan",return_value=d),patch.object(works.web,"images",AsyncMock(side_effect=images)) as web:
            data,pics=await development.search(self.root,s,args)
        self.assertEqual(web.await_count,3)
        self.assertEqual([lane["numbers"] for lane in data["scene_options"]],
                         [[1,3,5,7,9,11],[2,4,6,8,10,12]])
        self.assertEqual([im["level"] for im in data["images"]],["摄影候选"]*12+["人物候选"]*6)
        call=invoke(development.NAME,**args)
        receipt,pics=decisions.tag(s,1,1,call,(data,pics))
        reference.collect(s,1,call,receipt)
        s["items"].append({"_visuals":pics})
        blocks=api.hydrate(reference.context(s),self.root)[-1]["content"]
        self.assertEqual(len([x for x in blocks if x["type"]=="input_image"]),18)
        self.assertEqual(s["evidence"]["E01-01"]["visuals"],[im["preview"] for im in data["images"]])

    async def test_same_search_or_empty_lane(self):
        async def images(query):
            return dict(images=[dict(source="https://example.org/"+k,preview=k)
                                for k in ("1234" if query=="room" else "")]),[]
        with patch.object(works.web,"images",AsyncMock(side_effect=images)) as web:
            item=await works.find(self.root,"光从哪来","","room",visual_retry="room",supplement=True,compare_sets=True)
            self.assertNotIn("scene_options",item[0])
            self.assertEqual(web.await_count,1)
            data,pics=await works.find(self.root,"用窗景","","room",visual_retry="bridge",supplement=True,compare_sets=True)
            self.assertEqual(len(pics),4)
            self.assertEqual(data["scene_options"][1]["numbers"],[])

    def test_rewatch_stays_available_after_declining_first_film(self):
        s=project("做一条15秒TVC")
        s.update(turn=2, studies=[dict(turn=1,works=[dict(preview_only=True,numbers=[1,2,3],seconds=16)]),
                                dict(turn=2,findings=[],retry_fit=True)])
        tools,opts=guidance.tools_for(s,[dict(name=n) for n in (works.FIND,rewatch.NAME,board.SET)])
        self.assertEqual({t["name"] for t in tools},{works.FIND,rewatch.NAME})
        self.assertEqual(opts["tool_choice"],"required")

    def test_duration_ranks_without_vetoing_a_studied_alternative(self):
        s=project("做一条15秒TVC")
        f=dict(id=1,times=[0,6,14],duration=15,fit="主体",use="广告整体")
        second=dict(f,id=2,duration=20)
        self.assertEqual(director_study.selectable(s,[second,f,dict(f,id=3,use="仅视觉")]),[1,2])
        self.assertEqual(director_study.selectable(s,[f,dict(second,fit="辅助")]),[1])

    def test_route_discrepancy_is_visible_without_retry_or_mutation(self):
        model="doubao-seedance-2.6"
        beats=[dict(start_s=0,until_s=6,join="切镜衔接"),dict(start_s=6,until_s=15,join="结尾")]
        book=dict(turn=1,film_beats=beats,cards=[])
        s=dict(turn=1,ref={},items=[],video=dict(required=True,models=[model]),boards=[book])
        def check(route,groups):
            book["production_route"]=dict(mode=route,plan="保持球的方向")
            calls=[dict(invoke(video.RENDER,model=model,reason="保持球的方向",purpose="成片",
                mode="text",seconds=seconds,beats=ids,prompt="球向右弹跳",resolution="720p",
                ratio="16:9",images=[],videos=[],omissions=[]),call_id=str(i))
                for i,(seconds,ids) in enumerate(groups)]
            batch=video.approval(self.root,s,calls)
            current,note=video.review_proposal(self.root,s,calls,batch)
            self.assertIs(current,batch)
            self.assertEqual([(p["seconds"],p["beats"]) for p in current["plans"]],groups)
            return note
        whole=[(15,[1,2])]
        split=[(6,[1]),(9,[2])]
        self.assertEqual(check("整段生成",whole),"")
        self.assertEqual(check("分段生成",split),"")
        self.assertIn("一次请求",check("分段生成",whole))
        self.assertIn("2 次请求",check("整段生成",split))
        self.assertEqual(check("整段生成",split[:1]),"")
        self.assertEqual(check("整段生成",split[:1]+whole),"")
        self.assertEqual(check("混合制作",whole),"")

    def test_plan_uses_cuts_not_beats(self):
        beats=[dict(join=x) for x in ("切镜衔接","镜内连续","切镜衔接","镜内连续","镜内连续","结尾")]
        b=dict(turn=1,film_beats=beats,timing="两次切镜\n\n主参考",insight="",design=dict(sound="100 BPM，8.4秒抽走伴奏，角标"))
        args=dict(creative=dict(signature="抢答",styling="银铃",payoff="铃回应",ending="随动作结束"),
                  production_route=dict(mode="混合制作",plan="接触和表情分开，铃声按实帧对齐"))
        direction.resolve({},b,args)
        self.assertIn("混合制作",b["timing"].split("\n\n")[0])
        note=video.production_advice(b)
        self.assertIn("1 / 2–3 / 4–6",note)
        self.assertEqual(video.production_advice(dict(film_beats=[],timing="")), "")
        self.assertIn("时间线",note)
        self.assertIn("字标",note)
        for hint in (note,video.production_advice(dict(film_beats=beats[3:]))):
            self.assertIn("一次可生成多镜",hint)
            self.assertIn("同一镜头也可衔接多段",hint)
            self.assertNotIn("优先分开",hint)
        spec=video.tools(dict(video=dict(models=["doubao-seedance-2.6"])))[0]
        reason=spec["parameters"]["properties"]["reason"]["description"]
        self.assertNotIn("比分段好",reason)
        self.assertIn("生成几秒",reason)
        self.assertEqual(video.production_advice(dict(film_beats=[dict(adapt="旧项目")])), "")
        tools=reference.tools(loop.TOOLS,film=True,develop=True,guided=True,study_first=True,shot_design=True)
        fields=next(t["parameters"] for t in tools if t["name"]==board.SET)
        self.assertIn("production_route",fields["required"])

    async def test_local_sources_through_loop(self):
        s=project("做一条三维几何动效TVC")
        s["ref"]["target_seconds"]=1
        s.update(video=dict(required=True,models=[]),boards=[dict(turn=1,timing="旋转",cards=[])],turn=1)
        async with connect(self.root,{"studio":config()["studio"]}) as registry:
            async def run(name,**params):
                calls=[invoke(name,**params)]
                results=await loop.batch(self.root,s,calls,registry,staged={})
                self.assertNotIn("error",results[0][0],results[0][0])
                self.assertGreater(results[0][0]["verified"]["different_samples"],1)
                self.assertTrue(results[0][1])
                s["turn"]+=1
                reference.record(s,calls,results,s["turn"])
            await run(video.THREE,out="loop.mp4",seconds=1,width=320,height=180,fps=12,
                objects=[dict(shape="torus",keys=[dict(t=1,rotation=[0,100,0])])])
            self.assertTrue(s["video_clips"][0]["local"])
            self.assertTrue(video.gap(s))
            await run(video.EDIT,out="spot.mp4",width=320,height=180,fps=12,
                clips=[dict(file="output/loop.mp4",seconds=1)],
                layers=[dict(shape="rect",width=28,height=4,keyframes=[dict(t=.8,x=48)])],
                audio=[dict(tone=600,start=.3,end=.6)])
        self.assertEqual(video.gap(s),"")
        self.assertEqual(s["edits"][0]["animated_layers"],1)
        self.assertTrue(s["edits"][0]["audio"])
        s["edits"][0]["clips"]=[dict(file="image-01.png",seconds=1)]
        self.assertTrue(video.gap(s))
        s["boards"][0]["production_route"]=dict(mode="本地制作")
        self.assertEqual(video.gap(s),"")
        s["edits"][0]["verified"]["different_samples"]=1
        self.assertTrue(video.gap(s))
