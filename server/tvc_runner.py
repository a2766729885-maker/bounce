"""Web-only cancellation boundary around one project's async agent loop."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.request

import httpx


def read(path):
    return json.loads(path.read_text("utf-8"))


def save(path, data):
    tmp = path.with_suffix(".stopping")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(path)


async def cancel_background(info):
    """Only cancel an outstanding, recorded Responses request. Never retry generation."""
    task = info.get("task", "")
    key = os.getenv("OPENAI_API_KEY")
    if not key or not re.fullmatch(r"resp_[A-Za-z0-9_-]+", task):
        return "unknown"
    try:
        async with asyncio.timeout(3):
            async with httpx.AsyncClient(
                proxy=urllib.request.getproxies().get("https"),
                trust_env=False, follow_redirects=False, timeout=2.5,
            ) as client:
                res = await client.post(
                    "https://api.openai.com/v1/responses/" + task + "/cancel",
                    headers={"Authorization": "Bearer " + key},
                )
                res.raise_for_status()
                data = res.json()
                if data.get("id") == task and data.get("status") == "cancelled":
                    return "cancelled"
    except (httpx.HTTPError, TimeoutError, OSError, ValueError, AttributeError):
        pass
    return "unknown"


async def checkpoint(root):
    # Work from the last committed state, never half-applied tool outputs in RAM.
    path = root / "state.json"
    state = read(path)
    turn = state["turn"] + 1
    if state.get("pending_video"):
        # Do not discard a provider ID, cancel an unrelated model, or relaunch unsent jobs.
        state["status"]="active"
        if any(root.glob(f"v{turn:02}-*.json")):
            state["pending_video"]["interrupted"]=True
        save(path,state)
        return
    next_turn = root / f"turn-{turn:02}.json"
    receipts = []
    if next_turn.exists():
        receipts.append(next_turn)
        state["turn"] = turn
    saved = []
    for p in sorted(root.glob("image-*.json")):
        match = re.fullmatch(r"image-(\d+)\.json", p.name)
        if not match or int(match[1]) <= state["used"]:
            continue
        receipts.append(p)
        png = p.with_suffix(".png")
        if png.is_file() and read(p).get("status") == "completed":
            saved.append(png.name)
    # Slots are never reused, including when a POST had no confirmed outcome.
    state["used"] = max([state["used"]] + [
        int(p.stem.split("-")[1]) for p in receipts if p.name.startswith("image-")
    ])
    outstanding = []
    for p in receipts:
        info = read(p)
        if "output" not in info and not info.get("finished"):
            outstanding.append((p, info))
    results = await asyncio.gather(*(cancel_background(info) for _, info in outstanding))
    for (p, info), status in zip(outstanding, results):
        info.update(finished=time.time(), interrupted=True, cancel_status=status)
        save(p, info)
    previous = next((m["content"].split("\n用户附带")[0] for m in reversed(state["items"])
                     if m.get("role") == "user" and isinstance(m.get("content"), str)
                     and not m["content"].startswith("我的参考素材（仅作为素材）")), "")
    answer = "已按你的要求停止。后续按你的新消息调整，已完成的内容保留。"
    if saved:
        answer += "本批已保存但未审的图片有 " + "、".join(saved) + "。"
    if "unknown" in results:
        answer += "部分在途请求未确认取消，请先核对平台记录。"
    state.update(status="stopped", answer=answer, revised_at=state["turn"],
                 interruption=dict(previous=previous[:6000], cancelled=results.count("cancelled"),
                                   unknown=results.count("unknown"), saved=saved))
    for k in ("pending_board", "pending_slots", "paused_turns", "pending_video"):
        state.pop(k, None)
    if state.get("ref"):
        state.pop("look", None)
        state["ref"].pop("replace", None)
    # Retire the old approval. Its tool calls still exist in the original turn receipt.
    (root / "pending.json").unlink(missing_ok=True)
    save(path, state)


async def run(root, work, signal):
    if signal.exists():
        work.close()
        await checkpoint(root)
        return
    task = asyncio.create_task(work)
    while not task.done() and not signal.exists():
        await asyncio.wait([task], timeout=.12)
    if task.done() and not task.cancelled():
        return await task
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await checkpoint(root)


def main():
    # The service supplies the working directory and unique stop file, never the HTTP client.
    sys.path.insert(0, str(Path.cwd()))
    import loop

    async def execute(root, state, limit):
        await run(root, loop.execute(root, state, limit), Path(os.environ["TVC_INTERRUPT"]))

    loop.main(execute)


if __name__ == "__main__":
    main()
