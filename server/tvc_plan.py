"""Project the current creative decisions into a read-only production plan."""
import re


_LEGACY_BASIS = {"产品": "subject", "人物": "cast", "场景": "setting", "美术": "lighting"}


def _design_sources(card):
    # Explicit links describe the design decisions this card actually supports.
    # [] deliberately assigns none. Only older cards have no basis field.
    if "basis" in card:
        return card["basis"] if isinstance(card["basis"], list) else ()
    return (_LEGACY_BASIS.get(card.get("role")),)


def _excerpt(text, pattern):
    """Older boards only have prose. Quote a whole sentence or leave the field empty."""
    return next((part.strip() for part in re.split(r"(?<=[。！？])|\n", text)
                 if re.search(pattern, part)), "")


def production_plan(state):
    board = state.get("pending_board") or (state.get("boards") or [{}])[-1]
    turn = board.get("turn", 0)
    if not state.get("ref", {}).get("film") or turn <= state.get("revised_at", 0):
        return None

    beats = board.get("film_beats") or []
    direction = board.get("direction", "")
    insight = board.get("insight", "").split("\n实物依据 ·", 1)[0]
    timing = (board.get("planned_timing") or board.get("timing", "")).split("\n\n", 1)[0]
    design = board.get("design") or {}
    product = board.get("product", "")
    cards = board.get("cards", [])
    basis = {key: dict(cards=[]) for key in ("subject", "cast", "setting", "lighting", "sound", "timing")}
    suggestions = {}
    for index, card in enumerate(cards, 1):
        for field in basis:
            if field in _design_sources(card):
                basis[field]["cards"].append(index)
                suggestions[field] = card.get("adapt", "")
    concept = product.startswith("仅示意")
    subject = suggestions.get("subject") if concept or product in ("", "无") else product
    if not design:
        # Never present a discarded early proposal as the final set or casting.
        opening = beats[0].get("adapt", "") if beats else ""
        design = dict(
            cast=suggestions.get("cast") or _excerpt(direction, r"演员|模特|表演|出镜|露脸|选角"),
            setting=suggestions.get("setting") or _excerpt(opening, r"空间|场地|人物在|背景|置景|室内|室外")
                    or _excerpt(opening, r"景|环境"),
            lighting=suggestions.get("lighting") or _excerpt(insight, r"光线|侧光|逆光|暖光|冷光|光源|色调|明暗|对比度")
                     or _excerpt(insight, r"光"),
            sound=suggestions.get("sound") or _excerpt(timing, r"声|音|配乐|听"),
        )
        if design["cast"] and direction.endswith(design["cast"]) and direction != design["cast"]:
            direction = direction.removesuffix(design["cast"]).rstrip()
    overview = {k: design.get(k, "") for k in ("cast", "setting", "lighting", "sound", "open")}
    overview["subject"] = design.get("subject") or subject or ""
    renders = [r for r in state.get("renders", []) if r.get("board_turn") == turn]
    refs = []
    for card in cards:
        file = card.get("file")
        refs.append(dict(
            key=card["key"], role=card.get("role", ""), work=card.get("work", ""),
            time=card.get("time"), use=card.get("adapt", ""), shot=card.get("shot", ""),
            ready=bool(file), attached=[r["id"] for r in renders if file and file in r.get("references", [])],
            turn=state.get("evidence", {}).get(card.get("source"), {}).get("turn")))

    findings = {f["id"]: dict(turn=row["turn"], work=f.get("work", ""), use=f.get("use", ""),
                              **({"times":f["times"]} if f.get("times") else {}))
                for row in state.get("studies", []) if row.get("turn", 0) < turn
                for f in row.get("findings", []) if f.get("id")}
    space = (board.get("development") or {}).get("space")
    if not basis["setting"]["cards"]:
        basis["setting"]["note"] = "自主构成" if space=="自主构成" else "未单独选用场景参考图"
    basis["timing"]["origin"] = findings.get(board.get("timing_from"))
    if not basis["timing"]["origin"] and not basis["timing"]["cards"]:
        basis["timing"]["note"] = ("引用未覆盖整片节奏" if board.get("timing_unverified") else
                                   "自主编排" if board.get("timing_from")==0 else "未单独记录节奏依据")
    reviews = {}
    for review in state.get("reviews", []):
        pair = state.get("comparisons", {}).get(review.get("comparison"), {})
        if pair.get("board_turn") == turn and pair.get("file"):
            reviews[pair["file"]] = {k: review.get(k) for k in ("turn", "verdict", "action")}
    batch = state.get("pending_video") or {}
    clips = {}
    for index, plan in enumerate(batch.get("plans", [])):
        if plan.get("board_turn") == turn and index not in batch.get("deferred", []):
            for number in plan.get("beats", []):
                clips.setdefault(number, []).append(index+1)
    shots = []
    for n, beat in enumerate(beats, 1):
        shot = {k: beat.get(k) for k in ("camera", "edit", "transfer", "finding")}
        shot.update(start=beat.get("start_s"), end=beat.get("until_s"), action=beat.get("adapt", ""),
                    origin=findings.get(beat.get("finding")), clips=clips.get(n, []))
        if beat.get("join"):
            shot.update(join=beat["join"], cameraOrigin=findings.get(beat.get("camera_from")),
                        editOrigin=findings.get(beat.get("edit_from")), unsupported=beat.get("unsupported", []))
        # This is the latest still for the beat, not necessarily an approved video input.
        latest = next((r for r in reversed(renders) if n in r.get("beats", [])), None)
        if latest:
            shot["frame"] = dict(file=latest["file"], label=latest["id"],
                                 review=reviews.get(latest["file"]))
        shots.append(shot)
    return dict(turn=turn, direction=direction, overview=overview, basis=basis, concept=concept, refs=refs,
                beats=shots, insight=insight, timing=timing, legacy=not bool(board.get("design")),
                test=(board.get("development") or {}).get("test", ""))
