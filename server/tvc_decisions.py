"""Read-only project history. Only project-visible decisions and tool receipts are exposed."""
import json
import re


NAMES = {
    "inspect_brief": "核对需求", "load_skill": "加载创作方法",
    "find_references": "找主参考", "study_reference": "拆解参考片",
    "develop_reference": "发展方案、补找素材", "set_reference_board": "选参考、定分镜",
    "inspect_work": "打开作品", "rewatch_film": "复看片段", "ask_look": "请你选方向",
    "ask_choice": "请你选方案",
    "search_images": "搜索图片", "search_videos": "搜索视频", "search_web": "检索资料",
    "read_page": "阅读资料", "view_image": "查看图片", "compare_frame": "对照画面",
    "render_image": "生成图片", "record_review": "记录自检", "render_video": "准备视频",
    "list_assets": "检查已有素材", "write_document": "保存制作说明", "compose": "合成画面",
    "edit_timeline": "剪辑导出", "contact_sheet": "制作对照图", "video_view": "查看视频",
    "render_three": "本地三维渲染",
    "inspect_video": "检查视频", "video_overview": "查看全片", "crop_image": "裁切素材",
    "reply": "回复用户", "missing": "记录不完整",
}
QUERIES = {"brand":"品牌", "work":"作品", "visual":"摄影", "photo":"实景", "cast":"人物", "product":"产品"}
VERDICTS = {"keep":"保留", "limited":"有局限", "revise":"需要修改"}
NO_LIKENESS = {"替身试位", "不出镜", "只借表演"}


def _read(path):
    try:
        if path.resolve() == path and path.is_file():
            return json.loads(path.read_text("utf-8-sig"))
    except (OSError, ValueError):
        pass
    return None


def _args(call):
    try:
        args = json.loads(call.get("arguments", "{}"))
        return args if isinstance(args, dict) else {}
    except (ValueError, TypeError):
        return {}


def _short(value, limit=100):
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def _field(row, label, text):
    if isinstance(text, str) and text.strip():
        row["details"].append([label, text.strip()[:12000]])


def _picture(row, name, label, *, ref=False, muted=False):
    if name and (ref or name.lower().endswith((".jpg",".png",".jpeg",".webp"))):
        row["pictures"].append(dict(name=name, label=label, ref=ref, muted=muted))


def _card(row, card, label, muted=False):
    file = card.get("file")
    _picture(row, file or card.get("key"), label, ref=not file, muted=muted)


def cast_warning(render):
    mode = render.get("person_use")
    text = (render.get("prompt") or "")+" "+(render.get("reason") or render.get("shot") or "")
    if mode=="替身试位" or re.search(r"替身试位|概念替身|虚构的?成年|不要与任何公众人物相似|不要拟真任何公众人物",text):
        return "本图按替身或虚构人物制作。"
    if mode=="只借表演":
        return "人物参考只用于表演，未要求还原外观。"
    return ""


def video_warning(state, files):
    warnings = []
    for render in state.get("renders",[]):
        if render["file"] not in files:
            continue
        note = cast_warning(render)
        comparisons = {k for k,c in state.get("comparisons",{}).items() if c["file"]==render["file"]}
        review = next((r for r in reversed(state.get("reviews",[])) if r["comparison"] in comparisons),{})
        if render.get("person_use")=="对照外观" and review.get("person_check")!="外观符合":
            note = "人物外观尚未通过自检。"
        if note:
            warnings.append(f'{render["file"]} · {note}')
    return " ".join(warnings)


def _search(row, a, d):
    queries = d.get("queries", {})
    _field(row,"另一种拍法",a.get("alternative"))
    _field(row,"要解决的问题",a.get("question") or a.get("motion_question"))
    _field(row,"取舍依据",a.get("choice"))
    _field(row,"新画面设想",a.get("scene"))
    _field(row,"如何验证",a.get("test"))
    _field(row,"查询",a.get("query") or a.get("url"))
    intent = d.get("intent") or a.get("intent") or {}
    if isinstance(intent,dict):
        _field(row,"已有依据",intent.get("basis"))
        _field(row,"待选方向",intent.get("open"))
    for key, title in QUERIES.items():
        term = queries.get(key) or a.get(key+"_query")
        if term:
            why = intent.get(key) if isinstance(intent,dict) else ""
            _field(row,title+("检索词" if queries.get(key) else "拟查词"),term + ("\n"+why if why else ""))
    for option in d.get("scene_options",[]):
        numbers="、".join(map(str,option.get("numbers",[])))
        _field(row,"置景 "+option["lane"],option["query"]+" · "+("图 "+numbers if numbers else "未取得不同画面"))
    attempts=[x for x in d.get("image_search",[]) if x.get("role")=="产品"]
    for i,x in enumerate(attempts,1):
        channel="商品页面" if "商品页面" in x.get("services",[]) else "图片检索"
        _field(row,f"商品检索 {i} · {channel}",f'{x.get("query","")} · 取得 {x.get("returned",0)} 张候选')
    clips = [w for w in d.get("works",[]) if w.get("level")=="视频抽帧" and w.get("numbers")]
    for work in clips:
        _field(row, "仅预览画面" if work.get("preview_only") else "取得画面",
               f'{work.get("title","")} · {len(work["numbers"])} 帧')
    count = len(d.get("images",[]))
    if count:
        frames = sum("time" in x for x in d["images"])
        outcome = f"{frames} 帧视频画面 · {count-frames} 张静图" if frames else f"{count} 张图"
        row["summary"] = outcome + (f" · {len(clips)} 支视频候选" if len(clips)>1 else
                                    " · "+_short(clips[0].get("title"),55) if clips else "")
    elif d and not d.get("error"):
        row["summary"] = d.get("level") or ("返回 %d 条资料" % len(d.get("sources",[])))
        if row["tool"] in ("find_references","develop_reference") and not d.get("images"):
            row["notes"].append("这次没有取得可见参考画面。")
    if queries.get("product") and not d.get("error"):
        found=sum(x.get("level")=="产品候选" for x in d.get("images",[]))
        row["productCount"]=found
        if found:
            row["summary"]+=f" · 含 {found} 张商品候选"
        else:
            row["badge"]="缺商品图"
            row["notes"]=["商品检索未返回可用的实物候选。"]
            row["summary"]="没有找到可用的商品图"+(" · 另有 "+row["summary"] if count else "")


def _board(row, b):
    cards = b.get("cards",[])
    beats = b.get("film_beats",[])
    row["summary"] = f"{len(cards)} 张参考" + (f" · {len(beats)} 段分镜" if beats else "") + " · " + _short(b.get("direction"), 58)
    if b.get("reconsidered"):
        _field(row,"定稿前复核","\n".join(b["reconsidered"]))
    if b.get("production_route"):
        _field(row,"置景取舍",b.get("design",{}).get("setting"))
    for key, title in (("direction","方向"),("insight","参考改变了什么"),("product","商品依据"),("timing","时间安排")):
        _field(row, title, b.get(key))
    if b.get("product","").startswith("仅示意"):
        row["notes"].append("没有确认实物款式，产品只作示意。")
        row["badge"]="仅示意"
        row["summary"]="主推款式未核实 · "+row["summary"]
    elif any(c.get("role")=="产品" and c.get("file") for c in cards):
        row["productSelected"]=True
    for i,c in enumerate(cards,1):
        label = f'卡 {i} · {c.get("role") or "参考"}'
        _card(row,c,label)
        origin = f'{c.get("source","")} 图 {c.get("number","")} · {c.get("shot","")}'
        _field(row,label, "\n".join(x for x in (origin,c.get("adapt"),c.get("exclude")) if x))
    for i,beat in enumerate(beats,1):
        origin = beat.get("finding")
        period = f'{beat.get("start_s","")}–{beat.get("until_s","")} 秒'
        text = [beat.get(k) for k in ("adapt","camera","edit","transfer")]
        if origin is not None:
            text.append(f"沿用发现 {origin}" if origin else "自主设计")
        _field(row,f"第 {i} 段 · "+period, "\n".join(x for x in text if isinstance(x,str)))
        if "product_visible" in beat:
            _field(row,f"第 {i} 段商品", "带入实物参考" if beat["product_visible"] else "本段不展示")


def _image(row, a, render, board, reviews):
    file = render["file"]
    row["image"] = file
    cards = board.get("cards",[])
    refs, labels = render["references"], render["labels"]
    known = render["known"]
    sent = "、".join(labels) or "无附图"
    row["summary"] = render["id"] + " · " + ("实际附图 " + sent if known and refs else sent if known else "附件记录缺失")
    if render.get("available",True):
        _picture(row, file, "生成结果")
    else:
        row["notes"].append("本地成图缺失，仍可核对请求记录。")
    for i,path in enumerate(refs):
        _picture(row,path,f"附件 {i+1} · {labels[i]}")
    mode = a.get("person_use")
    prompt = render.get("prompt") or ""
    reason = render.get("shot") or a.get("reason","")
    _field(row, "本图用途", reason)
    _field(row, "人物处理", mode)
    if board:
        nums = "、".join(map(str,a.get("cards",[]))) or "未选卡"
        _field(row, "调用时选择", f'第 {board["turn"]} 轮参考板 · {nums}')
    _field(row, "附件依据", "图片请求记录" if render["recorded"] else "历史项目登记，缺少独立请求快照" if known else "无记录")
    if known:
        for i,c in enumerate(cards,1):
            if c.get("file") and c["file"] not in refs:
                _card(row,c,f'卡 {i} · {c.get("role","参考")}未附',True)
                if c.get("role")=="人物":
                    _field(row, f"人物卡 {i} 的原用途", c.get("shot","")+" · "+c.get("adapt",""))
    placeholder = cast_warning(dict(person_use=mode, prompt=prompt, reason=reason))
    has_cast = any(c.get("role")=="人物" for c in cards)
    if placeholder:
        note = ("人物卡未随图发送。" if has_cast and known and "人物" not in labels else "")+placeholder
        if mode in NO_LIKENESS and not (mode=="替身试位" and "人物" in labels):
            _field(row,"外观对照范围",note)
            if not row["notes"] and known:
                row.update(info=True,badge=mode)
        else:
            row["notes"].append(note)
    elif mode=="对照外观" and known and "人物" not in labels:
        row["notes"].append("要求对照外观，图片请求里未找到人物卡。")
    if re.search("无标.{0,10}占位|商品占位|产品占位",reason+prompt):
        row.pop("info", None)
        row.pop("badge", None)
        row["notes"].append("使用了商品占位图。")
    if prompt:
        if a.get("prompt") and a["prompt"]!=prompt:
            _field(row,"模型最初写的指令",a["prompt"])
        _field(row,"实际生图提示词" if render["recorded"] else "登记的提示词",prompt)
    if render["recorded"] and a.get("prompt"):
        _field(row,"指令核对","模型原文与提交内容一致" if a["prompt"]==prompt else "提交内容与模型原文有差异，可对照上面两段文字")
    related = [f'第 {r["turn"]} 轮 · {VERDICTS.get(r["verdict"],r["verdict"])}' for r in reviews]
    _field(row,"后续自检","、".join(related) or "没有单独登记这张图的自检结论")
    row["links"] = [[board["turn"],"参考板"]] if board.get("turn") else []
    row["links"] += [[r["turn"],"自检"] for r in reviews]
    row["inputs"] = refs


def _validation(name, d):
    """Only explicit preflight diagnostics and tool argument errors qualify."""
    err = str(d["error"])
    if re.search(r"\bvalidation errors? for \w+Arguments\b",err):
        return "工具参数格式不符，未执行"
    if not d.get("no_charge"):
        return ""
    if name=="render_image":
        if "有多张产品图" in err:
            return "该段标记为展示产品，未指定产品卡，未出图"
        if "beats" in err:
            return "没有指定有效的分镜段号，未出图"
        if "cards" in err or "卡号" in err:
            return "未提供有效的参考卡号，未出图"
    if d.get("not_sent"):
        return _short(err)
    return ""


def issue_description(name, a, err):
    if "视频须单独一批" in err:
        return "视频与其他操作需要分批，未提交"
    if name=="develop_reference" and "非空的画面判断" in err and a.get("product_query") and not a.get("work_query"):
        return "补查产品时缺少旧版要求的作品词，未发起搜索"
    if name=="compose" and "Width" in a and "width" not in a and "width" in err:
        return "合成参数大小写不匹配"
    if name=="set_reference_board" and "product_query" in err:
        return "缺少实物图，要求先补查商品"
    if name=="render_image" and "cards" in err and a.get("reference") and not a.get("cards"):
        return "已有延续图，但缺少旧版要求的参考卡号"
    return ""


def _action(call, d, s, renders, review_map, response):
    name = call.get("name","missing").removeprefix("mcp__studio__")
    a = _args(call)
    row = dict(tool=name, title=NAMES.get(name,name), summary="", notes=[], pictures=[], details=[])
    if name=="develop_reference" and d and d.get("not_sent") and d.get("look"):
        name="ask_choice"
        row["title"]=NAMES[name]
        _field(row,"执行情况","已提出两个方向，等选择后再检索制作素材。")
    if d and d.get("not_sent") and d.get("notice") and name in ("render_image","render_video"):
        row.update(held=True,title="等待补充素材",summary=_short(d["notice"]))
        return row
    if name=="reply":
        row["summary"] = _short(response)
        _field(row,"当轮答复",response)
        return row
    if name in ("find_references","develop_reference","inspect_work","search_images","search_videos","search_web","rewatch_film"):
        _search(row,a,d or {})
    if d is None:
        row.update(pending=True,summary="未读到执行结果")
        _field(row, "本次计划", a.get("reason") or a.get("direction"))
        return row
    if d.get("cancelled"):
        row.update(held=True,title="按新意见调整",summary=d.get("notice","本轮未执行"))
        return row
    if d.get("error"):
        err = str(d["error"])
        if "视频须单独一批" in err:
            row["mixedBatch"]=True
            if name=="compose":
                row["target"]=a.get("out") or a.get("Out")
            if name=="render_video":
                row["inputs"]=a.get("images",[])
                row["beats"]=a.get("beats",[])
        if name=="set_reference_board" and "product_query" in err:
            row["needsProductSearch"]=True
        validation = _validation(name,d)
        detail = issue_description(name,a,err) or validation or err.splitlines()[0]
        row["summary"] = _short(detail)
        if validation:
            row.update(validation=True,badge="校验退回")
            if name=="crop_image":
                row["crop"]=(a.get("file") or a.get("File"),a.get("out") or a.get("Out"))
        else:
            row["failed"]=True
        _field(row,"工具反馈",err[:500])
        _field(row,"本轮拟定",a.get("reason") or a.get("direction"))
        if d.get("no_charge"):
            _field(row,"状态","本次工具调用未计费")
        return row
    if name=="load_skill":
        row["summary"]="已读取 "+" · ".join(x for x in (d.get("name"),d.get("chapter")) if x)
    elif name=="ask_choice":
        look=d.get("look",{})
        row["summary"]=_short(look.get("question",""))
        for opt in look.get("options",[]):
            _field(row,opt["label"]+" · "+opt["title"],opt["change"])
        chosen=s.get("project_choices",{}).get(look.get("topic"),{})
        if chosen.get("question_id") and chosen["question_id"]==call.get("call_id"):
            _field(row,"你的选择",chosen["reply"])
    elif name=="study_reference":
        findings = d.get("findings",[])
        row["summary"] = _short(findings[0].get("principle")) if findings else "未选用这批参考"
        for f in findings:
            _field(row,"发现 "+str(f.get("id","")),f.get("work") or f.get("source"))
            for k,label in (("observe","画面依据"),("edit","剪辑"),("camera","机位与运动"),("principle","可借鉴的原则")):
                _field(row,label,f.get(k))
        _field(row,"取舍",d.get("rejected"))
    elif name=="set_reference_board" and d.get("direction_note"):
        note=d["direction_note"]
        row.update(title="复看第一稿",summary="生成前检查创作取舍，暂未出图")
        _field(row,"第一稿",note.get("first"))
        _field(row,"待复核","\n".join(note.get("risks",[])))
    elif name=="set_reference_board" and d.get("board"):
        _board(row,d["board"])
    elif name=="render_image" and d.get("file") in renders:
        r = renders[d["file"]]
        b = next((b for b in s.get("boards",[]) if b["turn"]==r.get("board_turn")), {})
        _image(row,a,r,b,review_map.get(r["file"],[]))
    elif name=="record_review":
        review = d.get("review",a)
        comp = s.get("comparisons",{}).get(review.get("comparison"),{})
        row["comparison"]=review.get("comparison")
        row["summary"] = VERDICTS.get(review.get("verdict"),"自检") + " · " + comp.get("file","")
        _field(row,"创作效果",review.get("impact"))
        if comp.get("repair"):
            _field(row,"返修目标",comp["repair"].get("target"))
            _field(row,"复验结果",review.get("repair_result"))
        for ref in comp.get("direction_check",{}).get("references",[]):
            _field(row,f'第 {ref["beat"]} 段对照片帧',f'{ref["source"]} 图 {ref["number"]} · {ref["effect"]}')
        if comp:
            _field(row,"逐项对照","、".join(f'卡 {c["card"]}' for c in comp.get("checks",[])))
            if comp.get("turn"):
                row["links"]=[[comp["turn"],"被审图片"]]
        for k,label in (("person_check","外观判断"),("difference","实际差异"),("action","决定"),("limit","局限")):
            _field(row,label,review.get(k))
        likeness = comp.get("person_use") not in NO_LIKENESS
        if review.get("limit") or review.get("verdict") in ("limited","revise"):
            revise = review.get("verdict")=="revise"
            unchecked = likeness and review.get("person_check") in ("无法核对","外观不符","外观有偏差")
            row["badge"]="需返修" if revise else "待核对" if unchecked else "有局限"
            if unchecked:
                row["summary"]+=" · 人物外观未核实" if review["person_check"]=="无法核对" else " · 人物外观有偏差"
            if not likeness:
                row["summary"]+=" · "+comp["person_use"]
            if review.get("action"):
                row["summary"]+=" · "+_short(review["action"],58)
            if not revise and not unchecked and review.get("impact")!="方向失效":
                row["info"]=True
            # Older receipts appended a generic identity alert even for a deliberate stand-in.
            # Keep that original receipt under 局限, and lead with the actual revision instead.
            note = review.get("limit") if likeness else review.get("action")
            row["notes"].append(note or "本次自检有局限，详见复核记录。")
        elif likeness and re.search("不验证.{0,8}(艺人|人物|外观)|未核对人物", review.get("difference","")):
            row["notes"].append("自检保留了画面，但未验证人物外观。")
    elif name=="render_video":
        row["inputs"]=a.get("images",[])
        row["beats"]=a.get("beats",[])
        if d.get("deferred"):
            row.update(held=True,title="暂缓视频",summary=f'{a.get("seconds","")} 秒草稿 · 未提交')
        elif d.get("file"):
            row.update(title="取得视频",summary=d["file"])
        for f in a.get("images",[]):
            _picture(row,f,"视频输入 · "+f)
        _field(row,"用途",a.get("reason"))
        _field(row,"参数"," · ".join(str(a[k])+(" 秒" if k=="seconds" else "") for k in ("model","seconds","ratio","resolution","mode") if k in a))
        _field(row,"视频指令",a.get("prompt"))
    elif name=="list_assets":
        row["summary"]=f'项目内已有 {len(d.get("bytes",{}))} 份素材'
    elif name=="crop_image" and d.get("file"):
        row["crop"]=(a.get("file"),a.get("out"))
        row["inputs"]=[a["file"]] if isinstance(a.get("file"),str) else []
        row["derived"]=d["file"]
        _picture(row,d["file"],"裁切结果")
    elif name=="render_three":
        row["summary"]=f'{d.get("renderer","Three.js")} · {d.get("seconds","")} 秒 · {len(a.get("objects",[]))} 个几何体'
        _field(row,"本地素材",d.get("file"))
        _field(row,"回看",f'取得 {d["verified"]["samples"]} 帧' if d.get("verified") else "尚未验证")
    elif name=="edit_timeline":
        row["inputs"]=[c.get("file") for c in a.get("clips",[])]
        row["summary"]=f'{d.get("seconds","")} 秒 · '+("有音轨" if d.get("audio") else "无声")+" · "+str(d.get("file",""))
        for c in a.get("clips",[]):
            _field(row,"剪入素材",f'{c.get("file","")} · {c.get("seconds","")} 秒')
        for layer in a.get("layers") or []:
            label=layer.get("file") or layer.get("text") or layer.get("shape")
            _field(row,"动效图层",f'{label} · {layer.get("start",0)}–{layer.get("end",d.get("seconds"))} 秒 · {len(layer.get("keyframes",[]))} 个关键帧')
        for cue in a.get("audio") or []:
            label=cue.get("file") or (str(cue["tone"])+" Hz" if "tone" in cue else "原声")
            _field(row,"声音",f'{label} · {cue.get("start",0)}–{cue.get("end",d.get("seconds"))} 秒 · 音量 ×{cue.get("gain",1)}')
    elif name=="compose":
        row["target"]=d.get("file")
        row["inputs"]=[layer["file"] for layer in a.get("layers",a.get("Layers",[])) if isinstance(layer,dict) and layer.get("file")]
        _field(row,"合成输入","、".join(row["inputs"]))
    if not row["summary"]:
        row["summary"]=_short(d.get("file") or d.get("notice") or d.get("title") or a.get("file") or a.get("name") or a.get("url") or "已收到工具结果")
    return row


def _connect(rounds):
    """Join only exact file dependencies. Reusing an image is not necessarily a revision."""
    owners = {}
    for r in rounds:
        for a in r["actions"]:
            for f in a.pop("inputs",[]):
                if f in owners:
                    origin, source = owners[f]
                    source.setdefault("links",[]).append([r["turn"],a["title"]])
                    a.setdefault("links",[]).append([origin,"输入图"])
            if file:=a.get("image") or a.get("derived"):
                owners[file]=(r["turn"],a)
            a.pop("crop",None)


def _follow_up(rounds, state, renders):
    """Link a request to its actual follow-up. A search does not verify a product."""
    actions=[(r["turn"],a) for r in rounds for a in r["actions"]]
    reviewed={r["comparison"]:r for r in state.get("reviews",[]) if r.get("comparison")}
    def file_for(a):
        return state.get("comparisons",{}).get(a.get("comparison"),{}).get("file")
    replies={r["turn"] for r in rounds if any(label=="你的反馈" for action in r["actions"]
                                            for label,_ in action["details"])}
    for turn,a in actions:
        if a["tool"]=="reply" and a["summary"].startswith("等待你确认") and turn+1 in replies:
            # A reply is not evidence of consent to a paid operation.
            a.update(info=True,badge="已收到回复",summary=a["summary"].removeprefix("等待你确认").strip(),
                     links=[[turn+1,"你的回复"]])
        if a.get("validation") and a.get("crop") and all(a["crop"]):
            for n,b in actions:
                if (n>turn and b.get("crop")==a["crop"] and b.get("derived")
                        and b["derived"] in (a["crop"][1],"output/"+str(a["crop"][1]))):
                    a.update(resolved=True,badge="已纠正",resolution=f'第 {n} 轮已更正参数并裁出 {b["derived"]}。')
                    a.setdefault("links",[]).append([n,"裁切结果"])
                    break
        if a.get("mixedBatch"):
            for n,b in actions:
                if n<=turn or b["tool"]!=a["tool"] or b.get("failed") or b.get("pending") or b.get("validation"):
                    continue
                same_output=a.get("target") and a["target"]==b.get("target")
                same_clip=(a.get("inputs") and a["inputs"]==b.get("inputs") and a.get("beats")==b.get("beats"))
                if same_output or same_clip:
                    label="视频草稿已暂缓，未提交" if b.get("held") else b["title"]
                    a.update(resolved=True,badge="已分批",resolution=f"第 {n} 轮已分开处理，{label}。")
                    a.setdefault("links",[]).append([n,"分批结果"])
                    break
        if a.get("needsProductSearch"):
            for n,b in actions:
                if n>turn and "productCount" in b:
                    result="候选仍需核对" if b["productCount"] else "仍缺实物图"
                    a.update(resolved=True,badge="已补查",resolution=f"第 {n} 轮已补查商品，{result}。")
                    a.setdefault("links",[]).append([n,"商品检索结果"])
                    break
        if a.get("productCount")==0:
            for n,b in actions:
                if n>turn and b.get("productSelected"):
                    a.update(resolved=True,badge="已补图",resolution=f"第 {n} 轮已选用带附件的实物卡。")
                    a.setdefault("links",[]).append([n,"商品依据"])
                    break
        review=reviewed.get(a.get("comparison"),{})
        if review.get("verdict")!="revise" or review.get("turn")!=turn:
            continue
        original=file_for(a)
        before=renders.get(original,{})
        if not before.get("beats") or not before.get("board_turn"):
            continue
        for n,b in actions:
            if n<=turn or not b.get("comparison"):
                continue
            check=reviewed.get(b["comparison"],{})
            after=renders.get(file_for(b),{})
            if (check.get("turn")!=n
                    or not turn < (after.get("turn") or 0) < n
                    or before["board_turn"]!=after.get("board_turn") or before["beats"]!=after.get("beats")
                    or not after.get("known") or original not in after.get("references",[])):
                continue
            pair=state["comparisons"][b["comparison"]]
            if (check.get("verdict")=="keep" and not b["notes"] and not check.get("limit")
                    and check.get("person_check") not in ("无法核对","外观不符","外观有偏差")):
                badge,outcome="已处理","保留 "+after["file"]
            elif (pair.get("repair") or {}).get("before")==original and check.get("repair_result"):
                # The requested iteration happened. Do not imply the new shot passed.
                badge="已返修"
                outcome=f'返修目标{check["repair_result"]}，新稿{VERDICTS.get(check.get("verdict"),"待评估")}'
            else:
                continue
            a.update(resolved=True,badge=badge,
                     resolution=f'第 {after["turn"]} 轮用原图重做同段画面，第 {n} 轮复核 · {outcome}。')
            a.setdefault("links",[]).extend([[after["turn"],"修改稿"],[n,"复核结论"]])
            break


def _model_receipt(item):
    """Only show recorded inference settings. A pending request has no returned model yet."""
    def identifier(value):
        return (isinstance(value, str) and not value.lower().startswith("sk-")
                and re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,200}", value))

    requested = item.get("requested_model")
    if not identifier(requested):
        return []
    parts = ["请求 " + requested]
    if identifier(item.get("returned_model")):
        parts.append("回执 " + item["returned_model"])
    if identifier(item.get("effort")):
        parts.append("推理深度 " + item["effort"])
    elif "effort" in item and item["effort"] is None:
        parts.append("未指定推理深度")
    return [["对话模型", " · ".join(parts)]]


def _guidance(trace):
    """Render only the local request receipt. An available method is not proof of adoption."""
    labels = {"scout-creative-references":"寻找专业参考", "tvc-direction":"广告导演",
              "visual-direction":"视觉与美术", "ai-production":"AI 影像制作", "review-frame":"作品审查"}
    fields = []
    for origin, label in (("auto","自动加载"),("manual","模型主动加载")):
        values = []
        for part in trace.get("skills",[]):
            if part.get("origin") == origin:
                name = part["name"]
                chapter = part.get("chapter")
                values.append(labels.get(name,name)+(" · "+chapter if chapter else "")+"（"+name+"）")
        if values:
            fields.append([label,"、".join(values)])
    if trace.get("characters"):
        length=f'常驻 {trace["base"]} 字符，本轮共 {trace["characters"]} 字符（含 Skill 与任务提示）'
        fields.append(["系统提示词",length])
    return fields


def visual_choices(state):
    """Only previews shown by this project's ask_look can outlive its current choice."""
    calls, looks = set(), {}
    for item in state.get("items", []):
        call = item.get("call_id")
        if not isinstance(call, str) or not call:
            continue
        if item.get("type") == "function_call" and item.get("name") == "ask_look":
            calls.add(call)
        elif item.get("type") == "function_call_output" and call in calls:
            calls.remove(call)
            try:
                look = json.loads(item["output"])["look"]
                options = look["options"]
                if (isinstance(options, list) and 2 <= len(options) <= 4
                        and all(re.fullmatch("[a-f0-9]{64}", opt["key"])
                                and isinstance(opt["title"], str)
                                and isinstance(opt["change"], str) for opt in options)):
                    looks[call] = look
            except (KeyError, ValueError, TypeError):
                continue
    return looks


def _pool_action(look):
    """A pool is shown after its search, without claiming another model call."""
    answer = look.get("answer") or {}
    picked = answer.get("picks", [])
    opts = look.get("options", [])
    kind = opts[0].get("kind") if opts else ""
    row = dict(tool="reference_pool", title="选择" + (kind or "参考"),
               summary=_short(look.get("question")), notes=[], pictures=[], details=[])
    _field(row, "提问", look.get("question"))
    for i, opt in enumerate(opts, 1):
        label = f'{i} · {opt.get("title", "")}' + (" · 已选" if i in picked else "")
        _field(row, label, opt.get("change"))
        frames = opt.get("frames") or [opt.get("key")]
        for j, key in enumerate(frames, 1):
            caption = label + (f" · 画面 {j}" if len(frames) > 1 else "")
            _picture(row, key, caption, ref=True)
    if picked:
        _field(row, "你的选择", "、".join(f'第{i}项 {opts[i-1]["title"]}' for i in picked
                                         if type(i) is int and 1 <= i <= len(opts)))
    _field(row, "你的回复", answer.get("reply"))
    return row


def history(root, state, details, *, include_looks=False):
    renders = {r["file"]:r for r in details}
    reviews = {}
    for r in state.get("reviews",[]):
        comp = state.get("comparisons",{}).get(r.get("comparison"),{})
        if comp.get("file"):
            reviews.setdefault(comp["file"],[]).append(r)
    repeat = 0
    seen = set()
    for row in state.get("renders",[]):
        if row["file"] in renders:
            renders[row["file"]]["board_turn"]=row.get("board_turn")
            if row.get("beats"):
                key = row.get("board_turn"),tuple(sorted(row["beats"]))
                repeat += key in seen
                seen.add(key)
    rounds = []
    receipts = {int(p.stem[5:]):p for p in root.glob("turn-*.json") if re.fullmatch(r"turn-\d+",p.stem)}
    committed = state.get("turn",0)
    pending = state.get("pending_video") or {}
    submitted = bool(pending and any(root.glob(f'v{pending["turn"]:02}-*.json')))
    waiting_images = (root/"pending.json").is_file()
    feedback = {}
    looks = visual_choices(state) if include_looks else {}
    video_calls = {}
    outcomes = {}
    user_text = ""
    for entry in state.get("items",[])[1:]:
        if entry.get("role")=="user" and isinstance(entry.get("content"),str) and not entry["content"].startswith("我的参考素材"):
            user_text=entry["content"].split("\n用户附带的素材文件名")[0][:1000]
        if not entry.get("call_id"):
            continue
        if entry.get("type")=="function_call":
            if user_text:
                feedback[entry["call_id"]]=user_text
                user_text=""
            if entry.get("name")=="render_video":
                video_calls[entry["call_id"]]=entry
        if entry.get("type")=="function_call_output" and entry["call_id"] in video_calls:
            try:
                outcomes[entry["call_id"]]=json.loads(entry.get("output",""))
            except (ValueError,TypeError):
                pass
    for n in sorted(set(range(1, committed+1)) | set(receipts)):
        item = (_read(receipts[n]) if n in receipts else None) or {}
        output = item.get("output") or []
        calls = [x for x in output if x.get("type")=="function_call"]
        if pending.get("turn")==n and pending.get("calls"):
            calls=pending["calls"]
        text = "\n".join(b.get("text","") for x in output if x.get("type")=="message" for b in x.get("content",[]))
        if n not in receipts and (root/f"tool-{n:02}-01.json").is_file():
            # A locally restored video draft has a tool result but no additional model call.
            calls = [{"name":"render_video","arguments":"{}"}] if any(
                r.get("turn")==n for k in ("video_clips","deferred_videos") for r in state.get(k,[])) else []
        actions = []
        for i,call in enumerate(calls,1):
            result = _read(root/f"tool-{n:02}-{i:02}.json")
            data = result[0] if isinstance(result,list) and result and isinstance(result[0],dict) else None
            if call.get("name")=="render_video" and n<=committed:
                call=video_calls.get(call.get("call_id"),call)
                if data is None:
                    data=outcomes.get(call.get("call_id"))
            action=_action(call,data,state,renders,reviews,"")
            if look := looks.get(call.get("call_id")):
                action.pop("pending", None)
                action["summary"] = _short(look.get("question") or "比较参考图与拍法")
                for j, opt in enumerate(look["options"]):
                    label = f'{chr(65+j)} · {opt["title"]}'
                    _picture(action, opt["key"], label, ref=True)
                    _field(action, label, opt["change"])
            if action.get("pending") and action["tool"]=="render_video" and pending.get("turn")==n:
                plans = pending.get("plans",[])
                if i<=len(plans):
                    plan=plans[i-1]
                    files=[f["file"] for f in plan.get("inputs",[]) if f.get("file")]
                    action["inputs"]=files
                    for file in files:
                        _picture(action,file,"拟用素材 · "+file)
                    _field(action,"草稿提示词",plan.get("prompt"))
                    action["summary"]=f'片段 {i} · {plan.get("seconds","—")} 秒 · {len(files)} 份拟用素材'
                    if i-1 in pending.get("deferred",[]):
                        action.update(held=True,pending=False)
                    elif submitted:
                        action.update(badge="核对进度")
                    else:
                        action.update(approval=True,badge="待授权")
            elif (action.get("pending") and action["tool"]=="render_image" and waiting_images
                  and n==committed+1 and i in state.get("pending_slots",[i])):
                action.update(approval=True,badge="待授权",summary="图片尚未提交")
            if call.get("call_id") in feedback:
                action["details"].insert(0,["你的反馈",feedback[call["call_id"]]])
            actions.append(action)
        if not calls:
            row=_action({"name":"reply" if text else "missing"},None,state,renders,reviews,text)
            if not text and item.get("status") in ("failed","cancelled","canceled","expired","incomplete"):
                row.update(failed=True,summary="模型没有完成本轮回复")
            actions.append(row)
        # Keep the receipt on the actual model action, even if an earlier
        # user-supplied pool gets inserted before it for chronological display.
        metadata = _model_receipt(item)
        if item.get("guidance"):
            metadata.extend(_guidance(item["guidance"]))
        actions[0]["details"][0:0] = metadata
        if include_looks:
            for look in state.get("pool_history", []):
                # Multiple uploads can trigger a choice before the very first model call.
                if n == 1 and look.get("turn") == 0:
                    actions.insert(0, _pool_action(look))
                elif look.get("turn") == n:
                    actions.append(_pool_action(look))
        seconds = None
        if item.get("finished") and item.get("started"):
            seconds = max(0,round(item["finished"]-item["started"],1))
        rounds.append(dict(turn=n,actions=actions,seconds=seconds,model=n in receipts))
    _follow_up(rounds,state,renders)
    _connect(rounds)
    failed = sum(any(a.get("failed") for a in r["actions"]) for r in rounds)
    open_errors=sum(any(a.get("failed") and not a.get("resolved") for a in r["actions"]) for r in rounds)
    validations=sum(any(a.get("validation") for a in r["actions"]) for r in rounds)
    open_validations=sum(any(a.get("validation") and not a.get("resolved") for a in r["actions"]) for r in rounds)
    notice = ""
    if pending:
        count=sum(i not in pending.get("deferred",[]) for i in range(len(pending.get("plans",[]))))
        notice = "视频已有提交记录，请核对任务状态" if submitted else (
            f"本批 {count} 段视频待一次授权，尚未提交" if count else "视频草稿尚未提交")
    elif waiting_images:
        notice = "有待处理的图片请求"
    elif state.get("material_gap"):
        notice=state["material_gap"]["reason"]
    elif state.get("video_gap"):
        notice = state["video_gap"]
    return dict(rounds=rounds,models=len(receipts),failed=failed,openErrors=open_errors,images=len(renders),reviews=len(state.get("reviews",[])),
                validations=validations,openValidations=open_validations,
                repeated=repeat if seen else None,
                videos=len(state.get("video_clips",[])),notice=notice)
