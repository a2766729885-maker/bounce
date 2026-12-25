"""On-demand close viewing of an already observed film, scoped to its project receipt."""
import asyncio
import math
import hashlib

import board
import film_choice
import film_study
import players
import works
from project import src,VIDEO

NAME="rewatch_film"


def tool():
    p=board.field
    return board.fn(NAME,"复看已见实帧。比较候选后若想借鉴某支稀疏预览的时序，先深看该 group。20 秒内可按实际片长 1 fps 看全片，长片或动作细节自选区间和密度。",
        source=p("有实帧的来源回执，如 E00-01"),
        group=p("回执 images 中该片的 group 编号，从 1 开始","integer"),
        start_s=p("原片开始时间，秒，可填小数","number"),
        end_s=p("原片结束时间，秒，不包含结束点。每次最长 20 秒","number"),
        fps=p("每秒抽 0.5–10 帧，片段秒数乘帧率须在 2–24 之间。按需要选择","number"),
        before=p("从已看到的画面得到的初步判断，注明尚不确定的地方"),
        question=p("这次要区分哪几种情况？为什么这个时间段和密度合适？"))

def resolve(s,a):
    board.require_text(a,["source","before","question"])
    key,n=a["source"],a["group"]
    record=next((r for r in s.get("studies",[]) if r.get("source")==key),{})
    rows=record.get("works",[])
    evidence=s.get("evidence",{}).get(key,{})
    if type(n)!=int or not 1<=n<=len(rows):
        raise ValueError("请核对实帧来源编号和 group，不可使用任意地址")
    item=rows[n-1]
    if film_choice.pending(s):
        chosen=s["film_choice"]
        if key!=chosen["source"] or n!=chosen["group"]:
            raise ValueError("请先复看用户选定的主参考")
    ids=[i for i,im in enumerate(evidence.get("media",[]),1)
         if im.get("group")==n and "time" in im and i in item.get("numbers",[])]
    if not ids or not item.get("seconds") or item.get("level") not in ("视频抽帧","用户视频抽帧"):
        raise ValueError("该来源没有看过的实帧，不能拿封面或播放器线索复看")
    if item.get("url") and s["ref"].get("offline"):
        raise ValueError("当前项目禁止联网，只能复看本地素材")
    start,end,fps=(a[k] for k in ("start_s","end_s","fps"))
    if not all(type(v) in (float,int) and math.isfinite(v) for v in (start,end,fps)):
        raise ValueError("时间和采样率必须是有限数字")
    if not 0<=start<end<=item["seconds"] or end-start>20.000001:
        raise ValueError(f"请在 0–{item['seconds']} 秒内选至多 20 秒")
    count=(end-start)*fps
    if not .5<=fps<=10 or not 1.999999<=count<=24.000001:
        raise ValueError("请选择每秒 0.5–10 帧，每次 2–24 张。请缩短区间或调整密度")
    window=dict(start_s=start,end_s=end,fps=fps,count=math.ceil(count-1e-6),duration=item["seconds"])
    return item,window

async def read_window(root,item,window):
    if item.get("mode")=="player":
        groups=await players.watch([item],window=window)
        if not groups or not groups[0][1]:
            raise ValueError(groups[0][0].get("note","未读到片段") if groups else "未识别出该原片播放器")
        return groups[0]
    if item.get("level")=="用户视频抽帧":
        path=src(root,item["title"],VIDEO)
        if item.get("digest") and hashlib.sha256(path.read_bytes()).hexdigest()!=item["digest"]:
            raise ValueError("上传的参考片发生变化，请重新查看原片")
        meta,pics=await asyncio.to_thread(works.frames,path,window)
        return {**meta,"url":"","level":"用户视频抽帧","title":item["title"],"digest":item.get("digest")},pics
    if not item.get("digest"):
        raise ValueError("缺少原片身份信息，请重新 inspect_work")
    r,pics=await works.inspect_link(item,window=window)
    if r.get("digest")!=item["digest"] or not pics:
        raise ValueError("未能重新取得同一部原片，请用已有画面并注明缺口")
    return r,pics

async def run(root,s,a):
    try:
        item,window=resolve(s,a)
        row,pics=await read_window(root,item,window)
        times=[p["time"] for p in pics]
        if len(times)<2 or times!=sorted(set(times)) or any(not window["start_s"]<=t<window["end_s"] for t in times):
            raise ValueError("没有取得足够的目标区间画面")
        gaps=[round(y-x,3) for x,y in zip(times,times[1:])]
        review={**window,"source":a["source"],"group":a["group"],"before":a["before"],
                "returned":len(times),"max_gap":max(gaps),"first":times[0],"last":times[-1]}
        if item.get("preview_only"):
            review["from_preview"]=True
            # Defer the decision to real presentation times, not the requested fps.
            coverage=film_study.coverage(window["duration"],times)
            row=dict(row,coverage=coverage,partial=bool(coverage["missing"] or row.get("truncated")))
            row.pop("preview_only",None)
        data,labels=works.assemble([(row,pics)],a["question"])
        data.update(rewatch=review,motion_question=a["question"],
                    next="用实际时间码回看初步判断，说明新增证据改变了什么。取帧不足时缩小范围，或如实说明不确定性。")
        if len(times)<window["count"]:
            data["notes"]=["部分时间点没有取到，不能用请求的精度推断缺失画面。"]
        elif review.get("from_preview") and row["partial"]:
            data["notes"]=["只观察了部分时段，可分析可见片段，勿据此判断整片节奏。"]
        return data,labels
    except works.FAILURES+(TypeError,KeyError,IndexError) as e:
        return dict(error=str(e)[:180],question=a.get("question",""),
                    next="这次没有新的证据。可缩小区间再看、改看别处或说明局限，不要猜测。"),[]
