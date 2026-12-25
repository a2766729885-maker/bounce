"""Project-local execution decisions. Only completed tool receipts count as evidence."""

import json

TOOL = "assess_decision"
MODES = {"investigate": "待研究", "apply": "应用依据", "experiment": "试做验证"}
FIELDS = {
    "concept": "已选创意，写清画面里发生什么。沿用时用相同简称",
    "question": "这个创意带来的具体执行难点，什么决定会影响成败",
    "basis": "已有依据、缺口或取舍。若直接试做，说明为何不再检索",
    "choice": "准备查什么，或哪些画面、镜头和素材决定因依据而改变",
    "verify": "样片中能观察到的通过条件，或失败时怎样改",
}
PROPS = {
    "mode": {"type": "string", "enum": list(MODES)},
    **{k: {"type": "string", "description": v} for k, v in FIELDS.items()},
    "evidence": {
        "type": "array",
        "items": {"type": "string"},
        "description": "引用之前工具返回的 evidence_id 数组，如 E03-02。无则 []。在 basis 写明具体图号或段落",
    },
}
DEFINITION = dict(
    type="function",
    name=TOOL,
    strict=True,
    description="保存本项目的简短制作决定。investigate 提出待研究的难点，apply 根据已读资料或看过的画面落实决定，experiment 说明为何可直接做小样及验收方法。只记录，不发起搜索、不收费。",
    parameters=dict(
        type="object",
        properties=PROPS,
        required=list(PROPS),
        additionalProperties=False,
    ),
)


def evidence_type(name, data, pics):
    if not isinstance(data, dict) or data.get("error") or data.get("look"):
        return None
    if name in ("find_references","inspect_work","develop_reference","user_media","rewatch_film") or (name=="search_videos" and "works" in data):
        return data["level"] if pics else "线索"
    if name in ("search_videos", "search_web"):
        if not data.get("sources"):
            return None
        if name == "search_web" and (data.get("summary") or "").strip():
            return "检索摘要"
        return "线索"
    if name in ("read_page", "find_in_page", "browse_page"):
        if (data.get("excerpt") or data.get("text") or "").strip():
            return "网页正文"
        if (data.get("summary") or "").strip():
            return "网页摘要"
        if pics:
            return "页面截图"
    if name == "search_images" and pics:
        return "参考图"
    if name == "view_image" and pics:
        return "项目图片"
    if name.startswith("mcp__studio__") and pics:
        return (
            "视频抽帧"
            if name.split("__")[-1]
            in ("detect_cuts", "video_view", "video_overview", "extract_frame")
            else "项目画面"
        )
    return None


def tag(state, turn, index, call, result):
    """Add a stable receipt id to the context only after the entire batch returns."""
    name=call["name"]
    data, pics = result
    kind = evidence_type(call["name"], data, pics)
    if not kind:
        return result
    args = json.loads(call["arguments"])
    key = f"E{turn:02}-{index:02}"
    topic = next(
        (args[k] for k in ("query", "url", "file", "out") if args.get(k)), call["name"]
    )
    state.setdefault("evidence", {})[key] = dict(
        turn=turn, kind=kind, topic=topic, frames=len(pics)
    )
    if name in ("find_references","inspect_work","develop_reference","user_media","search_images","search_videos","rewatch_film"):
        state["evidence"][key].update(media=data.get("images",[]),topic=args.get("question",topic))
    elif name=="view_image" and args.get("file","").startswith("assets/"):
        state["evidence"][key]["media"]=[dict(file=args["file"],level="项目图片")]
    import board

    board.index_source(state, key, call, pics)
    return {**data, "evidence_id": key, "evidence_type": kind}, pics


def assess(state, args, turn):
    if not isinstance(args, dict) or args.get("mode") not in tuple(MODES):
        return {"error": "请选择 investigate、apply 或 experiment"}
    mode = args["mode"]
    for key in FIELDS:
        if not isinstance(args.get(key), str) or not args[key].strip():
            return {"error": f"请补充 {key} 对应的简短决定"}
    ids = args.get("evidence")
    if not isinstance(ids, list) or not all(isinstance(k, str) for k in ids):
        return {"error": "请使用 evidence_id 列表"}
    index = state.get("evidence", {})
    if any(k not in index or index[k]["turn"] >= turn for k in ids):
        return {
            "error": "只能引用此前轮次实际返回的 evidence_id，不能预先引用同批资料。"
        }
    used = [k for k in dict.fromkeys(ids) if index[k]["kind"] != "线索"]
    if mode == "apply" and not used:
        return {
            "error": "只有链接或缺少有效资料。请打开来源、查看素材，或明确选择 experiment 试做。"
        }
    entry = {k: args[k] for k in (*FIELDS, "mode")}
    entry.update(turn=turn, evidence=used)
    return {
        "decision": entry,
        "status": MODES[mode],
        "next": "按难点查阅资料，看到结果后再应用。"
        if mode == "investigate"
        else "用具体选择指导制作，按验收条件复看。",
    }


def active(state):
    return [
        d for d in state.get("decisions", []) if d["turn"] > state.get("revised_at", 0)
    ]


def prepare(state, calls):
    """Assess calls using only earlier results. Defer a premature image batch once."""
    turn = state["turn"] + 1
    staged = {}
    events = active(state)
    latest = events[-1] if events else None
    for i, call in enumerate(calls, 1):
        if call["name"] == TOOL:
            try:
                result = assess(state, json.loads(call["arguments"]), turn)
            except ValueError:
                result = {"error": "决策参数需为 JSON"}
            staged[i] = (result, [])
            latest = result.get("decision")
    images = [i for i, c in enumerate(calls, 1) if c["name"] == "render_image"]
    if not images or state["used"] or state.get("reminder_turn"):
        return staged
    ready = latest and latest["mode"] in ("apply", "experiment")
    if not ready:
        why = (
            "尚无已落实的视觉或制作决定"
            if not latest
            else "尚待研究：" + latest["question"]
        )
        note = (
            why
            + "。本批图片未提交、不占出图次数。请结合已定创意检查缺口，查阅相关作品或资料后用 assess_decision 落实决定；已有依据或更适合试做时说明理由与验收方法即可。仅提醒这一次，可自行重新提出生图。"
        )
        for i in images:
            staged[i] = ({"deferred": True, "notice": note}, [])
    return staged


def record(state, turn, calls, results):
    for call, (data, _) in zip(calls, results):
        if not isinstance(data, dict):
            continue
        if call["name"] == "render_image" and data.get("deferred"):
            state["reminder_turn"] = turn
        if call["name"] == TOOL and "decision" in data:
            state.setdefault("decisions", []).append(data["decision"])
