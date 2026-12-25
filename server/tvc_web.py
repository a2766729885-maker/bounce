"""Local web adapter. Each version has its own process, jobs and project directory."""
import asyncio
import base64
from functools import cache
import hashlib
import importlib.util
import json
import os
import time
from pathlib import Path
import re
import subprocess
import tempfile
import sys
import threading
import uuid

from starlette.responses import JSONResponse, FileResponse, Response
from starlette.routing import Route
from agent.backend.src.react_agent.vision import image_type
from .tvc_progress import timeline, fresh_picture
from .tvc_conversation import conversation

BACK = Path(__file__).resolve().parent
HOME = BACK.parent
APP = HOME / "agent"
PORT = OPEN_PORT = 2043
POOL_PORTS = CHOICE_PORTS = PLAN_PORTS = VIDEO_PORTS = REFERENCE_PORTS = (PORT,)
DIRECTOR_APPS = {PORT: "agent"}
PY = Path(sys.executable)
HISTORY = {}
ORIGINS = {"http://127.0.0.1:3040", "http://localhost:3040"}
LOCK = threading.RLock()
JOBS = {}
PRIVATE = {"Cache-Control":"private, no-store", "X-Content-Type-Options":"nosniff"}
IMAGE_SUFFIXES = {"data:image/png;base64": ".png", "data:image/jpeg;base64": ".jpg",
                  "data:image/webp;base64": ".webp"}
AUDIO_SUFFIXES = {"data:audio/wav;base64": ".wav", "data:audio/mpeg;base64": ".mp3",
                  "data:audio/mp4;base64": ".m4a"}


def read(p):
    return json.loads(p.read_text("utf-8-sig"))


@cache
def _person_material(port):
    """Share each edition's hold detector with its runner without changing the web import path."""
    path = HOME / DIRECTOR_APPS[port] / "person_material.py"
    spec = importlib.util.spec_from_file_location("person_material", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def project_state(root):
    """Expose old unfinished proposals as resumable without editing their saved versions."""
    state = read(root / "state.json")
    if (PORT in DIRECTOR_APPS and state["status"] in ("review", "answered")
            and not state.get("pending_video") and not (root / "pending.json").exists()):
        gap = _person_material(PORT).waiting(state)
        if gap:
            state.update(status="answered", material_gap=gap)
    return state


def root_for(key):
    if key in HISTORY:
        return HISTORY[key]
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("无效项目")
    root = APP/"runs"/key
    if root.resolve() != root or root.is_symlink():
        raise ValueError("项目路径不可用")
    return root


def path_for(root, name, *, video_input=False):
    if not isinstance(name, str) or "\\" in name or ":" in name:
        return None
    parts = name.split("/")
    if len(parts) == 1:
        if not re.fullmatch(r"image-\d+\.png|逐镜素材交接\.md|交付\.md|审稿记录\.md", name):
            return None
    elif len(parts) != 2 or parts[0] not in ("assets", "output") or not parts[1] or parts[1].startswith("."):
        return None
    f = root / name
    suffixes={".png",".jpg",".jpeg",".webp",".mp4"}
    suffixes.update({".mov",".m4v",".webm"} if video_input else {".md"})
    if (f.suffix.lower() not in suffixes
            or not f.is_file() or f.resolve() != f or f.stat().st_nlink != 1):
        return None
    return f


def waiting_docs(root, state):
    """Keep scripts accessible when an actor hold precedes version creation."""
    if (PORT not in DIRECTOR_APPS or state["status"] != "answered"
            or (state.get("material_gap") or {}).get("kind") != "person"):
        return []
    folder = root / "output"
    if not folder.is_dir() or folder.resolve() != folder:
        return []
    existing = {name for version in state.get("versions", []) for name in version["files"]}
    names = ("output/" + path.name for path in folder.glob("*.md"))
    return sorted(name for name in names if name not in existing and path_for(root, name))


def pending(root, state):
    path = root/"pending.json"
    if not path.exists():
        return []
    slots = state.get("pending_slots")
    return [json.loads(x["arguments"]) for i,x in enumerate(read(path),1)
            if x["name"]=="render_image" and (slots is None or i in slots)]


def title(s):
    if s.get("example"):
        return "Nike · 下一盏"
    return (s.get("plan",{}).get("title") or s["items"][0]["content"].splitlines()[0])[:48]


def projects():
    data=[]
    for p in sorted((APP/"runs").glob("*/state.json"),key=lambda f:f.stat().st_mtime, reverse=True):
        try:
            if root_for(p.parent.name) != p.parent:
                continue
            s=project_state(p.parent)
            if s.get("example") and not s["turn"] and len(s["versions"]) == 1 and not s.get("change") and not s.get("approvals"):
                continue
            data.append(dict(id=p.parent.name,title=title(s),status=s["status"]))
        except (OSError, ValueError, KeyError, IndexError):
            continue
    return data


def state_stamp(root):
    return str((root/"state.json").stat().st_mtime_ns)


def turn_recovery(root, state):
    """Only a pending chat turn may be replaced. Never retire tools, images or approvals."""
    if PORT not in REFERENCE_PORTS or state["status"] != "active" or (root/"pending.json").exists():
        return None
    turn = state["turn"] + 1
    path = root / f"turn-{turn:02}.json"
    if not path.is_file() or path.is_symlink() or path.resolve() != path:
        return None
    raw = path.read_bytes()
    info = json.loads(raw)
    if "output" in info or info.get("interrupted"):
        return None
    if info.get("status") in ("failed", "cancelled", "canceled", "incomplete", "expired"):
        reason = "failed"
    elif info.get("lookup_http") in (404, 410):
        reason = "unavailable"
    elif info.get("task"):
        # A valid response ID must be polled. A timeout does not make it safe to resubmit.
        return dict(turn=turn, reason="poll")
    elif info.get("not_sent"):
        reason = "offline"
    elif info.get("http") in (400, 401, 403, 404, 413, 422, 429):
        reason = "rejected"
    else:
        reason = "unknown"
    token = hashlib.sha256(raw).hexdigest()
    return dict(turn=turn, reason=reason, token=token, http=info.get("http"))


def retire_turn(root, payload):
    # The state stamp can stay the same between consecutive failed attempts.
    # Bind the user's confirmation to THIS exact receipt, even across tabs.
    if state_stamp(root) != payload.get("stamp"):
        raise ValueError("项目已更新，请刷新后再试。")
    recovery = turn_recovery(root, read(root/"state.json"))
    if not recovery or not recovery.get("token") or payload.get("retryToken") != recovery["token"]:
        raise ValueError("请求记录已更新，请刷新后再试。")
    path = root / f"turn-{recovery['turn']:02}.json"
    archive = root / "attempts"
    archive.mkdir(exist_ok=True)
    target = archive / f"{path.stem}-{recovery['token']}.json"
    if target.resolve().parent != archive or target.exists():
        raise ValueError("无法安全保存上一次请求记录。")
    path.rename(target)


def local_draft(key,payload):
    """Use this edition's own input checks without starting the model or a worker."""
    if PORT not in VIDEO_PORTS or not (APP/"video_draft.py").is_file() or key in HISTORY:
        raise ValueError("当前版本不支持编辑视频")
    root=root_for(key)
    if payload["action"]!="video_options" and payload.get("stamp")!=state_stamp(root):
        raise ValueError("项目已更新，请刷新后再试")
    try:
        proc=subprocess.run([str(PY),"-B","-X","utf8","video_draft.py",key],cwd=APP,
                            input=json.dumps(payload),capture_output=True,encoding="utf8",timeout=20,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        result=json.loads(proc.stdout)
    except (ValueError,subprocess.TimeoutExpired,OSError) as exc:
        raise ValueError("本地草稿暂时不可用，请刷新后重试") from exc
    if result.get("error"):
        raise ValueError(result["error"])
    return result


def crop_sources(state):
    """Attribute a crop only to its successful tool receipt, never a failed attempt."""
    sources = {}
    pending_calls = {}
    for item in state.get("items", []):
        if not isinstance(item, dict):
            continue
        key = item.get("call_id")
        if not isinstance(key, str) or not key:
            continue
        if item.get("name") == "mcp__studio__crop_image":
            pending_calls[key] = item.get("arguments")
        elif item.get("type") == "function_call_output" and key in pending_calls:
            try:
                args = json.loads(pending_calls.pop(key))
                result = json.loads(item.get("output"))
            except (TypeError, ValueError):
                continue
            if not isinstance(args, dict) or not isinstance(result, dict) or result.get("error"):
                continue
            src, out = args.get("file"), result.get("file")
            if isinstance(src, str) and src and isinstance(out, str) and out.startswith("output/"):
                sources[out] = src
    return sources


def video_batch(root,state):
    batch=state.get("pending_video")
    if not batch:
        return None
    sent=any(root.glob(f"v{batch['turn']:02}-*.json"))
    plans=[]
    cropped=crop_sources(state)
    for i,p in enumerate(batch["plans"]):
        row={k:p[k] for k in ("model","prompt","reason","mode","seconds","resolution","ratio","upload")}
        row["files"]=[x["file"] for x in p["inputs"]]
        row["timeline"]=p.get("timeline",[])
        row["audio"]=p.get("generate_audio")
        row["deferred"]=i in batch.get("deferred",[])
        row["inputs"]=[]
        counts={"image":0,"video":0}
        for item in p["inputs"]:
            kind="video" if item.get("mime","").startswith("video/") else "image"
            counts[kind]+=1
            if p["mode"] in ("first","pair"):
                label="首帧" if counts[kind]==1 else "尾帧"
            else:
                label=("参考视频 " if kind=="video" else "参考图 ")+str(counts[kind])
            row["inputs"].append(dict(kind=kind,label=label,file=item["file"],source=cropped.get(item["file"])))
        plans.append(row)
    notice=state.get("video_notice")
    if PORT in VIDEO_PORTS:
        from .tvc_decisions import video_warning
        # A crop can exclude the entire subject. Show provenance separately and
        # only attribute a full-frame casting assessment to the actual input.
        files={x["file"] for p in plans if not p["deferred"] for x in p["inputs"]}
        warning=video_warning(state,files)
        if warning:
            notice=" ".join(filter(None,(notice,warning)))
    return dict(token=batch["token"],plans=plans,recover=sent,editable=PORT in VIDEO_PORTS and (APP/"video_draft.py").is_file(),
                interrupted=batch.get("interrupted",False),
                target=state.get("ref",{}).get("target_seconds"), notice=notice)


def preview_video_input(key,token,clip,index):
    """Only the exact local files bound to this draft, never a browser-supplied path."""
    root=root_for(key)
    batch=read(root/"state.json").get("pending_video")
    if not batch or not token or token!=batch["token"] or min(clip,index)<0:
        raise ValueError("本批视频草稿已更新，请刷新")
    item=batch["plans"][clip]["inputs"][index]
    f=path_for(root,item["file"],video_input=True)
    mime=item.get("mime")
    if (not f or mime not in {"image/png","image/jpeg","image/webp","video/mp4","video/webm","video/quicktime"}
            or f.stat().st_size>50*1024*1024):
        raise ValueError("当前素材无法预览")
    with f.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    if digest!=item["digest"]:
        raise ValueError("素材已变化，请更新草稿")
    return FileResponse(f,headers=PRIVATE,media_type=mime)


def snapshot(key):
    root = root_for(key)
    with LOCK:
        job = dict(JOBS.get(key,{}))
    if not job.get("busy"):
        job.pop("autoImages",None)
        job.pop("session",None)
        job.pop("stopping",None)
        job.pop("canStop",None)
    if not (root/"state.json").is_file():
        if job:
            return {"id": key, **job, "versions": [], "options": [], "pending":[]}
        raise ValueError("找不到这个项目")
    stamp=state_stamp(root)
    s=project_state(root)
    if PORT in DIRECTOR_APPS and job.get("observation") == (s.get("person_notice") or {}).get("reason"):
        job.pop("observation",None)
    versions=[]
    for v in s.get("versions",[]):
        edit=(v["project"].get("edits") or [{}])[-1]
        rows=[]
        for slot,f in v["slots"].items():
            if f in v["files"]:
                rows.append(dict(slot=slot, file=f))
        if not rows:
            rows=[dict(slot=str(i+1),file=f) for i,f in enumerate(v["files"])
                  if f.lower().endswith((".png",".jpg",".jpeg",".webp"))]
        change=v.get("change") or {}
        versions.append(dict(id=v["id"],base=v.get("base"),shots=rows,
            movie=edit.get("file") if edit.get("file") in v["files"] else None,
            duration=edit.get("seconds"), still=edit.get("stills_only"),audio=edit.get("audio"),
            dynamic=v.get("dynamic"),gap=v.get("gap"),
            summary=v["answer"],warnings=v.get("warnings",[]),feedback=change.get("feedback"),
            selection=[x["title"] for x in change.get("selection",[])],
            application=change.get("proposal",{}).get("application"),
            docs=[f for f in v["files"] if f.endswith(".md")]))
    c=s.get("change",{})
    proposal=c.get("proposal",{})
    if s["status"]=="choosing" and not c:
        proposal=s.get("look",{})
    options=proposal.get("options",[]) if s["status"]=="choosing" else []
    progress=timeline(root,s,job)
    if PORT in PLAN_PORTS and progress is not None:
        from .tvc_plan import production_plan
        progress["productionPlan"] = production_plan(s)
    recovery=None if job.get("busy") else turn_recovery(root,s)
    if recovery and recovery["reason"] != "poll":
        job["error"] = ""  # The recovery card replaces the generic process error.
    return dict(id=key,title=title(s),stamp=stamp,brief=s["items"][0]["content"].split("\n用户附带")[0][:2000],
        recovery=recovery,
        status=s["status"],turn=s["turn"],used=s.get("used",0),current=s.get("current_version"),
        interruption=s.get("interruption") if s["status"]=="stopped" else None,
        example=s.get("example",False),answer=s.get("answer",""),versions=versions,
        materialGap=s.get("material_gap") if s["status"]=="answered" else None,
        personNotice=s.get("person_notice") if PORT in DIRECTOR_APPS and s["status"] in ("active","choosing") else None,
        question=proposal.get("question"),options=options, diagnosis=c.get("diagnosis"),
        feedback=c.get("feedback"), approved=s.get("accepted_version"),
        pendingVideo=video_batch(root,s),videoIssue=s.get("video_issue"),videoUnavailable=s.get("video_unavailable"),
        deferredVideos=[dict(id=d["id"],label=d["label"],reason=d["plan"]["reason"])
                        for d in s.get("deferred_videos",[])
                        if d["board_turn"]==(s.get("boards") or [{}])[-1].get("turn")
                        and (d["board_turn"] or 0)>=s.get("revised_at",0)],
        pending=[{k:x.get(k) for k in ("asset_id","reason","prompt")} for x in pending(root,s)],
        docs=[x for x in ("逐镜素材交接.md","审稿记录.md","交付.md") if path_for(root,x)] + waiting_docs(root, s),
        progress=progress, **({"conversation": conversation(root, s)} if PORT in DIRECTOR_APPS else {}), **job)


def searches(state):
    for c in [*state.get("feedback_log",[]), state.get("change",{})]:
        picked={x.get("key") for x in c.get("selection",[])}
        for row in c.get("searches", []):
            yield dict(query=row["query"], cards=[
                dict(key=x["key"],url=x["url"],selected=x["key"] in picked)
                for x in row["cards"]
            ])


def render_details(root,state):
    """Use the original receipt when available, including interrupted batches."""
    rows={r["file"]:r for r in state.get("renders",[])}
    if PORT in VIDEO_PORTS:
        for path in sorted(root.glob("image-*.png")):
            if path.name not in rows and fresh_picture(root,path.name):
                rows[path.name]=dict(file=path.name,id=path.stem,turn=None)
    config=root/"config.json"
    model=read(config).get("image") if config.is_file() else None
    for name,r in rows.items():
        row={k:r.get(k) for k in ("turn","shot","id","file","reference_use","beats")}
        f=path_for(root,name)
        receipt={}
        if re.fullmatch(r"image-\d+\.png",name):
            # The request still identifies its inputs if the PNG was moved or removed.
            path=(root/name).with_suffix(".json")
            if path.is_file() and path.resolve()==path:
                receipt=read(path)
        entry=next((x for x in receipt.get("output",[]) if x.get("file")==name),{})
        settings=receipt.get("image_settings",{})
        row.update(prompt=settings.get("prompt",r.get("prompt","")),
                   references=settings.get("references",r.get("references",[])),
                   revised=entry.get("revised_prompt"),model=settings.get("model",model),
                   size=settings.get("size"),quality=settings.get("quality"),
                   format=settings.get("format"),ratio=settings.get("ratio"),
                   recorded="references" in settings and "prompt" in settings,
                   known="references" in settings or "references" in r,available=bool(f))
        if f and f.suffix==".png":
            import math
            import struct
            with f.open("rb") as stream:
                head=stream.read(24)
            if len(head)==24 and head[:8]==b"\x89PNG\r\n\x1a\n":
                w,h=struct.unpack(">II",head[16:])
                n=math.gcd(w,h) or 1
                row["actual"]=f"{w}×{h}"
                row["ratio"]=row["ratio"] or f"{w//n}:{h//n}"
                row["format"]="png"
                if not settings and PORT in VIDEO_PORTS and entry and r.get("prompt"):
                    row["quality"]="medium"
        roles={c.get("file"):c.get("role") for b in state.get("boards",[])
               if b.get("turn")==r.get("board_turn") for c in b.get("cards",[]) if c.get("file")}
        row["labels"]=[roles.get(file) or rows.get(file,{}).get("id") or "项目素材"
                       for file in row["references"]]
        yield row


def provenance(key, state, root):
    cards=[]
    for b in state.get("boards",[]):
        for c in b["cards"]:
            url=""
            source=c["source"]
            if re.fullmatch(r"E\d+-\d+",source):
                path=root/("tool-"+source[1:]+".json")
                try:
                    image=read(path)[0]["images"][c["number"]-1]
                    if image.get("preview")==c["key"]:
                        url=image.get("source","")
                except (OSError,ValueError,IndexError,KeyError,TypeError):
                    pass
            cards.append(dict(key=c["key"],turn=b["turn"],shot=c["shot"],source=source,
                              url=url if url.startswith("https://") else "",adapt=c["adapt"]))
    renders=list(render_details(root,state))
    return dict(id=key,cards=cards,renders=renders,searches=list(searches(state)))


def media(key, name, image_key):
    root=root_for(key)
    s=project_state(root)
    if image_key:
        allowed={c["key"] for b in s.get("boards",[]) for c in b["cards"]}
        allowed.update(c["key"] for c in (s.get("pending_board") or {}).get("cards",[]))
        allowed.update(x["key"] for row in searches(s) for x in row["cards"])
        allowed.update(x.get("key") for x in s.get("look",{}).get("options",[]))
        if PORT in POOL_PORTS:
            for look in [s.get("look", {}), *s.get("pool_history", [])]:
                for opt in look.get("options", []):
                    allowed.add(opt.get("key"))
                    allowed.update(opt.get("frames") or [])
        if s.get("treatment",{}).get("key"):
            allowed.add(s["treatment"]["key"])
        allowed.update(k for row in s.get("studies",[]) for k in
                       s.get("evidence",{}).get(row.get("source",""),{}).get("visuals",[]))
        allowed.update(c["key"] for c in s.get("change",{}).get("proposal",{}).get("options",[]))
        if PORT in CHOICE_PORTS and image_key not in allowed:
            from .tvc_decisions import visual_choices
            allowed.update(opt["key"] for look in visual_choices(s).values() for opt in look["options"])
        if image_key not in allowed or not re.fullmatch("[0-9a-f]{64}",image_key):
            raise ValueError()
        cache=root.parents[1]/"backend/.references"
        f=cache/image_key
        if f.resolve()!=f:
            raise ValueError()
        data=f.read_bytes()
        if hashlib.sha256(data).hexdigest()!=image_key:
            raise ValueError()
        return Response(data,media_type=image_type(data),headers=PRIVATE)
    allowed={"交付.md","逐镜素材交接.md","审稿记录.md"}
    if name.endswith(".md"):
        allowed.update(waiting_docs(root, s))
    for v in s.get("versions",[]):
        allowed.update(v["files"])
    allowed.update(e["file"] for e in s.get("edits",[]) if e["file"].endswith(".mp4"))
    allowed.update(e["file"] for e in s.get("video_clips",[]) if e["file"].endswith(".mp4"))
    if fresh_picture(root,name):
        allowed.add(name)
    for r in s.get("renders",[]):
        allowed.add(r["file"])
        allowed.update(r["references"])
    if PORT in VIDEO_PORTS:
        allowed.update(x for x in s.get("ref",{}).get("assets",[]) if Path(x).suffix.lower()!=".md")
        allowed.update(c["file"] for b in s.get("boards",[]) for c in b["cards"] if c.get("file"))
        allowed.update(s.get("draft_sources",[]))
        if name not in allowed and not name.endswith(".md"):
            allowed.update(f for r in render_details(root,s) for f in r["references"])
    video_input=PORT in DIRECTOR_APPS and Path(name).suffix.lower() in {".mov",".webm",".m4v"}
    f=path_for(root,name,video_input=video_input) if name in allowed else None
    if not f:
        raise ValueError("不可用的文件")
    return FileResponse(f,headers=PRIVATE,media_type="text/plain; charset=utf-8" if f.suffix==".md" else None)


def check_follow_up_images(root, state, files):
    gap = state.get("material_gap") or {}
    person = gap.get("kind") == "person"
    if (state["status"] != "answered" or not gap or (person and PORT not in DIRECTOR_APPS)
            or state.get("pending_video") or (root / "pending.json").exists()):
        raise ValueError("当前没有待补充的图片，请刷新后查看进度。")
    total = 0
    for src in files:
        fmt, sep, encoded = src.partition(",") if isinstance(src, str) else ("", "", "")
        if not sep or fmt not in IMAGE_SUFFIXES:
            raise ValueError("请上传 PNG、JPG 或 WebP " + ("人物照片" if person else "商品图"))
        if person:
            try:
                raw = base64.b64decode(encoded, validate=True)
                if fmt != f"data:{image_type(raw)};base64":
                    raise ValueError()
            except ValueError:
                raise ValueError("人物照片无法读取，请重新选择图片。") from None
            total += len(raw)
    if total > 12 * 1024**2:
        raise ValueError("附件合计请控制在 12 MB 以内")


def check_revision_assets(files):
    """Validate new references before a revision can consume a model turn."""
    size = 0
    for src in files:
        fmt, _, encoded = src.partition(",") if isinstance(src, str) else ("", "", "")
        if fmt not in IMAGE_SUFFIXES and fmt not in AUDIO_SUFFIXES:
            raise ValueError("请补充 PNG、JPG、WebP 参考图或 WAV、MP3、M4A 音频。")
        try:
            raw = base64.b64decode(encoded, validate=True)
            if not raw or (fmt in IMAGE_SUFFIXES and fmt != f"data:{image_type(raw)};base64"):
                raise ValueError()
        except ValueError:
            raise ValueError("附件无法读取，请重新选择文件。") from None
        size += len(raw)
    if size > 12 * 1024**2:
        raise ValueError("附件合计请控制在 12 MB 以内")


def manual_command(key, payload):
    action=payload.get("action")
    msg=payload.get("text","").strip()
    if len(msg)>6000:
        raise ValueError("请将单次输入控制在 6000 字内")
    if action=="demo":
        raise ValueError("请发送需求或添加自己的素材")
    if action=="new" and msg:
        return ["loop.py", "--new-id",key,"--brief="+msg,"--images","0"]
    root=root_for(key)
    stamp=state_stamp(root)
    if stamp!=payload.get("stamp"):
        raise ValueError("项目已更新，请刷新后再试")
    s=project_state(root)
    if files := payload.get("images"):
        if PORT in DIRECTOR_APPS and not s.get("material_gap"):
            if (action != "message" or s["status"] not in ("answered", "review", "accepted", "stopped")
                    or s.get("pending_video") or (root/"pending.json").exists()):
                raise ValueError("请在普通反馈中补充附件。")
            if PORT in POOL_PORTS:
                check_revision_assets(files)
                msg = msg or "请结合我补充的素材调整当前方案，保留其他要求。"
            elif any(not isinstance(f, str) or f.partition(",")[0] not in AUDIO_SUFFIXES for f in files):
                raise ValueError("请在普通反馈中补充 WAV、MP3 或 M4A 后期音频。")
        else:
            check_follow_up_images(root, s, files)
    args=["loop.py","--run",key,"--expected",stamp]
    video=video_batch(root,s)
    if video:
        if video["recover"]:
            if action=="recover_video" and payload.get("videoToken")==video["token"]:
                return args+["--recover-video"]
            raise ValueError("已有视频提交记录，请先查询原任务。")
        if action=="authorize_video" and payload.get("videoToken")==video["token"]:
            return args+["--authorize-video",video["token"]]
        if action=="defer_video" and PORT in VIDEO_PORTS and payload.get("videoToken")==video["token"]:
            return args+["--defer-video",video["token"]]
        if action=="message" and msg:
            return args+["--reply="+msg]
        raise ValueError("请核对最新视频批次，或在下方输入修改意见。")
    batch=pending(root,s)
    if batch:
        if action=="authorize" and type(payload.get("count")) is int and payload["count"]==len(batch):
            return args+["--images",str(s["used"]+len(batch))]
        if action=="message" and msg:
            return args+["--reply="+msg]
        raise ValueError("请确认当前批次，或输入修改意见")
    if s["status"]=="choosing":
        opts=(s["change"]["proposal"] if s.get("change") else s["look"])["options"]
        if action=="choose":
            if "picks" in payload:
                picks = payload["picks"]
                if (PORT not in POOL_PORTS or "pick" in payload or not isinstance(picks, list)
                        or not 1 <= len(picks) <= len(opts)
                        or not all(type(p) is int and 1 <= p <= len(opts) for p in picks)
                        or len(set(picks)) != len(picks)
                        or not all(o.get("kind") == "参考图片" for o in opts)):
                    raise ValueError("仅同组参考图片可以多选，请检查编号")
                return args+["--picks="+",".join(map(str,picks))] + (["--reply="+msg] if msg else [])
            pick=payload.get("pick")
            if type(pick) is not int or not 1<=pick<=len(opts):
                raise ValueError("请选择有效的选项")
            return args+["--pick",str(pick)] + (["--reply="+msg] if msg else [])
        if action=="skip":
            return args+["--reply=都不喜欢，换一组。"+msg]
        if action=="delegate":
            return args+["--delegate"] + (["--reply="+msg] if msg else [])
        if action=="message" and msg:
            return args+["--reply="+msg]
    if s["status"] in ("review","accepted","stalled"):
        v=payload.get("base",s["current_version"])
        if type(v) is not int or not 1<=v<=len(s["versions"]):
            raise ValueError("请选择已有作品")
        args+=["--base",str(v)]
        if action=="like":
            if s.get("versions",[])[v-1].get("gap"):
                raise ValueError("动态成片尚未完成")
            return args+["--approve"]
        if action=="dislike" or (action=="message" and msg):
            return args+["--reply="+(msg or "感觉一般")]
    if s["status"] in ("answered","stopped") and action=="message" and msg:
        if (PORT in POOL_PORTS and not s.get("material_gap") and s.get("versions")
                and payload.get("base") is not None):
            base = payload["base"]
            if type(base) is not int or not 1 <= base <= len(s["versions"]):
                raise ValueError("请选择已有作品")
            args += ["--base", str(base)]
        return args+["--reply="+msg]
    if s["status"]=="active" and action in ("resume","retry_turn"):
        recovery = turn_recovery(root,s)
        if action=="retry_turn":
            if not recovery or not recovery.get("token") or payload.get("retryToken")!=recovery["token"]:
                raise ValueError("请求记录已更新，请刷新后再试。")
        elif recovery and recovery.get("token"):
            raise ValueError("本轮需要确认重新提交，请刷新后查看详情。")
        return args
    raise ValueError("当前操作不适用于这一稿")


def command(key, payload):
    args = manual_command(key, payload)
    count = payload.get("autoImages")
    if count is None:
        return args
    action = payload["action"]
    if action in ("demo","like","authorize_video","recover_video","defer_video") or (count != "unlimited" and not (type(count) is int and 1 <= count <= 999)):
        raise ValueError("请选择自动出图的张数，或选择按需不限")
    used = 0
    if action != "new":
        root = root_for(key)
        state = read(root/"state.json")
        used = state["used"]
        if pending(root,state) and action != "authorize":
            raise ValueError("修改待出图的要求后，请在新方案上授权。")
        if action == "authorize" and count != "unlimited" and count < payload["count"]:
            raise ValueError("请将自动出图张数调至本批数量以上，或关闭自动出图。")
    if "--images" in args:
        i = args.index("--images")
        del args[i:i+2]
    return args + ["--images", "unlimited" if count == "unlimited" else str(used+count)]


def update(key,**values):
    with LOCK:
        JOBS[key].update(values)


def interrupt_file(token):
    return APP/"runs"/(".interrupt-"+token)


def worker(key, args, files):
    stage="正在读取项目"
    failure=("本地示例打开失败，没有请求付费服务。" if args[0]=="-c" else
             "任务中断，请核对请求记录后继续。未自动重试付费请求。")
    token = JOBS[key]["session"]
    signal = interrupt_file(token)
    try:
        if args[0]=="loop.py":
            args[0]=str(BACK/"tvc_runner.py")
        with tempfile.TemporaryDirectory() as tmp:
            for i,x in enumerate(files):
                fmt,raw=x.split(",",1)
                suffix=IMAGE_SUFFIXES.get(fmt)
                if not suffix and PORT in (2026,*REFERENCE_PORTS):
                    suffix={"data:video/mp4;base64":".mp4","data:video/webm;base64":".webm"}.get(fmt)
                if not suffix and PORT in DIRECTOR_APPS:
                    suffix=AUDIO_SUFFIXES.get(fmt)
                if not suffix:
                    raise ValueError()
                f=Path(tmp)/(f"ref-{key[:8]}-{token[:8]}-{i+1}"+suffix)
                f.write_bytes(base64.b64decode(raw,validate=True))
                args.extend(["--asset",str(f)])
            with subprocess.Popen([str(PY),"-B","-X","utf8","-u",*args],cwd=APP,
                    stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                    env={**os.environ,"TVC_AUTO_SESSION":token,"TVC_INTERRUPT":str(signal)},
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), encoding="utf8",errors="replace") as child:
                for line in child.stdout:
                    line=line.strip()
                    if " 视频进度 " in line:
                        stage="视频 · "+line.split(" 视频进度 ",1)[1][:120]
                    elif " 审稿进度 " in line:
                        stage=line.split(" 审稿进度 ",1)[1][:140]
                    elif " 画面观察 " in line:
                        update(key,observation=line.split(" 画面观察 ",1)[1][:180])
                    elif " 参考已返回 " in line:
                        stage="正在看参考图，核对和原稿的差别…"
                    elif "已提交" in line and "image-" in line:
                        stage="已提交授权的图片，正在等待结果…"
                    elif "已收到" in line and "image-" in line:
                        stage="图片已返回，正在核对本批结果…"
                    elif "已提交" in line and "turn-" in line:
                        stage="正在等待模型回复…"
                    elif "等待超时，可按编号恢复" in line:
                        failure="等待返回超时。请继续原任务查询已有请求，不要新建同一个项目。"
                    elif " search_web " in line:
                        stage="正在查找品牌资料与案例…"
                    elif " plan_shots " in line:
                        stage="正在整理逐镜素材…"
                    elif "已注册工具" in line:
                        stage="正在读取需求与素材…"
                    elif "error: 请先配置官方凭据" in line:
                        failure="请先在本机配置官方 API 凭据。"
                    elif "人物照片无法读取" in line:
                        failure="人物照片无法读取，请重新选择 PNG、JPG 或 WebP 图片。"
                    elif "请回复图例编号" in line:
                        failure="请点喜欢的参考图，或告诉我想换一组。"
                    elif PORT in POOL_PORTS and "error: 请核对选项编号" in line:
                        failure="没有这个编号。可以直接点选，也可以在对话框中改写选择。"
                    elif PORT in POOL_PORTS and "error: 请选择有效的参考" in line:
                        failure="请检查参考编号。主参考视频一次选一支，图片可以多选。"
                    elif "输入已变化" in line or "提交状态未知" in line:
                        failure="请求已变化或状态未知，已停止自动提交，请先核对记录。"
                    elif re.search(r"\b(401|403|429)\b",line):
                        failure="接口拒绝了请求，请检查当前账号的权限、额度和频率限制。"
                    update(key,stage=stage)
                failed=child.wait()!=0
        update(key,busy=False,stage="",error=failure if failed else "")
    except (ValueError, OSError,TypeError,AttributeError):
        update(key,busy=False,stage="",error=failure)
    finally:
        signal.unlink(missing_ok=True)
        (root_for(key)/("stop-"+token)).unlink(missing_ok=True)


def start(payload):
    if not isinstance(payload, dict):
        raise ValueError("请求格式有误")
    action=payload.get("action")
    if action == "new" and not os.getenv("OPENAI_OFFICIAL_API_KEY", "").strip():
        raise ValueError("请在项目根目录的 .env 中填写 OPENAI_OFFICIAL_API_KEY 并重启后端。")
    key=uuid.uuid4().hex if action in ("demo","new") else payload.get("id","")
    if key in HISTORY or not re.fullmatch(r"[0-9a-f]{32}",key):
        raise ValueError("项目不可编辑")
    files=payload.get("images",[])
    if not isinstance(files,list) or len(files)>4:
        raise ValueError("每次最多添加 4 份参考")
    with LOCK:
        if action=="stop":
            job=JOBS.get(key,{})
            if not job.get("busy") or not job.get("canStop") or payload.get("session")!=job.get("session"):
                raise ValueError("本次运行已结束或已切换，请刷新进度。")
            if not job.get("stopping"):
                signal=interrupt_file(job["session"])
                signal.parent.mkdir(parents=True,exist_ok=True)
                signal.touch()
                job.update(stopping=True,autoImages=None)
            return {"id":key}
        if action=="manual":
            job=JOBS.get(key,{})
            if not job.get("busy") or not job.get("autoImages") or payload.get("session")!=job.get("session"):
                raise ValueError("这次自动出图已结束，请刷新进度。")
            root=root_for(key)
            if not root.is_dir():
                raise ValueError("正在创建项目，请稍后再试。")
            (root/("stop-"+job["session"])).touch()
            job["autoImages"]=None
            return {"id":key}
        if JOBS.get(key,{}).get("busy"):
            raise ValueError("当前请求仍在处理")
        if files and action!="new" and (PORT not in VIDEO_PORTS or action!="message"):
            raise ValueError("当前步骤不能补充附件")
        if action in ("edit_video","hold_video","restore_video"):
            return local_draft(key,payload)
        args=command(key,payload)
        if action=="retry_turn":
            retire_turn(root_for(key), payload)
        JOBS[key]=dict(busy=True,stage="正在准备…",error="",startedAt=time.time(),
                       canStop=action not in ("like","demo"),
                       session=uuid.uuid4().hex,autoImages=payload.get("autoImages"))
        threading.Thread(target=worker,args=(key,args,files),daemon=True).start()
    return {"id":key}


async def tvc(request):
    host=request.headers.get("host","")
    origin=request.headers.get("origin")
    hosts={f"127.0.0.1:{PORT}",f"localhost:{PORT}"}
    if host not in hosts or origin and origin not in ORIGINS:
        return Response(status_code=403)
    op=request.path_params["op"]
    try:
        if request.method=="POST":
            if op!="action" or origin not in ORIGINS or not request.headers.get("content-type","").startswith("application/json"):
                return Response(status_code=403)
            if int(request.headers.get("content-length","0"))>18000000:
                raise ValueError("附件合计请控制在 12 MB 以内")
            result=await asyncio.to_thread(start, await request.json())
        elif op=="health":
            result = {"service":"tvc-live", "version":"5.4W", "stop":True,
                      "videoApproval":(APP/"video_agent.py").is_file(),
                      "videoPreview":True, "audioUpload":True}
        elif op=="list":
            result=await asyncio.to_thread(projects)
        else:
            q=request.query_params
            key=q.get("id","")
            if op=="state" and key not in HISTORY:
                result=await asyncio.to_thread(snapshot,key)
            elif op=="video-options" and key not in HISTORY:
                result=await asyncio.to_thread(local_draft,key,dict(action="video_options",videoToken=q.get("batch")))
            elif op=="file":
                return await asyncio.to_thread(media,key,q.get("file",""),q.get("ref",""))
            elif op=="video-input" and PORT in REFERENCE_PORTS and key not in HISTORY:
                return await asyncio.to_thread(preview_video_input,key,q.get("batch",""),
                                               int(q.get("clip","-1")),int(q.get("input","-1")))
            elif op=="proof":
                root=root_for(key)
                result=await asyncio.to_thread(lambda:provenance(key,read(root/"state.json"),root))
            elif op=="decisions" and PORT in VIDEO_PORTS and key not in HISTORY:
                from .tvc_decisions import history
                root=root_for(key)
                def read_history():
                    state=read(root/"state.json")
                    return history(root,state,render_details(root,state),include_looks=PORT in CHOICE_PORTS)
                result=await asyncio.to_thread(read_history)
            else:
                return Response(status_code=404)
        return JSONResponse(result,headers=PRIVATE)
    except (ValueError,KeyError,TypeError,OSError,IndexError,AttributeError) as exc:
        msg=str(exc) if type(exc) is ValueError and str(exc) else "资料不可用，请重新打开项目。"
        return JSONResponse({"error":msg},status_code=400,headers=PRIVATE)


tvc_routes=[Route("/tvc/{op}",tvc,methods=["GET","POST"])]
