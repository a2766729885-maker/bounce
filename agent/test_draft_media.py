"""Video draft edits remain local and atomic, including newly chosen media."""
import base64
import copy
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import uuid

import loop
import imageio_ffmpeg
import video88
import video_agent
import video_draft
import video_inputs
import video_models
from api import read, write
from project import Image
from test_video import action, MINI


def image(fmt="PNG"):
    buf=io.BytesIO()
    Image.new("RGB",(128,72),"orange").save(buf,fmt)
    return buf.getvalue()


def item(mime, data):
    return dict(file="local:"+str(uuid.uuid4()),data="data:"+mime+";base64,"+
                base64.b64encode(data).decode("ascii"))


class DraftMedia(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for key in ("generate","material","client"):
            self.enterContext(patch.object(video88,key,side_effect=AssertionError("network")))
        self.state=dict(items=[dict(role="user",content="4s TVC")],
            ref=dict(draft_only=True),used=1,turn=0,status="active",urls=[],
            video=dict(models=[MINI],required=True))
        (self.root/"image-01.png").write_bytes(image())
        self.calls=[action(generate_audio=False),dict(action(mode="text",images=[]),call_id="other")]
        self.state["pending_video"]=video_agent.approval(self.root,self.state,self.calls,edited=True)
        self.original=copy.deepcopy(self.state["pending_video"])
        self.path=self.root/"state.json"
        write(self.path,self.state)

    def edit(self, *imports, **changes):
        a=json.loads(self.calls[0]["arguments"])
        a.update(mode="reference",images=[i["file"] for i in imports],imports=list(imports))
        a.update(changes)
        return dict(action="edit_video",clip=0,edit=a,stamp=str(self.path.stat().st_mtime_ns),
                    videoToken=self.state["pending_video"]["token"])

    def test_user_files_prompt_and_settings_are_exact_and_require_approval(self):
        png,jpeg,webp=[item("image/"+fmt.lower(),image(fmt)) for fmt in ("PNG","JPEG","WEBP")]
        jpeg["file"]="local:"+uuid.uuid4().hex
        text="  Take 02\n  按我写的提示词保留："+video_inputs._captions([(1,"场景")])
        payload=self.edit(png,jpeg,webp,images=[webp["file"],jpeg["file"],png["file"]],
                          prompt=text,reason="练习镜头衔接",seconds=7,ratio="9:16",resolution="720p")
        video_draft.apply(self.root,self.state,payload,state_path=self.path)
        updated=self.state["pending_video"]
        plan=updated["plans"][0]
        self.assertNotEqual(self.original["token"],updated["token"])
        self.assertEqual(self.original["plans"][1],updated["plans"][1])
        self.assertEqual(plan["prompt"],text)
        self.assertEqual(plan["reason"],"练习镜头衔接")
        self.assertFalse(plan["generate_audio"])
        self.assertEqual([i["mime"] for i in plan["inputs"]],["image/webp","image/jpeg","image/png"])
        files=[i["file"] for i in plan["inputs"]]
        self.assertEqual(video_models.payload(plan,files)["images"],files)
        self.assertEqual(video_models.payload(plan,files)["duration"],7)
        self.assertEqual(video_agent.approval(self.root,self.state,updated["calls"],edited=True),updated)
        self.assertEqual(read(self.path),self.state)
        self.assertNotIn(";base64,",self.path.read_text("utf8"))
        self.assertNotIn("local:",self.path.read_text("utf8"))
        self.assertEqual((self.root/files[0]).read_bytes(),base64.b64decode(webp["data"].split(",")[1]))
        with self.assertRaisesRegex(ValueError,"已变化"):
            video_draft.apply(self.root,self.state,payload)
        self.assertEqual(len(list((self.root/"assets").iterdir())),3)
        # Originals and replaced inputs remain selectable, without another import.
        video_draft.apply(self.root,self.state,self.edit(images=["image-01.png"],mode="first"))
        spec=video_draft.catalog(self.root,self.state)
        self.assertSetEqual({x["file"] for x in spec["files"]},set([*files,"image-01.png"]))
        self.assertEqual(spec["uploadLimitBytes"],12*1024**2)
        self.assertFalse(video_agent.existing(self.root,1))

    def test_video_containers_and_order(self):
        movies=[]
        for ext,mime,codec in [("mp4","mp4","libx264"),("mov","quicktime","libx264"),("webm","webm","libvpx-vp9")]:
            path=self.root/("source."+ext)
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-v","error","-f","lavfi",
                "-i","color=c=orange:s=128x72:r=8:d=1","-c:v",codec,str(path)],check=True)
            movies.append(item("video/"+mime,path.read_bytes()))
        payload=self.edit(*movies,images=[],videos=[m["file"] for m in reversed(movies)])
        video_draft.apply(self.root,self.state,payload)
        plan=self.state["pending_video"]["plans"][0]
        self.assertEqual([i["mime"] for i in plan["inputs"]],["video/webm","video/quicktime","video/mp4"])
        self.assertEqual(video_models.payload(plan,["a","b","c"])["videos"],["a","b","c"])

    def test_invalid_or_stale_edits_leave_nothing_behind(self):
        ok=item("image/png",image())
        bad=item("video/mp4",b"\0\0\0\x0cftypjunk")
        attempts=[self.edit(ok,item("image/jpeg",image())),self.edit(item("text/html",b"bad")),
            self.edit(dict(ok,file="local:../../bad")),self.edit(ok,ok),
            self.edit(ok,images=["image-01.png"]),self.edit(ok,beats=[77]),
            self.edit(ok,bad,images=[ok["file"]],videos=[bad["file"]]),
            self.edit(ok,images=[],videos=[ok["file"]]),self.edit(ok,reason=""),
            dict(self.edit(ok),stamp="stale"),self.edit(dict(ok,data=ok["data"]+"?"))]
        for payload in attempts:
            with self.subTest(why=payload["edit"]["images"]),self.assertRaises(ValueError):
                video_draft.apply(self.root,self.state,payload,state_path=self.path)
            self.assertEqual(self.state,read(self.path))
            self.assertEqual(list((self.root/"assets").glob("*")),[])
        with patch.object(video_draft,"UPLOAD_LIMIT",len(image())),self.assertRaisesRegex(ValueError,"12 MB"):
            video_draft.apply(self.root,self.state,self.edit(ok,item("image/png",image())))
        with patch.object(video_draft,"write",side_effect=OSError("full")),self.assertRaises(OSError):
            video_draft.apply(self.root,self.state,self.edit(ok),state_path=self.path)
        self.assertEqual(self.state,read(self.path))
        self.assertEqual(list((self.root/"assets").glob("*")),[])
