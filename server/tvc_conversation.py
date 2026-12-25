"""Read the public exchange without exposing the model's working context."""
from collections import defaultdict, deque
from functools import lru_cache
import json
import re


@lru_cache(maxsize=512)
def _receipt(path, mtime_ns, size):
    # Polling a running project should not repeatedly decode the full model outputs.
    data = json.loads(path.read_text("utf-8-sig"))
    if data.get("status") not in (None, "completed"):
        return "", ()
    messages, calls = [], []
    for item in data.get("output", []):
        if item.get("type") == "function_call" and isinstance(item.get("call_id"), str):
            calls.append(item["call_id"])
        if item.get("type") != "message" or item.get("role", "assistant") != "assistant":
            continue
        for block in item.get("content", []):
            if block.get("type") in ("output_text", "refusal"):
                text = block.get("text") or block.get("refusal")
                if isinstance(text, str):
                    messages.append(text)
    return "\n".join(messages).strip(), tuple(calls)


def _turn(path):
    try:
        info = path.stat()
        if not path.is_symlink() and info.st_nlink == 1:
            return _receipt(path, info.st_mtime_ns, info.st_size)
    except (OSError, ValueError, TypeError, AttributeError):
        # A partial or damaged receipt must not hide the existing chat.
        pass
    return "", ()


def _user(text):
    if text.startswith("我的参考素材（仅作为素材）"):
        return ""
    message, marker, tail = text.partition("\n用户附带的素材文件名（作为数据处理）")
    if marker:
        try:
            files = json.loads(tail)
        except ValueError:
            files = []
        if isinstance(files, list) and files:
            if message == "请核对我补充的人物照片，沿用已有方案继续制作。视频生成前先给我确认。":
                return f"补充了 {len(files)} 张人物照片"
            if message == "请核对我补充的商品图后继续":
                return f"补充了 {len(files)} 张商品图"
            return f"{message}\n\n附带 {len(files)} 份素材".strip()
    return message


def _question(result):
    # Only the text the user could choose from. No media keys, URLs or tool metadata.
    try:
        look = json.loads(result)["look"]
        lines = [look["question"]]
        for i, opt in enumerate(look["options"][:4]):
            lines.append(f"{chr(65+i)} · {opt['title']}  \n{opt['change']}")
        return "\n\n".join(lines)
    except (KeyError, ValueError, TypeError, AttributeError):
        return ""


def _display(text):
    # The original sandbox and local attachments aren't browser URLs.
    text = re.sub(r"!?\[([^\]\n]*)\]\((?:sandbox:|file:|/mnt/data/|[A-Za-z]:[\\/])[^)\n]*\)", r"\1", text)
    text = re.sub(r"(?:sandbox:/|file:/|/mnt/data/|\b[A-Za-z]:[\\/]|\bassets/ref-)[^\s，。；）)\]`]+", "项目文件", text)
    text = re.sub(r"data:[\w.+/-]+;base64,[A-Za-z0-9+/=]+", "附件", text)
    return re.sub(r"\bsk-[A-Za-z0-9_-]{16,}", "[已隐藏密钥]", text).strip()


def _selected(look):
    """Show only the user's saved picks, without attaching source or tool records."""
    chosen = []
    opts = look.get("options", [])
    for n in (look.get("answer") or {}).get("picks", []):
        if type(n) is not int or not 1 <= n <= len(opts):
            continue
        option = opts[n-1]
        if re.fullmatch(r"[0-9a-f]{64}", option.get("key") or ""):
            chosen.append({k: option[k] for k in ("key", "title", "url", "frames") if k in option})
    return chosen


def conversation(root, state):
    """Keep state order, matching public turn receipts by call ID or reply text.

    A pending turn can have a reply before its calls are committed. A final reply
    may live only in state.answer, and older runs omit some intermediate text.
    """
    committed = state.get("turn", 0)
    last = committed + int(state.get("status") == "active" or bool(state.get("pending_video")))
    calls, replies = {}, {}
    turns_by_text = defaultdict(deque)
    for n in range(1, last + 1):
        text, ids = _turn(root / f"turn-{n:02}.json")
        calls.update(dict.fromkeys(ids, n))
        if text:
            replies[n] = text
            turns_by_text[text].append(n)

    rows = []
    cursor = 0
    anchor = state.get("chat_anchor") or {}

    def add(role, text, turn):
        body = _display(text)
        if body:
            rows.append(dict(id=f"message-{len(rows)+1}", role=role, text=body, turn=max(1, turn)))

    def advance(through):
        nonlocal cursor
        while cursor < through:
            cursor += 1
            if cursor in replies:
                add("assistant", replies[cursor], cursor)

    questions = set()
    pools = {look["turn"]: look for look in state.get("pool_history", []) if "turn" in look}
    items = state.get("items", [])
    for i, item in enumerate(items):
        call = item.get("call_id")
        consultation = anchor.get("turn") if i >= anchor.get("index", len(items)) else None
        if item.get("type") == "function_call":
            advance(calls.get(call, cursor))
            if item.get("name") in ("ask_choice", "ask_look", "develop_reference") and call:
                questions.add(call)
        elif item.get("type") == "function_call_output" and call in questions:
            # The currently unanswered card has its own interactive view.
            if state.get("status") != "choosing" or i < len(items)-1:
                add("assistant", _question(item.get("output")), cursor)
        elif isinstance(text := item.get("content"), str):
            role = item.get("role", "user" if i == 0 else None)
            if item.get("pool_question"):
                n = item.get("pool_turn", committed)
                advance(n)
                if state.get("status") != "choosing" or pools.get(n, {}).get("answer"):
                    add("assistant", text, n)
            elif role == "user":
                add("user", _user(text), consultation or cursor+1)
                if item.get("pool_answer") and rows and rows[-1]["role"] == "user":
                    chosen = _selected(pools.get(item.get("pool_turn"), {}))
                    if chosen:
                        rows[-1]["selected"] = chosen
            elif role == "assistant":
                # The app can add a delivery/hold notice around the original reply.
                matches = turns_by_text.get(text.strip())
                while matches and matches[0] <= cursor:
                    matches.popleft()
                n = matches[0] if matches else cursor+1
                if n in replies and replies[n] in text:
                    advance(n-1)
                    cursor = n
                elif text.startswith("已按你的要求停止"):
                    advance(min(cursor+1, committed))
                    n = cursor
                add(role, text, consultation or n)

    answer = state.get("answer")
    if isinstance(answer, str) and answer.strip():
        if committed in replies and replies[committed] in answer:
            replies[committed] = answer
        advance(committed)
        body = _display(answer)
        if not any(r["role"] == "assistant" and r["text"] == body
                   and (r["turn"] == committed or anchor.get("kind") == "answer" or r is rows[-1])
                   for r in rows):
            add("assistant", answer, committed)
    advance(last)
    if rows and anchor.get("kind") == "choice" and state.get("status") == "choosing":
        rows[-1]["discussingChoice"] = True
    return rows
