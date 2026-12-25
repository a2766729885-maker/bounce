"""Runtime preferences for the first automatic film search, never for a supplied film."""
import re
import unicodedata
import film_study


# Per search, share one detailed film and a small number of comparison frames.
PREVIEWS = 2
PREVIEW_FRAMES = 4


_SECONDS = re.compile(
    r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*[-–]?\s*"
    r"(?:秒(?:钟)?|″|seconds?|secs?|s(?![a-z]|\d)|s(?=tvc))", re.I)
_CLOCK = re.compile(r"(?<![\d:])(\d{1,2}):([0-5]\d)(?![\d:])")
_MINUTES = re.compile(r"(?<!\d)([1-9一二三四五六七八九])\s*(?:分钟|分(?=\s*\d+秒)|min(?:utes?)?\b)(?:\s*([0-5]?\d)\s*秒)?", re.I)
_CN = re.compile(r"([一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])秒")
_NUM = "零一二三四五六七八九"


def _durations(text):
    minute_spans = []
    for m in _MINUTES.finditer(text):
        minute_spans.append(m.span())
        yield m, 60 * (int(m[1]) if m[1].isdecimal() else _NUM.index(m[1])) + int(m[2] or 0)
    for m in _SECONDS.finditer(text):
        if not any(a <= m.start() < b for a,b in minute_spans):
            yield m, float(m[1])
    for m in _CLOCK.finditer(text):
        if m[0] != "9:16":  # vertical format
            yield m, 60 * int(m[1]) + int(m[2])
    for m in _CN.finditer(text):
        tens, sep, units = m[1].partition("十")
        yield m, (10 * _NUM.index(tens or "一") + _NUM.index(units or "零")
                  if sep else _NUM.index(tens))


def brief_seconds(text):
    """Prefer a runtime attached to the deliverable over individual shot lengths."""
    text = unicodedata.normalize("NFKC", re.sub(r"https?://\S+", "", text))
    matches = []
    for m, seconds in _durations(text):
        if not 2 <= seconds <= 600:
            continue
        before, after = text[max(0, m.start()-12):m.start()], text[m.end():]
        if re.search(r"(?:前|后|第|镜头|参考(?:片|一支|这支)?|原片)\s*$", before):
            continue
        specific = (re.match(r"\s*(?:的\s*)?(?:TVC|广告|短片|宣传片|品牌片|视频|commercial)", after, re.I)
                    or re.search(r"(?:时长|成片|TVC|广告片|全片|改为|改成)[为是约\s:]*$", before, re.I))
        matches.append((bool(specific), seconds))
    if not matches:
        return None
    preferred = {value for explicit, value in matches if explicit} or {v for _, v in matches}
    return preferred.pop() if len(preferred) == 1 else None


def first_target(state):
    cfg = state.get("ref", {})
    if cfg.get("offline") or cfg.get("study_only") or any(
            s.get("video_search") for s in state.get("studies", [])):
        return None
    return cfg.get("target_seconds")


def near(seconds, target):
    return seconds is not None and abs(seconds - target) <= target * .2


def hint_key(source, target):
    """Unverified durations affect probe order only. Keep relevance order for ties."""
    for field in ("title", "snippet"):
        text = source.get(field) or ""
        if text.startswith("https://"):
            continue
        times = {value for _, value in _durations(text) if 2 <= value <= 600}
        if len(times) == 1:
            seconds = times.pop()
            return (0 if near(seconds, target) else 2, abs(seconds - target))
    return (1, 0)


def measured(record):
    # 'seconds' for a local preview can be capped at the 90 s decoding window.
    return record.get("duration_s") or record.get("seconds")


def complete_match(record, target):
    return near(measured(record), target) and not (
        record.get("preview_only") or record.get("partial") or record.get("truncated"))


def measured_key(pair, target):
    record, _ = pair
    seconds = measured(record)
    return (bool(record.get("preview_only")), bool(target and not near(seconds, target)),
            bool(record.get("partial") or record.get("truncated")),
            abs(seconds - target) if seconds and target else float("inf"))


def preview(record, pics):
    """Keep just the pictures shown to the model, never the original timing claims."""
    last = len(pics) - 1
    if len(pics) > PREVIEW_FRAMES:
        pics = [pics[round(last * i / (PREVIEW_FRAMES - 1))] for i in range(PREVIEW_FRAMES)]
    times = [p["time"] for p in pics]
    row = {k:v for k,v in record.items() if k not in (
        "cuts", "count", "dense_s", "audio", "coverage", "missed_s", "numbers", "times")}
    if seconds := measured(record):
        row["coverage"] = film_study.coverage(seconds, times)
    row.update(preview_only=True, partial=True,
               note=f"仅用 {len(pics)} 个实帧比较选片，未核实镜头衔接、运镜或节奏。借鉴时序前先用 rewatch_film 深看。")
    return row, [dict(p, preview_only=True) for p in pics]


def describe(trace, record, target):
    seconds = measured(record) if record else None
    trace.update(target_seconds=target, measured_seconds=seconds, fit="unavailable")
    intro = f"目标 {target:g} 秒，优先 {target*.8:g}–{target*1.2:g} 秒。"
    if not record:
        return intro + "未取得可用视频画面。"
    if not seconds:
        return intro + "片长未核实，仅参考可见片段。"
    intro += f"参考片实测 {seconds:g} 秒。"
    if record.get("preview_only"):
        trace["fit"] = "preview"
        return intro + "仅取得选片预览。请先复看合适的候选，再分析时序。"
    if not near(seconds, target):
        trace["fit"] = "different"
        return intro + "未取得相近片长的可用样片，仅借鉴局部拍法。本片节奏另行设计。"
    if not complete_match(record, target):
        trace["fit"] = "partial"
        return intro + "时长接近，抽样有缺口。只分析已看到的时段。"
    trace["fit"] = "matched"
    return intro + "时长接近，已逐秒取样。对照开场、产品露出和收尾如何分配时间。"
