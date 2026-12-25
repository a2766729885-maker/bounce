"""Edit local video proposals only. No inference, credentials or provider submission."""
import base64
import binascii
import json
import re
import subprocess
import sys
import uuid
from contextlib import ExitStack
from dataclasses import asdict

import loop
import board
import imageio_ffmpeg
import video_agent
import video_inputs
import video_models
from api import read, write
from project import folder, src, Image, PICTURES, VIDEO


UPLOAD_LIMIT = 12 * 1024**2
FORMATS = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
    "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
}
LOCAL = re.compile(r"local:(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})",re.I)


def verify_media(path, mime, raw):
    if mime.startswith("image/"):
        try:
            with Image.open(path,formats=["JPEG","PNG","WEBP"]) as im:
                if Image.MIME.get(im.format)!=mime or im.width*im.height>Image.MAX_IMAGE_PIXELS:
                    raise ValueError("请检查图片格式和尺寸，每张图片上限 3600 万像素。")
                im.load()
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError("图片无法读取，请选择有效的 PNG、JPEG 或 WebP。") from exc
    else:
        # Parse only the advertised container and require a decodable video
        # frame. In particular an audio track with cover art is not a video.
        if mime=="video/webm":
            valid=raw.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in raw[:128]
        else:
            valid=raw[4:8] in (b"ftyp",b"moov",b"wide",b"mdat",b"free")
        if not valid:
            raise ValueError("文件内容与视频格式不符。")
        try:
            proc=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error","-xerror",
                "-protocol_whitelist","file","-format_whitelist","mov,matroska,webm",
                "-max_pixels","36000000","-threads","2","-i",str(path),
                "-map","0:V:0","-frames:v","1","-an","-f","framecrc","-"],
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                timeout=5,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("视频读取超时或解码器不可用，请换一份素材。") from exc
        if proc.returncode or not any(line.startswith(b"0,") for line in proc.stdout.splitlines()):
            raise ValueError("视频无法解码，请选择包含画面的视频。")


def import_files(root, edit, allowed, cleanup):
    """Resolve client-local IDs, never accept client file paths as destinations."""
    imports=edit.get("imports",[])
    if not isinstance(imports,list):
        raise ValueError("请重新选择待导入的素材。")
    requested=set(edit["images"]+edit["videos"])
    unknown=requested-allowed
    if len(unknown)!=len(imports) or any(not LOCAL.fullmatch(key) for key in unknown):
        raise ValueError("请从当前项目选择素材，或重新添加本机文件。")
    names={}
    total=0
    for item in imports:
        if not isinstance(item,dict) or not isinstance(item.get("file"),str) or not isinstance(item.get("data"),str):
            raise ValueError("请重新选择待导入的素材。")
        key=item["file"]
        if key not in unknown or key in names:
            raise ValueError("请检查新增素材与当前片段是否对应。")
        header,_,encoded=item["data"].partition(",")
        mime=header.removeprefix("data:").removesuffix(";base64")
        if mime not in FORMATS or header!="data:"+mime+";base64" or not encoded:
            raise ValueError("仅支持 PNG、JPEG、WebP、MP4、WebM 和 MOV。")
        if (key in edit["images"])!=mime.startswith("image/") or (key in edit["videos"])!=mime.startswith("video/"):
            raise ValueError("参考图和参考视频的类型不匹配。")
        if len(encoded)>((UPLOAD_LIMIT-total+2)//3)*4:
            raise ValueError("本次新增素材合计请控制在 12 MB 以内。")
        try:
            raw=base64.b64decode(encoded,validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("文件内容损坏，请重新选择。") from exc
        total+=len(raw)
        if total>UPLOAD_LIMIT:
            raise ValueError("本次新增素材合计请控制在 12 MB 以内。")
        path=folder(root,"assets")/("draft-"+uuid.uuid4().hex+FORMATS[mime])
        with path.open("xb") as stream:
            cleanup.callback(path.unlink,missing_ok=True)
            stream.write(raw)
        verify_media(path,mime,raw)
        names[key]="assets/"+path.name
    return names


def catalog(root, s):
    current=(board.active_boards(s) or [{}])[-1]
    sources={r["file"]:r["id"] for r in s.get("renders",[])}
    for r in s.get("video_clips",[]):
        sources[r["file"]]="本地三维素材" if r.get("local") else "视频素材"
    for c in current.get("cards",[]):
        if c.get("file"):
            sources.setdefault(c["file"],(c.get("role") or "制作")+"参考")
    for name in s["ref"].get("assets",[]):
        sources.setdefault(name,"用户素材")
    for name in s.get("draft_sources",[]):
        sources.setdefault(name,"项目素材")
    for plan in s.get("pending_video",{}).get("plans",[]):
        for item in plan["inputs"]:
            sources.setdefault(item["file"],"项目素材")
    files=[]
    for name,label in sources.items():
        try:
            path=src(root,name,PICTURES|VIDEO)
        except (ValueError,OSError):
            continue
        files.append(dict(file=name,label=label,kind="image" if path.suffix.lower() in PICTURES else "video"))
    return dict(files=files,advice=video_inputs.advice(s,files),uploadLimitBytes=UPLOAD_LIMIT,
                models={n:dict(**asdict(m),audio=n.startswith("doubao-"))
                   for n,m in video_models.MODELS.items() if n in s["video"]["models"]},
                beats=[dict(number=i,start=b["start_s"],end=b["until_s"])
                       for i,b in enumerate(current.get("film_beats",[]),1)])


def apply(root,s,payload,*,state_path=None):
    """Commit new media only with the draft. Roll them back on stale state or errors."""
    if state_path is not None and str(state_path.stat().st_mtime_ns)!=payload.get("stamp"):
        raise ValueError("项目已更新，请刷新后再试")
    with ExitStack() as cleanup:
        staged=dict(s)
        if "deferred_videos" in s:
            staged["deferred_videos"]=list(s["deferred_videos"])
        _apply(root,staged,payload,cleanup)
        if state_path is not None:
            if str(state_path.stat().st_mtime_ns)!=payload["stamp"]:
                raise ValueError("项目已更新，请刷新后再试")
            write(state_path,staged)
        cleanup.pop_all()
        s.update(staged)


def _apply(root,s,payload,cleanup):
    action=payload["action"]
    batch=s.get("pending_video")
    turn=s["turn"]+1
    if ((root/"pending.json").exists() or video_agent.existing(root,turn)
            or any(root.glob(f"tool-{turn:02}-*.json")) or s.get("status")=="choosing"):
        raise ValueError("本轮还有其他任务或已有提交记录，请刷新查看。")
    if batch and (batch["turn"]!=turn or batch["token"]!=payload.get("videoToken")):
        raise ValueError("视频草稿已变化，请刷新后再试")
    if not batch and (action!="restore_video" or (root/f"turn-{turn:02}.json").exists()):
        raise ValueError("这份草稿已更新，请刷新")
    calls=loop.decode(video_agent.pending_output(root,batch))[0] if batch else []
    skipped=set((batch or {}).get("deferred",[]))
    if action=="restore_video":
        row=next((d for d in video_agent.current_drafts(s) if d["id"]==payload["draftId"]),None)
        if not row:
            raise ValueError("这段草稿已恢复或分镜已更新")
        calls.append(dict(row["call"],call_id="call_"+uuid.uuid4().hex))
        s["deferred_videos"].remove(row)
    else:
        i=payload["clip"]
        if type(i)!=int or not 0<=i<len(calls):
            raise ValueError("请选择有效片段")
        if action=="hold_video":
            skipped.symmetric_difference_update({i})
        elif action=="edit_video":
            if i in skipped:
                raise ValueError("请先将暂缓的片段重新加入本批。")
            edit=payload["edit"]
            spec=catalog(root,s)
            allowed={item["file"] for item in spec["files"]}
            a=json.loads(calls[i]["arguments"])
            for k in ("prompt","model","mode","seconds","resolution","ratio","images","videos","beats"):
                a[k]=edit[k]
            if "reason" in edit:
                a["reason"]=edit["reason"]
            if not all(isinstance(a[k],str) for k in ("prompt","model","mode","resolution","ratio","reason")):
                raise ValueError("视频参数格式不正确")
            if not all(isinstance(a[k],list) and all(isinstance(f,str) for f in a[k]) for k in ("images","videos")):
                raise ValueError("请从当前项目的可用素材中选择")
            if edit.get("audio") is not None:
                a["generate_audio"]=edit["audio"]
            elif "audio" in edit or not a["model"].startswith("doubao-"):
                a.pop("generate_audio",None)
            if (not isinstance(a["beats"],list) or any(type(n)!=int for n in a["beats"])
                    or a["beats"]!=sorted(set(a["beats"]))):
                raise ValueError("成片段号需按时间顺序选择")
            video_models.check(a,s["video"]["models"])
            imported=import_files(root,edit,allowed,cleanup)
            for field in ("images","videos"):
                a[field]=[imported.get(f,f) for f in a[field]]
            # Replacing a named substitute or changing the prompt invalidates its explanation.
            old=batch["plans"][i]
            original=[x["file"] for x in old["inputs"]]
            old_images=[x["file"] for x in old["inputs"] if x["mime"].startswith("image/")]
            if old["prompt"]==a["prompt"] and (old_images!=a["images"] or old["mode"]!=a["mode"]):
                a["prompt"]=video_inputs.update_captions(a["prompt"],old_images,
                    a["images"] if a["mode"]=="reference" else [])
            if a.get("omissions") and (any(a[k]!=old[k] for k in ("beats","prompt","mode"))
                    or (a["images"]+a["videos"])[:len(original)]!=original):
                a["omissions"]=[]
            calls[i]=dict(calls[i],arguments=json.dumps(a,ensure_ascii=False))
            s["draft_sources"]=list(dict.fromkeys([*s.get("draft_sources",[]),*original,*imported.values()]))
        else:
            raise ValueError("不支持此操作")
    fresh=video_agent.approval(root,s,calls,deferred=sorted(skipped),edited=True)
    s.update(pending_video=fresh,status="active",
             video_notice="已更新本地草稿，未提交。请核对当前素材、时长和提示词。")


def main():
    key=sys.argv[1]
    if not re.fullmatch("[a-f0-9]{32}",key):
        raise ValueError("无效项目")
    root=loop.ROOT/"runs"/key
    path=root/"state.json"
    if path.resolve()!=path or path.stat().st_nlink!=1:
        raise ValueError("项目不可用")
    payload=json.load(sys.stdin)
    s=read(path)
    if payload["action"]=="video_options":
        if payload.get("videoToken")!=s["pending_video"]["token"]:
            raise ValueError("草稿已更新，请刷新")
        return catalog(root,s)
    apply(root,s,payload,state_path=path)
    return {"id":key}


if __name__=="__main__":
    try:
        value=main()
    except ValueError as exc:
        value={"error":str(exc)[:180]}
    except (TypeError,KeyError,IndexError,OSError,AttributeError):
        value={"error":"无法保存本次修改，请核对素材和草稿。"}
    print(json.dumps(value,ensure_ascii=False))
