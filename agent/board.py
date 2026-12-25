"""Project-scoped reference board. Only previously seen, traceable pixels are eligible."""

import json
from react_agent import vision
from project import src, preview

SET = "set_reference_board"
COMPARE = "compare_frame"
REVIEW = "record_review"
NAMES = {SET, COMPARE, REVIEW}
PLATE_LAYERS = ("场景底板", "纯文字底板")


def field(description, kind="string"):
    return {"type": kind, "description": description}


def obj(fields):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": fields,
        "required": list(fields),
    }


def fn(name, description, **fields):
    return {
        "type": "function",
        "name": name,
        "strict": True,
        "description": description,
        "parameters": obj(fields),
    }


CARD = {
    "source": field("已返回并看过的图片或帧的 evidence_id，如 E02-05"),
    "number": field("该回执中从 1 开始的画面序号", "integer"),
    "shot": field("哪一镜或哪段要用"),
    "observe": field("参考中可指认的动作、空间、色彩或光影依据"),
    "adapt": field("把哪项特征改成什么本片画面要求"),
    "exclude": field("哪些细节不能或不宜照搬"),
    "check": field("在缩略图或实际画面上怎么检查效果"),
}
TOOLS = [
    fn(
        SET,
        "根据本项目已看到的画面建立或整体替换参考板，先选择最重要的视觉依据。保留历史。不能用正文、未打开视频或自己生成的图充当外部参考。",
        direction=field("导演的视觉主张，点明服务哪段故事"),
        cards={"type": "array", "items": obj(CARD), "minItems": 1, "maxItems": 6},
    ),
    fn(
        COMPARE,
        "重新并排查看参考板与实际成图，可加返工前版。结果返回后再判断。首张图和分镜总览有参考板时会自动对照。",
        file=field("本项目成图相对路径"),
        before=field("旧版成图路径，无则传空字符串"),
        numbers={
            "type": "array",
            "items": {"type": "integer"},
            "maxItems": 6,
            "description": "参考板序号，从1开始。空数组查看全部",
        },
    ),
    fn(
        REVIEW,
        "只提交此前实际看过的 C 编号对照结果。判断视觉差距和下一步，修改需另外调用制作工具。",
        comparison=field("之前轮次已收到的 comparison_id，如 C05-01"),
        verdict={"type": "string", "enum": ["keep", "revise", "limited"]},
        difference=field("点名参考和成图在观感、表演、品牌信息上的具体差异和影响"),
        action=field("保留理由或具体修改及复验。说清仍无法验证的部分"),
    ),
]


def require_text(data, fields):
    if not isinstance(data, dict) or any(
        not isinstance(data.get(k), str) or not data[k].strip() for k in fields
    ):
        raise ValueError("请填写具体、非空的画面判断")


def select(state, args, turn):
    require_text(args, ["direction"])
    cards = args.get("cards")
    if not isinstance(cards, list) or not 1 <= len(cards) <= 6:
        raise ValueError("参考板一次选 1 至 6 张")
    selected = []
    for card in cards:
        require_text(card, CARD.keys() - {"number"})
        source = card["source"]
        item = state.get("evidence", {}).get(source)
        n = card.get("number")
        if (
            not item
            or item["turn"] >= turn
            or type(n) != int
            or not 1 <= n <= len(item.get("visuals", []))
        ):
            raise ValueError(
                f"{source} 第 {n} 张不可选。请用之前轮次检索或用户素材实际回传的画面及序号"
            )
        key = item["visuals"][n - 1]
        vision.preview_bytes(key)
        if any(c["key"] == key for c in selected):
            raise ValueError("同一画面请合并用途")
        selected.append({**{k: card[k] for k in CARD}, "key": key})
    return {"turn": turn, "direction": args["direction"], "cards": selected}


def index_source(state, identifier, call, pics):
    if not pics:
        return
    name = call["name"]
    args = json.loads(call["arguments"])
    if name in {"find_references","inspect_work","develop_reference","user_media","search_videos","search_images", "browse_page","rewatch_film"} or (
        name
        in {
            "view_image",
            "mcp__studio__inspect_image",
            "mcp__studio__video_view",
            "mcp__studio__video_overview",
            "mcp__studio__extract_frame",
            "mcp__studio__detect_cuts",
            "mcp__studio__pdf_page",
        }
        and str(args.get("file", "")).startswith("assets/")
    ):
        state["evidence"][identifier]["visuals"] = [p[1] for p in pics]


def _direction_check(state, board, beats, pics, cid):
    """Review the planned moment against its own sources, never as render inputs."""
    timeline = board.get("film_beats", [])
    indexes = sorted({n for n in beats if type(n) is int and 1 <= n <= len(timeline)})
    if not indexes or not any("finding" in timeline[n - 1] for n in indexes):
        return
    import director_study

    findings = director_study.prior(state) if state.get("ref") else {}
    selected = {c["key"] for c in board["cards"]}
    seen = {key for _, key in pics}
    references = []
    goals = []
    # A closing frame may also serve the preceding action. Give the resolution
    # first claim on the two extra frames, even if the same production cards recur.
    for n in reversed(indexes):
        row = timeline[n - 1]
        goals.append(dict(beat=n, target=row["adapt"], transfer=row.get("transfer", "")))
        fields = ("edit_from", "finding", "camera_from") if n == len(timeline) else (
            "finding", "edit_from", "camera_from")
        for field in fields:
            fact = findings.get(row.get(field))
            if not fact or len(references) == 2 or any(r["finding"] == fact["id"] for r in references):
                continue
            frames = list(zip(fact["frames"], fact["keys"]))
            if n == len(timeline):
                frames.reverse()
            # Prefer a specific frame already chosen by the director on this board.
            for number, key in sorted(frames, key=lambda pair: pair[1] not in selected):
                if key not in seen:
                    try:
                        vision.preview_bytes(key)
                    except (OSError, ValueError):
                        continue
                    pics.append([f"{cid} 第{n}段 · 发现{fact['id']} · {fact['source']} 图{number}", key])
                    seen.add(key)
                references.append(dict(beat=n, finding=fact["id"], source=fact["source"],
                                       number=number, effect=fact["effect"]))
                break
    creative = board.get("creative", {})
    fields = ["signature", "styling"]
    if indexes[-1] == len(timeline):
        fields.append("payoff")
    return dict(beats=indexes, goals=goals[::-1], references=references,
                creative={k: creative[k] for k in fields if creative.get(k)},
                prompt="先看成图能让人读出什么，再对照本段应有的观感和表演。若调度、造型或空间让关键变化消失，先重做设计。静帧不能证实节奏与运动。")


def compare(root, board, turn, i, filename, before="", numbers=(), *, state=None, beats=(), layer=None):
    if not board:
        raise ValueError("尚未选图，请先建立参考板")
    plate = layer in PLATE_LAYERS
    numbers = list(dict.fromkeys(numbers))
    if not numbers and not plate:
        numbers = list(range(1, len(board["cards"]) + 1))
    if any(type(n) != int or not 1 <= n <= len(board["cards"]) for n in numbers):
        raise ValueError("参考板序号无效")
    cid = f"C{turn:02}-{i:02}"
    pics = []
    checks = []
    for n in numbers:
        card = board["cards"][n - 1]
        if plate and card.get("role") != "场景":
            continue
        vision.preview_bytes(card["key"])
        pics.append([f"{cid} 参考板第 {n} 张 · " + card["shot"], card["key"]])
        check=card["check"]
        if card.get("role")=="产品":
            check+=" 对照实物核查可见轮廓、拼接线、颜色和部件，错款需改，遮挡或分辨率不足的细节标明待核。"
        checks.append({"card": n, "apply": card["adapt"], "check": check})
    direction = None if plate else _direction_check(state or {}, board, beats, pics, cid)
    for f in [before, filename] if before else [filename]:
        if not isinstance(f, str) or not (
            f.startswith("image-") or f.startswith("output/")
        ):
            raise ValueError("请指定实际生成的项目图片")
        pics.append(
            [
                f"{cid} " + ("待审" if f == filename else "修改前") + " · " + f,
                vision.cache_preview(preview(src(root, f))),
            ]
        )
    data = {
        "comparison_id": cid,
        "turn": turn,
        "board_turn": board["turn"],
        "file": filename,
        "before": before,
        "checks": checks,
        "next": "对比所附真实画面，下一轮用 record_review 留下差异、取舍和改法。",
    }
    if direction:
        data["direction_check"] = direction
    if plate:
        data.update(layer=layer,next="用 record_review 检查空景的空间、光线和合成留位。仅验收背景，人物与商品须在合成后另核。")
    elif board.get("development"):
        d=board["development"]
        if not direction and not any(p[1]==d["key"] for p in pics):
            pics.insert(0,["主参考 · 只对照设计作用",d["key"]])
        data["transfer_check"]=dict(effect=d["test"],avoid=d["drop"],
            prompt="检查目标作用是否还看得见，有没有复制原作情境。若不成立，说明哪处调度需要改。")
    return data, pics


def active_boards(state):
    return [
        b for b in state.get("boards", []) if b["turn"] > state.get("revised_at", 0)
    ]


def stage(root, state, calls):
    results = {}
    turn = state["turn"] + 1
    for i, c in enumerate(calls, 1):
        name = c["name"]
        if name not in NAMES:
            continue
        try:
            a = json.loads(c["arguments"])
            boards = active_boards(state)
            if name == SET:
                if sum(x["name"] == SET for x in calls) > 1:
                    raise ValueError("一次提交一块完整参考板，多张图放在 cards 内")
                if state.get("ref",{}).get("autonomous"):
                    import visual_plan
                    b=visual_plan.save(root,state,a,turn)
                    results[i]=(dict(board=b, next="方案已展示，可随反馈修订。制作卡的 file 可用作实际附件，视频草稿需另行确认。"),[])
                    continue
                b = select(state, a, turn)
                if state.get("ref",{}).get("enabled"):
                    import reference
                    reference.enrich(state,b,a,root=root)
                notice = "按镜头选择卡号。带 file 的制作卡会作为图片附件发送。无文件的卡只使用文字要求。"
                if b.get("film_beats") and "camera" in b["film_beats"][0]:
                    notice = ("分镜已保存。生图只写本镜的一个瞬间。延续图先编号，再按所选卡号顺序追加有文件的卡，"
                              "去重后合计最多四张。请自行写出实际附件用途。原理卡只供你借鉴，不向图片模型追加文字。")
                    if state.get("video",{}).get("required"):
                        notice+=" 视频单独选择输入。按段核对制作卡，给 images 传文件路径，或使用已验证并承接这些依据的关键帧。"
                results[i] = (
                    {
                        "board": b,
                        "next": notice,
                    },
                    [],
                )
            elif name == COMPARE:
                render = next((r for r in reversed(state.get("renders", [])) if boards
                               and r.get("board_turn") == boards[-1]["turn"] and r["file"] == a["file"]), {})
                results[i] = compare(
                    root,
                    boards[-1] if boards else None,
                    turn,
                    i,
                    a["file"],
                    a["before"],
                    a["numbers"],
                    state=state,
                    beats=render.get("beats", []),
                    layer=render.get("layer"),
                )
            else:
                require_text(a, ["comparison", "difference", "action"])
                cid = a["comparison"]
                if (
                    cid not in state.get("comparisons", {})
                    or state["comparisons"][cid]["turn"] >= turn
                ):
                    raise ValueError("没有已回传的对照编号，需先看实际对照")
                if a.get("verdict") not in ("keep", "revise", "limited"):
                    raise ValueError("请明确保留、修改或暂时受限")
                mode=state["comparisons"][cid].get("person_use")
                if mode=="替身试位" or (mode=="对照外观" and a.get("person_check")!="外观符合"):
                    if a["verdict"]=="keep":
                        a["verdict"]="limited"
                    a["limit"]=("替身试位仅用于检查构图和动作，不能确认正式人物外观。"
                                if mode=="替身试位" else
                                "构图可单独评价，人物外观未通过核对。请先解决差异或向用户说明仍是试稿。")
                results[i] = ({"review": {**a, "turn": turn}}, [])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            results[i] = ({"error": str(exc)[:230]}, [])
    return results


def observe(root, state, calls, results, turn):
    for c, (data, _) in zip(calls, results):
        if c["name"] == SET and "board" in data:
            state.setdefault("boards", []).append(data["board"])
        if c["name"] == REVIEW and "review" in data:
            state.setdefault("reviews", []).append(data["review"])
    if not active_boards(state):
        return results
    selected = state["boards"][-1]
    comparisons = state.setdefault("comparisons", {})
    out = []
    for i, (call, (data, pics)) in enumerate(zip(calls, results), 1):
        name = call["name"]
        if name == COMPARE and "comparison_id" in data:
            comparisons[data["comparison_id"]] = {**data, "pixels": pics}
        if (
            name in {"render_image", "mcp__studio__contact_sheet"}
            and isinstance(data, dict)
            and data.get("file")
            and pics
        ):
            last = state.get("reviews", [])
            redo = last[-1] if last and last[-1]["verdict"] == "revise" else None
            seen = [
                x for x in comparisons.values() if x["board_turn"] == selected["turn"]
            ]
            retry = redo and not any(x["turn"] >= redo["turn"] for x in seen)
            args=json.loads(call["arguments"]) if state.get("ref") else {}
            nums=args.get("cards",[])
            beats=args.get("beats",[])
            mode=args.get("person_use")
            import direction
            repair=direction.repair_target(state,selected,args)
            reviewed={q["card"] for x in seen for q in x["checks"]}
            covered={n for x in seen for n in x.get("direction_check",{}).get("beats",[])}
            fresh = any(type(n) is int and n not in covered and 1 <= n <= len(selected.get("film_beats",[]))
                        and "finding" in selected["film_beats"][n-1] for n in beats)
            if not seen or fresh or retry or repair or set(nums)-reviewed or name == "mcp__studio__contact_sheet" or mode in ("对照外观","替身试位") or args.get("layer") in PLATE_LAYERS:
                try:
                    result, pair = compare(root, selected, turn, i, data["file"],numbers=nums,
                                           before=repair["before"] if repair else "", state=state, beats=beats,
                                           layer=args.get("layer"))
                    if repair:
                        result["repair"]=repair
                        result["next"]+=" 把返修目标和最新成图逐项对照，人数、朝向、位置按可见画面实际核对。"
                    if mode:
                        result["person_use"]=mode
                    if mode=="对照外观":
                        result["next"]+=" 对照人物卡核实可见的面部特征，按本片已定造型和商品卡核对妆发与穿搭。脸太小或受遮挡时标为无法核对。"
                    elif mode=="替身试位":
                        result["next"]+=" 仅验证构图与走位。替身图不能作为人物外观通过的依据。"
                    comparisons[result["comparison_id"]] = {**result, "pixels": pair}
                    data = {**data, "comparison": result}
                    pics = pair
                except (ValueError, OSError) as exc:
                    data = {**data, "comparison_error": str(exc)[:120]}
        out.append((data, pics))
    return out
