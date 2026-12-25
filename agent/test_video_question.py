"""Offline regression for a production question before the first video draft."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import loop
import video_draft
from api import read


def message(text):
    return [dict(type="message", content=[dict(type="output_text", text=text)])]


class VideoQuestion(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base / "runs" / ("a" * 32)
        self.root.mkdir(parents=True)
        self.enterContext(patch.object(loop, "ROOT", self.base))
        self.enterContext(patch.object(loop.official, "configure"))
        self.enterContext(patch.object(loop.official, "enabled", return_value=True))
        self.enterContext(patch("api.httpx.AsyncClient", side_effect=AssertionError("network")))
        self.enterContext(patch.object(loop, "refresh_research", AsyncMock()))
        self.model = self.enterContext(patch.object(loop, "request", AsyncMock()))
        brief = "做一支 15 秒 TVC"
        self.s = dict(turn=11, status="active", used=2, urls=[],
                      items=[dict(role="user", content=brief)],
                      video=dict(required=True, models=["doubao-seedance-2.5"]),
                      ref=dict(loop.reference.configure(brief, [], develop=True), draft_only=True),
                      boards=[dict(turn=7, cards=[])],
                      renders=[dict(turn=t, file=f"image-0{i}.png", id=f"图 {i}")
                               for i, t in enumerate((8, 10), 1)])

    def send(self,text,*extra):
        resume=AsyncMock()
        with patch.object(sys,"argv",["loop.py","--run",self.root.name,"--reply="+text,*extra]):
            loop.main(resume)
        return resume

    def test_consultation_does_not_revoke_video_or_dismiss_approval(self):
        q="所以你建议不用预先生成分镜照片是吗"
        loop.video_agent.feedback(self.s,q)
        self.assertTrue(self.s["video"]["required"])
        args=dict(mode="text",prompt="球落地",reason="检验弹跳",seconds=4,beats=[],
                  ratio="16:9",resolution="720p",model="doubao-seedance-2.5",images=[],videos=[])
        call=dict(type="function_call",name="render_video",call_id="ball",arguments=json.dumps(args))
        pending=self.s["pending_video"]=loop.video_agent.approval(self.root,self.s,[call])
        loop.write(self.root/"turn-12.json",dict(output=message("这是视频方案")+[call]))
        loop.write(self.root/"state.json",self.s)
        self.model.side_effect=[message("建议先做关键帧"),message("镜头三")]
        self.send(q,"--images=unlimited").assert_not_awaited()
        self.send("你建议先做哪张？").assert_not_awaited()
        saved=read(self.root/"state.json")
        self.assertEqual((saved["turn"],saved["used"],saved["pending_video"]),(11,2,pending))
        self.assertTrue(saved["video"]["required"])
        self.assertNotIn("versions",saved)
        self.assertEqual([x["content"] for x in saved["items"][1:]],
            ["这是视频方案",q,"建议先做关键帧","你建议先做哪张？","镜头三"])
        for request in self.model.await_args_list:
            body=request.args[2]
            self.assertEqual(body["tools"],[])
            self.assertEqual(body["tool_choice"],"none")
            self.assertIn("球落地",str(body["input"]))
            self.assertNotIn("function_call",str(body["input"]))
        resume=self.send("帮我改一下好吗")
        revised=resume.await_args.args[1]
        self.assertNotIn("pending_video",revised)
        self.assertEqual(sum(x.get("content")=="这是视频方案" for x in revised["items"]),1)
        self.assertNotIn("chat_anchor",revised)

    def test_pending_image_consultation_preserves_replay_fingerprint(self):
        s=dict(items=[dict(role="user",content="测试")],turn=1,used=0,status="active",urls=[],reminder_turn=1)
        batch=message("试试这个光线")+[dict(type="function_call",call_id="img",name="render_image",arguments="{}")]
        loop.write(self.root/"turn-02.json",dict(output=batch))
        self.model.side_effect=[batch,message("我建议柔光"),batch,message("已出图")]
        with patch.object(loop,"tool",AsyncMock(return_value=({},[]))) as paid:
            asyncio.run(loop.loop(self.root,s,0))
            before=(self.root/"pending.json").read_bytes()
            self.send("为啥要用柔光？","--images=unlimited").assert_not_awaited()
            self.assertEqual((self.root/"pending.json").read_bytes(),before)
            paid.assert_not_awaited()
            saved=read(self.root/"state.json")
            asyncio.run(loop.loop(self.root,saved,1))
            self.assertEqual(self.model.await_args_list[0].args,self.model.await_args_list[2].args)
            self.assertEqual(sum(x.get("content")=="试试这个光线" for x in saved["items"]),1)
            self.assertIn("我建议柔光",str(saved["items"]))
            paid.assert_awaited_once()

    def test_consultation_preserves_version_then_edit_resumes(self):
        self.s.update(status="review",versions=[dict(id=1)],current_version=1,answer="这是第一版")
        loop.write(self.root/"state.json",self.s)
        self.model.side_effect=[message("为了节奏"),message("可以调整")]
        self.send("为什么开场这么短？").assert_not_awaited()
        self.send("你觉得有必要改吗").assert_not_awaited()
        saved=read(self.root/"state.json")
        self.assertEqual((saved["status"],saved["versions"],saved["turn"]),("review",[dict(id=1)],11))
        resume=self.send("开头换成近景")
        revised=resume.await_args.args[1]
        self.assertEqual([i["content"] for i in revised["items"][1:]],
            ["这是第一版","为什么开场这么短？","为了节奏","你觉得有必要改吗","可以调整","开头换成近景"])
        self.assertEqual(revised["revision"]["base"],1)

    def test_consultation_preserves_answer_wait(self):
        self.s.update(status="answered",video_question=True,answer="等待你确认")
        loop.write(self.root/"state.json",self.s)
        self.model.return_value=message("需要确认时长")
        self.send("你为什么问这个？").assert_not_awaited()
        saved=read(self.root/"state.json")
        self.assertTrue(saved["video_question"])
        self.assertEqual(saved["status"],"answered")
        revised=self.send("可以，还是15秒").await_args.args[1]
        self.assertNotIn("video_question",revised)
        self.assertEqual([i["content"] for i in revised["items"][1:]],
            ["等待你确认","你为什么问这个？","需要确认时长","可以，还是15秒"])

    def test_explicit_changes_do_not_become_questions(self):
        for text in ["帮我改一下好吗","能不能帮我换个镜头？","为什么不拍近景？请改成近景","先做分镜，暂不生成视频",
                     "你觉得哪个好就选哪个","你来决定"]:
            self.assertFalse(loop.video_agent.consultation(text),text)
        for text in ["我想知道你为什么要这样做？","你觉得直接做15秒好吗","所以你建议先出分镜是吗","生成视频了吗？",
                     "先生成分镜是吗？","这三段分别用了哪几张图","只讨论，换个构图会更合适吗？"]:
            self.assertTrue(loop.video_agent.consultation(text),text)

    def test_discuss_options_before_choosing(self):
        look=dict(topic="创意方向",question="怎么开场？",options=[dict(title="近景"),dict(title="远景")])
        self.s.update(status="choosing",look=look)
        loop.write(self.root/"state.json",self.s)
        self.model.return_value=message("近景能更早看到表情。")
        self.send("A 和 B 有什么区别？").assert_not_awaited()
        saved=read(self.root/"state.json")
        self.assertEqual((saved["status"],saved["look"]),("choosing",look))
        self.assertEqual(saved["items"][-1]["content"],"近景能更早看到表情。")
        updated=self.send("B").await_args.args[1]
        self.assertNotIn("chat_anchor",updated)
        self.assertEqual(updated["project_choices"]["创意方向"]["pick"],2)

    def test_question_kept_without_new_delivery_and_answer_resumes_production(self):
        question = ("已完成分镜和试帧。进入视频制作前，请确认本项目是否已获演员肖像用于 AI 视频预演的授权；"
                    "如还没有，可以先用不具名替身测试脚步和亮灯节奏。")
        self.model.side_effect = [message(question)]
        asyncio.run(loop.loop(self.root, self.s, 0))
        saved = read(self.root / "state.json")
        self.assertEqual((saved["turn"], saved["status"], saved["answer"]), (12, "answered", question))
        self.assertEqual(saved["renders"], self.s["renders"])
        self.assertNotIn("video_reminder", saved)
        self.assertNotIn("versions", saved)
        self.assertFalse((self.root / "交付.md").exists())
        asyncio.run(loop.loop(self.root, saved, 0))
        self.model.assert_awaited_once()

        reply = "先准备其他独立片段的参数"
        resume = AsyncMock()
        with patch.object(sys, "argv", ["loop.py", "--run", self.root.name, "--reply", reply]):
            loop.main(resume)
        state = resume.await_args.args[1]
        self.assertEqual(state["items"][-2:], [dict(role="assistant", content=question),
                                              dict(role="user", content=reply)])
        self.assertEqual(state["status"], "active")
        self.assertNotIn("video_question", state)
        self.assertNotIn("video_gap", state)
        self.assertNotIn("_video_auth", state)
        self.assertEqual(loop.guidance.build(state)[1]["phase"], "在线制作")

    def test_explicit_request_does_not_replace_prior_version(self):
        self.s.update(versions=[dict(id=1)], current_version=1)
        self.model.side_effect = [message("**等待你确认**\n要保留现场收音吗？")]
        asyncio.run(loop.loop(self.root, self.s, 0))
        self.model.assert_awaited_once()
        self.assertEqual(self.s["status"], "answered")
        self.assertEqual(self.s["versions"], [dict(id=1)])

    def test_restoring_an_independent_draft_does_not_answer_the_question(self):
        args = dict(mode="text", prompt="球落地", reason="检验弹跳", seconds=4, beats=[],
                    ratio="16:9", resolution="720p", model="doubao-seedance-2.5", images=[], videos=[])
        call = dict(type="function_call", name="render_video", call_id="ball", arguments=json.dumps(args))
        plan = loop.video_agent.approval(self.root, self.s, [call])["plans"][0]
        loop.video_agent.park(self.s, 9, 0, call, plan)
        self.model.side_effect = [message("等待你确认\n角色用哪版？")]
        asyncio.run(loop.loop(self.root, self.s, 0))
        video_draft.apply(self.root, self.s, dict(action="restore_video", draftId="9-0"))
        self.s["_video_defer"] = self.s["pending_video"]["token"]
        asyncio.run(loop.loop(self.root, self.s, 0))
        self.assertNotIn("pending_video", self.s)
        self.assertEqual(len(self.s["deferred_videos"]), 1)
        self.assertEqual(self.s["status"], "answered")
        self.assertIn("角色用哪版", self.s["answer"])
        self.model.assert_awaited_once()

    def test_unfinished_work_still_gets_one_reminder(self):
        self.model.side_effect = [message("片名《还等什么？》的关键试帧已完成。视频提交前会展示参数供你确认。"),
                                  message("等待你确认\n授权文件需要重新提供。")]
        asyncio.run(loop.loop(self.root, self.s, 0))
        self.assertEqual(self.model.await_count, 2)
        self.assertIn("还没有剪出动态成片", self.model.await_args.args[2]["instructions"])
        self.assertEqual(self.s["status"], "answered")
        self.assertIn("授权文件", self.s["answer"])

    def test_refusal_is_not_retried(self):
        self.model.side_effect = [[dict(type="message", content=[dict(type="refusal", refusal="无法继续")])]]
        asyncio.run(loop.loop(self.root, self.s, 0))
        self.model.assert_awaited_once()
        self.assertIn("无法继续", self.s["answer"])
