"""Pick a real film before studying it. The receipt, not its thumbnail, identifies a film."""
from copy import deepcopy

import project  # register the project-local media dependencies before film_length
import film_length
import players
from react_agent import vision


def identity_of(work):
    url = work.get("url", "")
    player = players.identity(url) if url else None
    return "/".join(player) if player else work.get("digest") or url or work.get("title", "")


def _films(s, verify=False):
    skipped = set(s.get("ref", {}).get("skip", []))
    films = {}
    for receipt in s.get("studies", []):
        if receipt.get("turn",0)<=s.get("film_after",-1):
            continue
        source = receipt.get("source")
        row = s.get("evidence", {}).get(source, {})
        for group, work in enumerate(receipt.get("works", []), 1):
            if work.get("level") not in ("视频抽帧", "用户视频抽帧"):
                continue
            identity = identity_of(work)
            if not identity or identity in s.get("declined_films", []):
                continue
            frames = {img["time"]: key
                      for n, (img, key) in enumerate(zip(row.get("media", []), row.get("visuals", [])), 1)
                      if img.get("group") == group and "time" in img and n in work.get("numbers", [])
                      and key and key not in skipped and key == img.get("preview", key)}
            if len(frames) < 2:
                continue
            keys = []
            for t in sorted(frames):
                if verify:
                    try:
                        vision.preview_bytes(frames[t])
                    except (ValueError, OSError):
                        continue
                keys.append(frames[t])
            if len(keys) < 2:
                continue
            preview = bool(work.get("preview_only"))
            seconds = film_length.measured(work)
            level = "选中后细看" if preview else "局部取样" if work.get("partial") or work.get("truncated") else "已取样"
            info = (f"{seconds:g} 秒 · " if seconds else "") + f"{len(keys)} 帧 · {level}"
            rank = (preview, bool(work.get("partial") or work.get("truncated")), -len(keys))
            if identity not in films or rank < films[identity][0]:
                films[identity] = (rank, dict(kind="主参考视频", title=work.get("title") or "视频参考",
                    key=keys[len(keys)//2], frames=keys, url=work.get("url", ""), change=info,
                    source=source, group=group, identity=identity, preview_only=preview, seconds=work.get("seconds")))
    return [option for _, option in films.values()]


def options(s):
    if s.get("film_choice") and not issue(s):
        return []
    return _films(s, verify=True)


def choose(s, option):
    s["film_choice"] = dict(turn=s["turn"], **{k: option.get(k) for k in ("identity", "source", "group", "preview_only", "seconds")})
    s["ref"].pop("bad_study", None)


def decline(s, options):
    s.pop("film_choice", None)
    s.setdefault("declined_films", []).extend(o["identity"] for o in options)
    s["ref"].pop("bad_study", None)


def delegate(s):
    s["film_choice"] = dict(delegated=True)
    s["ref"].pop("bad_study", None)


def pending(s):
    choice = s.get("film_choice", {})
    if not choice.get("preview_only"):
        return False
    return not any(r.get("close_view") and r["turn"] > choice["turn"] for r in s.get("studies", []))


def issue(s):
    choice = s.get("film_choice", {})
    if not choice.get("identity") or choice.get("settled"):
        return ""
    if choice.get("preview_only") and not pending(s) and not any(
            f["identity"] == choice["identity"] and not f["preview_only"] for f in _films(s)):
        return "这支片只取得了预览，复看没拿到足够的连续画面。可重试、改选或换一组。"
    if choice.get("mismatch"):
        return f"所选片暂时不能指导主体拍法。{choice['mismatch'][:120]}\n可改选、换一组或交给我处理。"
    if s["ref"].get("bad_study", 0) >= 2:
        return "暂时没能核对所选片的镜头依据。可重试、改选或交给我处理。"
    return ""


def guide(s):
    choice = s.get("film_choice", {})
    if not choice.get("identity") or choice.get("settled"):
        return ""
    if pending(s):
        return (f"用户选了主片 {choice['source']} group {choice['group']}。先 rewatch_film 细看该组。"
                "20 秒内从 0 到实际片长每秒至少一帧，长片选择有用的区间。")
    source = next((o for o in _films(s) if o["identity"] == choice["identity"]), choice)
    return (f"用户选定主片 {source['source']} group {source['group']}。从这支片的实帧研究主体拍法，"
            "其他片仅作补充。若无法采用，说明局限，等用户改选。")


def tools_for(s, definitions):
    """Reuse the normal close-view call. Scope its receipt to the selected preview."""
    if not pending(s):
        return None
    tool = next((t for t in definitions if t["name"] == "rewatch_film"), None)
    if not tool:
        return None
    tool = deepcopy(tool)
    choice = s["film_choice"]
    values = dict(source=choice["source"], group=choice["group"])
    if 2 <= (choice.get("seconds") or 0) <= 20:
        values.update(start_s=0, end_s=choice["seconds"], fps=1)
    for name, value in values.items():
        tool["parameters"]["properties"][name]["enum"] = [value]
    return [tool], dict(tool_choice="required", parallel_tool_calls=False)
