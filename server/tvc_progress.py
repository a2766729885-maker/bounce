"""Public job progress reconstructed from the CLI's atomic receipts, including old runs."""
import json
import re
import time
from functools import lru_cache

from .tvc_decisions import NAMES, issue_description


@lru_cache(maxsize=384)
def _receipt(path, mtime, size):
    data = json.loads(path.read_text("utf-8-sig"))
    output = data.get("output") or []
    names = [x.get("name", "") for x in output if x.get("type") == "function_call"]
    ids = {x["call_id"]: x.get("name","").removeprefix("mcp__studio__")
           for x in output if x.get("type")=="function_call" and x.get("call_id")}
    slots = []
    purpose = ""
    for x in output:
        if x.get("type")=="function_call" and not purpose:
            try:
                args=json.loads(x["arguments"])
                purpose=next((v[:220] for key in ("reason","question","motion_question","choice","scene")
                              if isinstance(v:=args.get(key),str) and v.strip()),"")
            except (ValueError,TypeError,AttributeError,KeyError):
                pass
        if x.get("name") == "render_image":
            try:
                slots.append(json.loads(x["arguments"]).get("asset_id", "")[:40])
            except (ValueError, TypeError, AttributeError, KeyError):
                pass
    picture = path.with_suffix(".png").name
    return dict(
        start=data["started"], end=data.get("finished"), names=names, slots=slots,
        ids=ids, purpose=purpose,
        sent=bool(data.get("task")),
        saved=data.get("status")=="completed" and any(x.get("file")==picture for x in output),
    )


def receipt(path):
    try:
        info = path.stat()
        if path.is_symlink():
            return None
        return _receipt(path, info.st_mtime_ns, info.st_size)
    except (KeyError, OSError, ValueError, TypeError, AttributeError):
        # The initial exclusive create can still be writing on another thread.
        return None


def fresh_picture(root, name):
    if not re.fullmatch(r"image-[0-9]+\.png", name):
        return False
    return bool((receipt((root/name).with_suffix(".json")) or {}).get("saved"))


def intervals(rows, now):
    total = end = 0
    for r in sorted(rows, key=lambda x:x["start"]):
        until = r["end"] or now
        total += max(0, until - max(end, r["start"]))
        end = max(end, until)
    return total


def durations(turns, images, now, busy, videos=()):
    if not turns:
        return {}
    requests = [*turns, *images, *videos]
    end = now if busy else max((r["end"] or r["start"]) for r in requests)
    span = max(0, end-turns[0]["start"])
    # Count only the first submission per batch. Parallel images share wall time.
    before = {}
    for r in images:
        prior = max((t["end"] for t in turns if t["end"] and t["end"]<=r["start"]), default=None)
        if prior:
            before[prior] = min(before.get(prior, r["start"]), r["start"])
    gap = sum(t-start for start,t in before.items())
    models = intervals(turns, end)
    pictures = intervals(images, end)
    movies = intervals(videos, end)
    return dict(total=round(span), models=round(models), images=round(pictures),
                gap=round(gap), other=round(max(0, span-models-pictures-movies-gap)),
                **({"videos":round(movies)} if videos else {}))


LABELS = {
    "study_reference":"分析参考片的镜头与节奏", "rewatch_film":"复看参考片的关键片段",
    "list_assets":"检查已有素材", "load_skill":"读取创作方法", "inspect_brief":"核对需求",
    "render_video":"准备动态视频素材",
    "develop_reference":"分析主参考，为新画面查找制作素材",
    "find_references":"查找专业作品、分析可用片段与摄影参考", "inspect_work":"查看原片与切点",
    "study_work":"查看作品与镜头", "develop_treatment":"发展导演方案",
    "ask_look":"准备参考图", "ask_choice":"请你选择方案", "check_story":"复核观众能否看懂",
    "recall_evidence":"回看项目依据",
    "choose_direction":"比较创意方向", "assess_decision":"核对创作依据",
    "plan_shots":"编排镜头和时长", "set_reference_board":"选定参考、编排分镜",
    "find_photos":"寻找可用实拍素材", "search_images":"查找参考图",
    "search_web":"搜索品牌资料和案例", "search_videos":"检索视频案例",
    "browse_page":"查看网页画面", "read_page":"阅读资料", "find_in_page":"核对制作资料",
    "check_materials":"检查镜头素材", "compare_frame":"对照画面",
    "record_review":"记录审片结果", "propose_revision":"整理修改方向",
    "edit_timeline":"剪辑预览", "write_document":"整理交付说明",
    "video_view":"回看预览", "inspect_video":"检查视频规格",
    "contact_sheet":"制作分镜总图", "crop_image":"调整构图",
    "compose":"合成画面", "detect_cuts":"检查切点", "video_overview":"抽帧回看",
}


def live_step(root, state, next_turn, renders, job, now):
    started = job.get("startedAt",0)
    stage = job.get("stage","正在准备…")
    if state.get("change") and not state["change"].get("proposal"):
        stage = "正在对照原稿和参考"
    current = next_turn
    if current and not current["end"]:
        started = max(started, current["start"])
        if "单独检查" not in stage:
            stage = "正在等待模型回复" if current["sent"] else "正在提交本轮请求"
    if current and current["end"]:
        started = max(started, current["end"])
        tools = current["names"]
        labels = list(dict.fromkeys(LABELS.get(x.split("__")[-1]) for x in tools))
        stage = "、".join(x for x in labels if x) or ("正在调用工具" if tools else "正在整理本轮结果")
        if "render_image" in tools:
            stage = "正在准备图片 " + "、".join(current["slots"])
        if "render_video" in tools and job.get("stage","").startswith("视频 · "):
            stage=job["stage"]
    active = [r for r in renders if not r["end"]]
    if active:
        started = max(started,min(x["start"] for x in active))
        stage = ("正在等待图片返回" if any(x["sent"] for x in active) else "正在提交图片")
        if current:
            stage += " · " + "、".join(current["slots"])
    elif renders and current and "render_image" in current["names"]:
        stage = "图片已返回，正在核对本批结果"
    return dict(label=stage.rstrip(" ·、"), seconds=max(0,int(now-(started or now))), round=state["turn"]+1,
                purpose=(current or {}).get("purpose",""),waiting=bool(current and not current["end"]))


def last_result(state, previous):
    """Only report results matched to the last committed turn. Keep raw errors out of chat."""
    calls = (previous or {}).get("ids", {})
    if not calls:
        return {}
    results = {}
    for entry in reversed(state.get("items",[])):
        key = entry.get("call_id")
        if key not in calls:
            continue
        if entry.get("type") == "function_call_output":
            try:
                value = json.loads(entry["output"])
                if isinstance(value,dict):
                    results[key] = value
            except (KeyError,TypeError,ValueError):
                continue
        if entry.get("type") == "function_call" and results.get(key,{}).get("error"):
            try:
                args = json.loads(entry.get("arguments","{}"))
            except (TypeError,ValueError):
                args = {}
            name = calls[key]
            reason = issue_description(name,args if isinstance(args,dict) else {},str(results[key]["error"]))
            return dict(issue=reason or NAMES.get(name,"工具调用")+"没有完成，点开这一轮查看原因")
    for key,result in results.items():
        if result.get("error"):
            return dict(issue=NAMES.get(calls[key],"工具调用")+"没有完成，点开这一轮查看原因")
    for key,r in results.items():
        if r.get("deferred") and r.get("not_sent"):
            return dict(summary="已保留视频草稿，没有提交生成")
        if r.get("cancelled"):
            return dict(summary="按你的新意见取消了上一步")
        if calls[key] in ("find_references","develop_reference","rewatch_film") and isinstance(r.get("images"), list):
            count = len(r["images"])
            return dict(summary=f"拿到了 {count} 张参考画面" if count else "这次搜索没有拿到可看的画面")
        if calls[key]=="study_reference" and isinstance(r.get("findings"),list):
            n = len(r["findings"])
            return dict(summary=f"记录了 {n} 条可以借鉴的做法" if n else "这批参考里还没选出可借鉴的做法")
        if calls[key]=="render_image" and r.get("file"):
            return dict(summary="收到了新图片")
        if calls[key]=="record_review" and r.get("review"):
            return dict(summary="刚检查了图片和参考之间的差异")
        if calls[key]=="set_reference_board" and r.get("direction_note"):
            return dict(summary="正在复看第一稿的创作取舍，尚未生成素材")
        if calls[key]=="set_reference_board" and r.get("board"):
            return dict(summary="已排好分镜和时长")
        if calls[key]=="list_assets" and "bytes" in r:
            return dict(summary="查过项目里已有的素材")
        if r.get("file") and calls[key] in ("compose","edit_timeline","render_video"):
            return dict(summary={"compose":"合成好了画面","edit_timeline":"导出了剪辑预览","render_video":"取回了生成的视频"}[calls[key]])
    return {}

def timeline(root, state, job):
    busy = job.get("busy", False)
    now = time.time()
    n = state["turn"]
    used = state.get("used",0)
    current = receipt(root/f"turn-{n+1:02}.json")
    turns = [r for i in range(1,n+1) if (r:=receipt(root/f"turn-{i:02}.json"))]
    if current:
        turns.append(current)
    if not turns and not busy:
        return None
    extra = len(current["slots"]) if current else 0
    images = {i:r for i in range(1,used+extra+1) if (r:=receipt(root/f"image-{i:02}.json"))}
    batch = [v for i,v in images.items() if i>used]
    step = live_step(root, state, current, batch, job, now) if busy else None
    if step and job.get("stopping"):
        step["label"]="正在停止，保留已完成的内容…"
    plan = state.get("plan") or {}
    shots = [dict(id=x["shot"], seconds=x["seconds"], action=x["action"][:300])
             for x in plan.get("shots",[])]
    boards = state.get("boards") or []
    board = state.get("pending_board") or (boards[-1] if boards else {})
    direction = state.get("direction") or {}
    checks = state.get("checks",{})
    by_file={state.get("comparisons",{}).get(review.get("comparison"),{}).get("file"):review.get("verdict")
             for review in state.get("reviews",[]) if isinstance(state.get("comparisons",{}),dict)}
    frames = []
    for render in state.get("renders",[]):
        f,slot = render["file"],render["id"]
        check = checks.get(slot,{})
        verdict = check.get("verdict") if check.get("file")==f else by_file.get(f)
        if not verdict and state.get("bindings",{}).get(slot) not in (None,f):
            verdict = "replaced"
        frames.append(dict(file=f,slot=slot,turn=render["turn"],verdict=verdict,
                           note=render.get("reason","")[:150]))
    known = {x["file"] for x in frames}
    for i,row in images.items():
        name = f"image-{i:02}.png"
        if row["saved"] and name not in known and (root/name).is_file():
            frames.append(dict(file=name,slot=f"图 {i}",turn=n+1 if i>used else n))
    edits = [dict(file=e["file"], seconds=e.get("seconds"), still=e.get("stills_only"),audio=e.get("audio"),turn=e["turn"])
             for e in state.get("edits",[]) if not e.get("local")]
    if state.get("example"):
        edits = [e for e in edits if e["turn"]>1]
    review = (state.get("reviews") or [{}])[-1]
    comparisons = state.get("comparisons")
    compared = comparisons.get(review.get("comparison"), {}) if isinstance(comparisons, dict) else {}
    check_limit = review.get("limit")
    if compared.get("person_use") == "替身试位":
        # Old receipts also contain a generic likeness warning for deliberate stand-ins.
        check_limit = "替身试位。" + (review.get("action") or "仅检查构图和动作，不能确认人物外观。")
    refs=[]
    for i,c in enumerate(board.get("cards", []),1):
        entry=dict(key=c["key"],title=c.get("shot",""),note=c.get("adapt","")[:230])
        if state.get("ref"):
            uses=[r for r in state.get("renders",[]) if r.get("board_turn")==board["turn"] and i in r["cards"]]
            attached=[r["id"] for r in uses if c.get("file") and c["file"] in r.get("references",[])]
            entry.update(url=c.get("url",""),work=c.get("work",""),observe=c.get("observe",""),
                         author=c.get("author",""),license=c.get("license",""),level=c.get("level",""),
                         time=c.get("time"),mode="附图" if c.get("file") else "文字转译",attached=attached,
                         used=[r["id"] for r in uses])
        refs.append(entry)
    videos=[item for path in root.glob("v*-*.json") if (item:=receipt(path)) and (busy or item["end"])]
    stats = durations(turns, images.values(), now, busy, videos)
    evidence = list(state.get("evidence",{}).values())
    change=state.get("change",{})
    studies=[dict(**row,keys=state.get("evidence",{}).get(row["source"],{}).get("visuals",[]))
             for row in state.get("studies",[]) if row.get("source") or row.get("note")]
    return dict(
        insight=board.get("insight"), timing=board.get("timing"),
        viewer=direction.get("viewer_question"),meaning=direction.get("meaning"),
        treatment=state.get("treatment"),studies=studies,readback=state.get("readback"),
        storyCheck=state.get("story_check"),
        revision=(state.get("revision") or {}).get("turn",change.get("start")), found=sum(x["count"] for x in change.get("searches",[])),
        change=change.get("proposal",{}).get("change","")[:280],
        step=step, stats=stats, rounds=n, frames=frames, clips=edits,
        footage=[{k:e[k] for k in ("file","seconds","audio","model","reason","turn")}
                 for e in state.get("video_clips",[])],
        direction=direction.get("selected","")[:600], directionTurn=direction.get("turn",0),
        planTitle=plan.get("title",""), shots=shots, planTurn=plan.get("turn",0),
        refs=refs, board=board.get("direction","")[:300], boardTurn=board.get("turn",0),
        beats=[dict(start=b.get("start_s"),end=b.get("until_s"),action=(b.get("adapt") or "")[:320],
                    camera=(b.get("camera") or "")[:180]) for b in (board.get("film_beats") or [])],
        lastResult=last_result(state,receipt(root/f"turn-{n:02}.json")) if busy and n else {},
        checkResult=review.get("verdict"),checkLimit=check_limit,checkFile=compared.get("file"),
        research=len(evidence), sourceTopics=list(dict.fromkeys(
            str(e["topic"])[:130] for e in evidence if e.get("kind")=="检索摘要" and e.get("topic")
        ))[:5],
        review=review.get("difference","")[:320], reviewTurn=review.get("turn",0),
        checked=len(checks), paused=bool(state.get("paused_turns")),
    )
