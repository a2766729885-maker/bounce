"""Reuse the search receipt and the existing choosing pause. No extra model pass."""
import re

import film_choice
from react_agent import vision

SEARCH = {"find_references","search_videos","inspect_work","develop_reference","search_images"}


def enabled(s):
    return s.get("ref", {}).get("interactive", False)


def replace_film(s):
    """Keep old versions and their evidence. Study the new main film before revising."""
    s.pop("film_choice",None)
    s["ref"].pop("bad_study",None)
    s["ref"].pop("draft_only",None)
    s.update(film_after=s["turn"], revised_at=s["turn"], pool_retry="films")


def images(s, sources):
    """Keep the original order, including both search lanes. No ranking or pitches."""
    seen = set(s["ref"].get("skip", ()))
    options = []
    for source in sources:
        row = s.get("evidence", {}).get(source, {})
        for n, (key, m) in enumerate(zip(row.get("visuals", []), row.get("media", [])), 1):
            if (not key or key in seen or "time" in m or key != m.get("preview",key)
                    or m.get("level") in ("人物候选","产品候选","播放器页面配图","视频抽帧","用户视频抽帧")):
                continue
            try:
                vision.preview_bytes(key)
            except (ValueError, OSError):
                continue
            seen.add(key)
            options.append(dict(kind="参考图片", source=source, number=n, key=key,
                                title=(m.get("caption") or m.get("work") or "参考图")[:72],
                                change="", url=m.get("source","")))
    return options


def offer(s, calls, results):
    if not enabled(s) or s.get("status","active") != "active" or s.get("pending_video") or s.get("material_gap"):
        return
    names = {c["name"] for c in calls}
    retry = s.get("pool_retry")
    issue = film_choice.issue(s)
    if s["ref"].get("autonomous"):
        # The model asks about selected stills itself. It need not show an entire search dump.
        if not (names & SEARCH or "user_media" in names or "rewatch_film" in names):
            return
        if not (retry=="films" or issue or
                (s["ref"]["film"] and not s.get("film_choice") and not s.get("boards")
                 and names & {"find_references","search_videos","inspect_work","user_media"})):
            return
        kind="films"
        options=film_choice.options(s)
        purpose=next((d.get("motion_question") or d.get("question") for d,_ in results
                      if d.get("motion_question") or d.get("question")),"")
        question=issue or ((purpose.strip()+"\n") if purpose else "")+"想选哪支做主参考？可以换一组，或交给我挑。"
    elif issue or retry=="films" or (not s.get("boards") and not any(r.get("findings") for r in s.get("studies",[]))
                 and names & {"find_references","search_videos","inspect_work","user_media"}):
        kind = "films"
        options = film_choice.options(s)
        question = issue or ("这支片适合做主参考吗？你可以选它，也可以让我继续找。" if len(options)==1 else
                             "你想让我重点研究哪支片的镜头、节奏和叙事？也可以换一组，或交给我挑。")
    elif ("develop_reference" in names or retry == "images" or
          (names & {"search_images","find_references","inspect_work"} and
           (s.get("revision") or s.get("boards") or s.get("visual_feedback") or
            any(r.get("development") for r in s.get("studies",[]))))):
        kind = "images"
        if not retry and s.get("visual_choice",{}).get("turn",-2)>=s.get("visual_feedback",-1):
            return
        sources = [d["evidence_id"] for c,(d,_) in zip(calls,results)
                   if c["name"] in SEARCH and d.get("evidence_id")]
        options = images(s, sources)
        question = "这些图里，你喜欢哪几张？可以只借色彩、氛围或构图。选好后我再调整场景和动作。"
    else:
        return
    if retry == kind:
        s.pop("pool_retry")
    if not options:
        if retry == kind or issue:
            s.update(status="answered", answer="这次没取到新的可用画面，之前否定的参考已排除。可以继续换一组，或直接告诉我新的方向。",
                     pool_empty=kind)
        return
    turn = s["turn"]
    look = dict(question=question, options=options, pool=kind, turn=turn)
    s.setdefault("pool_history", []).append(look)
    s["items"].append(dict(role="assistant", content=question, pool_question=True, pool_turn=turn))
    s.update(status="choosing", look=look)


def typed(text, count):
    """Resolve explicit numbers only. Never turn '不要第2张' into a positive choice."""
    t = text.strip().rstrip("。!！")
    if re.fullmatch(r"(?:你(?:来|自己)?(?:决定|选吧?|看着办)|交给你|按你推荐的)", t):
        return [0]
    if re.match(r"^(?:都不喜欢，换一组|(?:这些|这几个|这几张|两个|我|(?:[A-C][和、，, ]*){2,3})?(?:都)?(?:不喜欢|不满意|不合适|不太行|一般|换一组|换一批|再来一组|换个方向))(?:$|[。！!，,])", t,re.I):
        return [-1]
    term=r"(?:第|方案|图|视频)?\s*(\d+|[a-zA-Z]|十[一二三四五六七八九]?|[一二三四五六七八九])(?:张|支|条|个|号|套)?"
    body=re.sub(r"^(?:我)?(?:就选|选(?:择)?|就按|按|用|更?喜欢|要)\s*", "", t)
    match=re.match(term+r"(?:\s*[、和与+，,]\s*"+term+r")*(?:吧|来|做)?(?=[。！!，,]|$)",body)
    if not match:
        return []
    def index(token):
        if token.isascii():
            return int(token) if token.isdecimal() else ord(token.upper())-64
        return (10 if token.startswith("十") else 0) + "一二三四五六七八九".find(token[-1])+1
    picks=list(dict.fromkeys(index(x) for x in re.findall(term,match[0])))
    if not all(1<=p<=count for p in picks):
        raise ValueError("请核对选项编号")
    return picks


def answer(s, picks, note):
    look=s["look"]
    options=look["options"]
    kind=look["pool"]
    retry=picks==[-1]
    delegate=picks==[0]
    indexes=[] if retry or delegate else picks
    if (len(set(indexes))!=len(indexes) or any(type(n)!=int or not 1<=n<=len(options) for n in indexes)
            or (kind=="films" and len(indexes)>1) or (not picks and not note.strip())):
        raise ValueError("请选择有效的参考，主参考视频一次选一支。")
    chosen=[options[n-1] for n in indexes]
    if retry:
        if kind=="films":
            film_choice.decline(s,options)
        keys=[k for o in options for k in (o.get("frames") or [o["key"]])]
        s["ref"].setdefault("skip",[]).extend(keys)
        s["pool_retry"]=kind
        msg=note or "换一组。"
    else:
        if kind=="films":
            if chosen:
                film_choice.choose(s,chosen[0])
            else:
                film_choice.delegate(s)
        else:
            s["visual_choice"]=dict(turn=s["turn"], chosen=chosen, delegate=delegate)
            s["revised_at"]=s["turn"]
        label="主参考视频" if kind=="films" else "参考图"
        msg=(f"{label}交给你选。" if delegate else
             f"我选{label} "+ "、".join(map(str,indexes))+"。" if chosen else "") + note.strip()
    s["pool_history"][-1]["answer"]=dict(picks=indexes,reply=msg)
    s["items"].append(dict(role="user",content=msg,pool_answer=True,pool_turn=look["turn"]))
    s.pop("look")
    s["status"]="active"


def prompt(s):
    if retry:=s.get("pool_retry"):
        return "用户要换一组。换搜索词找新"+("视频，使用 find_references。" if retry=="films" else "图片。需要判断时用 ask_look 重新展示。")
    lines=[film_choice.guide(s)]
    choice=s.get("visual_choice",{})
    if choice and choice["turn"]>=s.get("visual_feedback",-1):
        if selected:=choice["chosen"]:
            lines.append("用户喜欢的参考图（按选择顺序）"+"、".join(f"{o['source']} 图{o['number']}" for o in selected))
        lines.append("按用户答复继续，不重复问图。保留指定主体和已确认的创意，检索时的场景、道具、动作和分镜都可改。"
                     "按用户指定的方面借鉴，必要时补查。在制作用图中保留适用的已选卡，只借局部也写明图号及如何体现在本片。"
                     "用 design.setting 或 insight 写清实际调整。若需改核心创意，先征求同意。")
    if s.get("visual_feedback") and choice.get("turn", -1)<s["visual_feedback"]:
        lines.append("根据反馈只改相关部分，用户新图优先。需要用户判断时用 ask_look 展示相关候选并说明具体选择。"
                     if s["ref"].get("autonomous") else
                     "根据反馈只改相关部分，用户新图优先。若用户不喜欢场景又没指定替代，请直接换词查不同的真实置景，系统会让用户看图。更新相应的动作和镜头再制作。")
    return "\n".join(filter(None,lines))


def transcript(s):
    """Expose stable receipt IDs to the model, without sending UI metadata or unrelated captions."""
    pools={r["turn"]: r for r in s["pool_history"]}
    for item in s["items"]:
        if "pool_turn" not in item:
            yield item
            continue
        text=item["content"]
        if item.get("pool_question"):
            opts=pools[item["pool_turn"]]["options"]
            text+="\n候选编号对应回执\n" + "、".join(
                f"{i}={o['source']} " + (f"group {o['group']}" if "group" in o else f"图{o['number']}")
                for i,o in enumerate(opts,1))
        yield dict(role=item["role"],content=text)
