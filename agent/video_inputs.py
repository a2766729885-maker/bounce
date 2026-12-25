"""Trace planned visual continuity to the actual files of a local video proposal."""
import json
import re

import board
import video_models


def cards(book):
    return {n:c for n,c in enumerate(book.get("cards",()),1)
            if c.get("file") and c.get("role") in ("产品","人物","场景","美术")}


def link_beats(book, authored):
    """Use board positions, never a search result number or a study finding ID."""
    pool=cards(book)
    products={n for n,c in pool.items() if c["role"]=="产品"}
    for i,(beat,raw) in enumerate(zip(book.get("film_beats",()),authored),1):
        if "asset_cards" not in raw:  # Saved projects may use the previous tool manifest.
            continue
        picks=raw["asset_cards"]
        if not isinstance(picks,list) or any(type(n)!=int or n not in pool for n in picks):
            raise ValueError(f"第{i}段 asset_cards 只能选有文件的制作卡 {list(pool)}，不含原理卡")
        picks=list(dict.fromkeys(picks))
        if beat.get("product_visible") and products and products.isdisjoint(picks):
            if len(products)>1:
                raise ValueError(f"第{i}段有实物，请选本段对应的产品卡 {sorted(products)}")
            picks.extend(products)
        beat["asset_cards"]=picks


def _overlap(description, text):
    # Only for old boards with prose instead of a per-beat mapping.
    words=re.findall(r"[a-z0-9]{3,}",description.lower())
    skip={"镜头","宽景","近景","远景","中景","特写","全景","定镜","固定","第一","第二","动作","画面"}
    words+=re.findall(r"(?=([\u4e00-\u9fff]{2}))",description)
    return any(w in text.lower() for w in words if w not in skip)


def expected(book, beats):
    pool=cards(book)
    needs=set()
    for i in beats:
        beat=book["film_beats"][i-1]
        needs.update(beat.get("asset_cards",()))
        text=beat.get("adapt","")+" "+beat.get("camera","")
        for n,c in pool.items():
            shot=c.get("shot","")
            if c["role"]=="场景" and "全片" in shot:
                needs.add(n)
            if "asset_cards" in beat:
                continue
            if c["role"]=="产品" and beat.get("product_visible") is False:
                continue
            later=re.search(r"(?:之后|此后|随后|后续)的?(?:固定)?(全景|宽景|中景|特写|近景)",shot)
            if (c["role"]=="产品" and beat.get("product_visible") or
                    "全片" in shot or (i>1 and later and later[1] in text) or
                    _overlap(shot+" "+c.get("observe",""),text) or
                    re.search(rf"第\s*{i}\s*[段镜]",shot)):
                needs.add(n)
    return {n:c for n,c in pool.items() if n in needs}


def reviews(state):
    checks=state.get("comparisons",{})
    return {checks[r["comparison"]]["file"]:r for r in state.get("reviews",())
            if checks.get(r.get("comparison"),{}).get("file")}


def _cast_sources(state, book):
    """A follow-up can stand in for one actor, never silently reassign several people."""
    upload=state.get("person_material")
    if not upload or upload["board_turn"]!=book.get("turn"):
        return {}
    people=[n for n,c in cards(book).items() if c["role"]=="人物" and not c.get("supplement")]
    return {people[0]:upload["files"]} if len(people)==1 else {}


def guide(state):
    book=(board.active_boards(state) or [{}])[-1]
    if not book.get("film_beats"):
        return ""
    lines=[]
    uploaded=_cast_sources(state,book)
    for n,c in cards(book).items():
        source="用户补图 "+"、".join(uploaded[n]) if n in uploaded else c["file"]
        lines.append(f"卡{n} {c['role']} {source}")
    check=reviews(state)
    for r in state.get("renders",()):
        if r.get("board_turn")==book.get("turn"):
            result=check.get(r["file"],{}).get("verdict","未核")
            scope=" 仅场景底板，人物商品另核" if r.get("layer") in board.PLATE_LAYERS else ""
            lines.append(f"{r['file']} 段{r.get('beats',[])} {result}{scope}")
    if not lines:
        return ""
    order=" ".join(f"{i}→{list(expected(book,[i]))}" for i in range(1,len(book["film_beats"])+1))
    return "\n视频制作依据（资料，未附图） 段→卡 "+order+"\n"+"\n".join(lines)


def _coverage(state, book, plan):
    """A verified keyframe may carry cards. Unreviewed trials never imply continuity."""
    seen={x["file"] for x in plan["inputs"]}
    check=reviews(state)
    warnings=[]
    for r in reversed(state.get("renders",())):
        file=r["file"]
        if file not in seen or r.get("board_turn")!=book.get("turn"):
            continue
        if r.get("layer") in board.PLATE_LAYERS:
            if plan["mode"] in ("first","pair"):
                warnings.append(f"{file} 是空景底板，请核对是否应有人物和产品入画。")
            if check.get(file,{}).get("verdict")=="keep":
                seen.update(c["file"] for c in cards(book).values()
                            if c["role"]=="场景" and c["file"] in r.get("references",()))
            continue
        if check.get(file,{}).get("verdict")=="keep":
            seen.update(r.get("references",()))
        else:
            warnings.append(f"{file} 尚未通过完整复核，请核对起始动作、外观和光线。")
    return seen,warnings


def _reasons(plan):
    # Model explanations describe choices, not upload permissions or tool errors.
    return {item["card"]: item["reason"].strip() for item in plan.get("omissions") or []
            if isinstance(item,dict) and type(item.get("card")) is int
            and isinstance(item.get("reason"),str) and item["reason"].strip()}


def inspect(state, book, plan):
    needed=expected(book,plan["beats"])
    seen,warnings=_coverage(state,book,plan)
    missing={n:c for n,c in needed.items() if c["file"] not in seen}
    for n,files in _cast_sources(state,book).items():
        if n not in needed:
            continue
        if seen.intersection(files):
            missing.pop(n,None)
        elif "人物" not in excluded_roles(user_brief(state)):
            warnings.append("本段未带入用户补充的人物照片，请核对使用的素材。")
            missing[n]=dict(needed[n],file=files[0])
    trial=is_trial(plan)
    if lost_performance(book,plan):
        warnings.append("分镜需要看清表情，当前提示词却要求始终背向或遮脸。请核对表演和收尾。")
    # An explanation can account for a design choice, but cannot substitute for
    # actual product details. Surface that risk once, across all product views.
    reasons=_reasons(plan)
    excluded=excluded_roles(user_brief(state))
    products={n for n,c in needed.items() if c["role"]=="产品"}
    missing_product=bool(products and products.issubset(missing) and "产品" not in excluded)
    if missing_product:
        warnings.append("本段未带入产品图，商品外观可能与实物不一致。")
    gaps=list(dict.fromkeys(c["role"] for n,c in missing.items()
              if n not in reasons and c["role"] not in excluded
              and not (missing_product and c["role"]=="产品")))
    if gaps:
        warnings.append("分镜选定的"+"、".join(gaps)+"参考图未附上，请核对本段素材。")
    if plan["mode"]=="text" and not needed and cards(book) and any(
            "asset_cards" not in book["film_beats"][i-1] for i in plan["beats"]):
        warnings.append("本段只有文字，请核对是否需要延续前后镜头的视觉素材。")
    if trial:
        warnings.append("仅用于技术预演，原分镜的表演和剪辑效果仍需验证。")
    return missing,trial,warnings


def is_trial(plan):
    if plan.get("purpose"):
        return plan["purpose"]=="技术预演"
    return bool(re.search(r"技术预演|试拍|技术测试|动态测试|替身验证|技术试验",plan["reason"]))


def lost_performance(book,plan):
    # Only flag direct contradictions. Silent beats or an incidental rear view are fine.
    original=" ".join(book["film_beats"][i-1].get("adapt","") for i in plan["beats"])
    return bool(re.search(r"眼神|笑|挑眉|抬眉|表情|看向?镜头|面部特写",original)
                and re.search(r"(?:全程|始终|一直|保持|仍)[^。；\n]{0,14}(?:不露[脸面]|不出现可识别面部|不可辨|背向|背对|遮脸|遮住脸)",plan["prompt"]))


def advice(state, files):
    """Read-only editor suggestions. Never change a saved prompt or its approval token."""
    book=(board.active_boards(state) or [{}])[-1]
    available={x["file"] for x in files if x["kind"]=="image"}
    rows=[]
    for plan in state.get("pending_video",{}).get("plans",[]):
        if plan.get("board_turn")!=book.get("turn") or any(
                not 1<=i<=len(book.get("film_beats",())) for i in plan["beats"]):
            rows.append(dict(trial=False,warnings=["分镜已有更新，请重新核对本段。"],suggested=[]))
            continue
        missing,trial,warnings=inspect(state,book,plan)
        by_file={c["file"]:dict(card=n,role=c["role"],file=c["file"])
                 for n,c in cards(book).items()}
        for n,photos in _cast_sources(state,book).items():
            by_file.update({f:dict(card=n,role="人物",file=f) for f in photos})
        attachments=[by_file[x["file"]] for x in plan["inputs"] if x["file"] in by_file]
        skipped=_reasons(plan)
        omitted=[dict(card=n,role=c["role"],reason=skipped[n])
                 for n,c in missing.items() if n in skipped]
        excluded=excluded_roles(user_brief(state))
        suggested=list(dict.fromkeys(c["file"] for n,c in missing.items()
            if n not in skipped and c["role"] in {"产品","场景"}-excluded and c["file"] in available))
        # Existing previews are immutable. Offer edits if an input is still missing.
        optional=list(dict.fromkeys(c["file"] for n,c in missing.items()
            if n in skipped and c["role"]=="产品" and "产品" not in excluded
            and c["file"] in available and c["file"] not in suggested))
        rows.append(dict(trial=trial,warnings=warnings,suggested=suggested,
                         omitted=omitted,optionalProducts=optional,attachments=attachments))
    return rows


def metadata(book, args):
    """Optional on old calls. These fields never enter a provider payload."""
    if "purpose" not in args:
        return {}
    if args["purpose"] not in ("成片","技术预演"):
        raise ValueError("请区分成片与技术预演")
    pool=cards(book)
    omissions=args.get("omissions",[])
    if not isinstance(omissions,list):
        raise ValueError("请按制作卡分别写明未用原因")
    for row in omissions:
        board.require_text(row,["reason"])
        if type(row.get("card"))!=int or row["card"] not in pool:
            raise ValueError("请按实际制作卡编号说明未用原因")
    return dict(purpose=args["purpose"],omissions=omissions)


def user_brief(state):
    return " ".join(x["content"].split("\n用户附带")[0] for x in state.get("items",())
                    if x.get("role")=="user" and isinstance(x.get("content"),str)
                    and not x["content"].startswith("我的参考素材"))


def excluded_roles(text):
    """A restriction on one source must not suppress unrelated visual inputs."""
    roles=set()
    # Asking the agent to handle the files is not an instruction to omit them.
    text=re.sub(r"(?:不要|别|不用|无需|不需要)(?:再)?(?:我|让我|用户|让用户)(?:自己|亲自|手动){0,2}(?:补|选|添加|找|提供|上传)[^，。；\n]*"
                r"|(?:不要|别|不用)因为[^，。；\n]*(?:权限|许可|授权|版权|核权)[^，。；\n]*", "", text)
    if re.search(r"(?:只用|坚持|仅用|用纯|直接用|纯)文字|(?:只|纯|用)文生视频|text[- ]only|no (?:images|attachments)",text,re.I):
        return {"人物","场景","产品","美术"}
    for match in re.finditer(r"(?:不要|别|不带|不传|不附|不加|不上传|不用|无需|禁止|不使用)([^，。；\n]{0,36})",text):
        source=match[1]
        if not re.search("照片|图|附件|参考|试帧|肖像",source):
            continue
        labels={"人物":"人物|人像|演员|肖像|人脸|试帧","产品":"产品|商品|实物|鞋图","场景":"场景|空间|置景","美术":"美术|造型|风格"}
        matched={role for role,words in labels.items() if re.search(words,source)}
        if not matched:
            return {"人物","场景","产品","美术"}
        roles.update(matched)
    return roles


def feedback(state, batch):
    """One local review of a new proposal. No re-planning on edit, recovery or approval."""
    book=(board.active_boards(state) or [{}])[-1]
    notes=[]
    brief=user_brief(state)
    excluded=excluded_roles(brief)
    for i,plan in enumerate(batch["plans"],1):
        missing,trial,warnings=inspect(state,book,plan)
        if trial and not re.search(r"预演|试拍|替身|技术测试|試拍|试位|测试动作|试镜",brief):
            notes.append(f"片段{i} 被改成技术预演。保留委托的拍法；若确需改动，请先确认。")
        if not trial and lost_performance(book,plan):
            notes.append(f"片段{i} 原分镜需要表情，不能改成全程遮脸。受限时先保留方案并提问。")
        if plan["mode"] in ("first","pair") and any("尚未通过完整复核" in w for w in warnings):
            notes.append(f"片段{i} 端点使用了未通过完整复核的试帧。核对起止状态、修图或改用制作卡。")
        if plan["mode"]=="text" and len(excluded)==4:
            continue
        missing={n:c for n,c in missing.items() if c["role"] not in excluded}
        explained=_reasons(plan)
        gaps=[f"卡{n} {c['role']} {c['file']}" for n,c in missing.items() if n not in explained]
        if gaps:
            notes.append(f"片段{i} 段{plan['beats']} 缺少 "+"、".join(gaps))
        elif plan["mode"]=="text" and (missing or any("只有文字" in w for w in warnings)):
            notes.append(f"片段{i} 段{plan['beats']} 请复核纯文字是否会丢失已定外观。")
    return notes


_USES={
    "产品":"仅还原商品的形状、材质、配色和标识，忽略无关穿搭和背景",
    "场景":"仅参考场景的空间和光线",
    "美术":"仅参考美术风格与色彩关系",
}


def _captions(rows):
    groups={}
    for index,role in sorted(rows):
        groups.setdefault(role,[]).append(str(index))
    return "".join(f"\n参考图{'、'.join(numbers)}{_USES.get(role,role)}。" for role,numbers in groups.items())


def update_captions(prompt, old, new):
    """Keep only our own appended directions aligned when an editor reorders images."""
    suffix=[]
    while "\n" in prompt:
        body,_,line=prompt.rpartition("\n")
        match=re.fullmatch(r"参考图([1-9]\d*(?:、[1-9]\d*)*)(.+)。",line)
        role=next((r for r,use in _USES.items() if match and use==match[2]),None)
        if match and match[2].startswith("按制作卡取用「") and match[2].endswith("」"):
            role=match[2]
        if not role:
            break
        prompt=body
        for number in match[1].split("、"):
            i=int(number)-1
            if i<len(old) and old[i] in new:
                suffix.append((new.index(old[i])+1,role))
    return prompt+_captions(suffix)


def _planned(card, reason):
    # A local product attachment is the default. A scene already recreated
    # in a different image or an original styling choice can be intentional.
    if card["role"]=="产品" or not reason:
        return True
    return (re.search(r"权限|许可|授权|版权|核权|licen[sc]|permission|rights",reason,re.I)
            and not re.search(r"裁[切剪图]|已换|替换|另选|原创造型|改用.+(?:\.png|\.jpg|底板|试帧)",reason))


def complete_inputs(state,calls,batch,*,root=None):
    """Bind mapped production files locally, before the first approval preview only."""
    excluded=excluded_roles(user_brief(state))
    book=(board.active_boards(state) or [{}])[-1]
    result=list(calls)
    for i,plan in enumerate(batch["plans"]):
        if i in batch.get("deferred",()) or plan["mode"] not in ("text","reference"):
            continue
        assigned=dict.fromkeys(n for j in plan["beats"]
                               for n in book["film_beats"][j-1].get("asset_cards",()))
        reasons=_reasons(plan)
        missing,_,_=inspect(state,book,plan)
        args=json.loads(calls[i]["arguments"])
        added={}
        original=args["prompt"]
        if len(args["images"])==1:
            original=re.sub(r"参考图(?=只|仅)", "参考图1", original)
        for n in sorted(assigned,key=lambda n: missing.get(n,{}).get("role")!="产品"):
            card=missing.get(n)
            if not card or card["role"] not in _USES or card["role"] in excluded:
                continue
            if card["file"] in args["images"] or not _planned(card,reasons.get(n)):
                continue
            images=[*args["images"],card["file"]]
            purpose=card["role"]
            if state.get("ref",{}).get("autonomous") and card.get("adapt"):
                purpose="按制作卡取用「"+" ".join(card["adapt"].split())+"」"
            use=(len(images),purpose)
            candidate=dict(args,mode="reference",images=images,
                           prompt=original+_captions([*added.values(),use]))
            try:
                video_models.check(candidate,state["video"]["models"])
                if root is not None:
                    actual=video_models.input_file(root,card["file"],True)
                    if card.get("sha256") and card["sha256"]!=actual["digest"]:
                        continue
            except (ValueError,OSError,SyntaxError):
                # An unreadable view or an input limit must not drop other valid views.
                continue
            args=candidate
            added[n]=use
        if not added:
            continue
        if args.get("omissions"):
            args["omissions"]=[x for x in args["omissions"] if x["card"] not in added]
        result[i]=dict(calls[i],arguments=json.dumps(args,ensure_ascii=False))
    return result


class ReviewNeeded(Exception):
    """One corrective tool receipt instead of an approval, shared by the batch."""


def review_new(state,batch):
    notes=feedback(state,batch)
    if not notes:
        return ""
    # Per board and beat, not per request ID. Changing the batch order cannot
    # keep the loop running. Existing user edits never enter this path.
    reviewed=state.setdefault("video_reviewed",[])
    keys={f"{p['board_turn']}/{n}" for p in batch["plans"] for n in p["beats"]}
    if not keys.difference(reviewed):
        return "复核后仍有未落实的分镜依据。当前仅保留待核对草稿，未提交。请检查各段附件与提示词。"
    reviewed.extend(sorted(keys.difference(reviewed)))
    raise ReviewNeeded("本批未提交。"+"；".join(notes)+
        "。请保留其余正确片段，一并重拟。优先用 reference 实附可用图并在提示词内分工，或使用起始状态正确的关键帧。"
        "个别卡确实不适用时单独说明原因与替代做法。影响原方案的决定请先询问，勿自行降级成试拍。")
