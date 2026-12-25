"""Generate a local human-readable page from recorded results, with no network requests."""

import base64
import json
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import decisions
import board_view


def link(url, title):
    if not url or urlsplit(url).scheme != "https":
        return escape(str(title))
    return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(title or url)}</a>'


def decision_cards(state, pending=()):
    cards = []
    records = [(d, False) for d in state.get("decisions", [])]
    if pending:
        for data, _ in decisions.prepare(state, pending).values():
            if "decision" in data:
                records.append((data["decision"], True))
    if state.get("reminder_turn"):
        cards.append(
            f"<p>第 {state['reminder_turn']} 轮曾提醒模型补充执行依据，该批图片未提交。</p>"
        )
    for d, planned in records:
        mode = decisions.MODES[d["mode"]] + (" · 待执行" if planned else "")
        refs = []
        for key in d["evidence"]:
            src = state["evidence"][key]
            refs.append(
                f'<a href="#{escape(key)}">{escape(key)} · {escape(src["kind"])}</a>'
            )
        fields = "".join(
            f"<p><b>{label}</b>　{escape(d[k])}</p>"
            for k, label in (
                ("basis", "已有依据与缺口"),
                ("choice", "下一步与画面选择"),
                ("verify", "如何核对"),
            )
        )
        cards.append(
            f"<article><small>第 {d['turn']} 轮 · {mode}</small><h2>{escape(d['concept'])}</h2><strong>{escape(d['question'])}</strong>{fields}{'　'.join(refs)}</article>"
        )
    if not cards:
        return ""
    return "<h2>本项目的制作决定</h2>" + "".join(cards)


def image_requests(state, pending):
    """Show what actually reached each tool, distinct from pending or deferred calls."""
    completed = {
        x["call_id"]: json.loads(x["output"])
        for x in state.get("items", [])
        if x.get("type") == "function_call_output"
    }
    cards = []
    for call in [*state.get("items", []), *pending]:
        if call.get("name") != "render_image":
            continue
        args = json.loads(call["arguments"])
        reply = completed.get(call["call_id"])
        if reply is None:
            label = "待授权，尚未提交"
        elif reply.get("cancelled"):
            label = "用户调整，未提交"
        elif reply.get("deferred"):
            label = "已提醒，未提交"
        else:
            label = reply.get("file") or reply.get("error") or "未返回图片文件"
        cards.append(
            f"<details><summary>{escape(label)}　·　附图 {escape(args.get('reference') or '无')}</summary><pre>{escape(args.get('prompt', ''))}</pre></details>"
        )
    return (
        "<article><h2>核对生图指令</h2>" + "".join(cards) + "</article>"
        if cards
        else ""
    )


def export(root, rows, state=None, pending=()):
    from react_agent import vision

    blocks = [
        board_view.render(root, state or {}, pending),
        decision_cards(state or {}, pending),
        image_requests(state or {}, pending),
        "<h2>工具实际返回的资料</h2>",
    ]
    for name, question, data, pics in rows:
        description = data.get("error") or data.get("scope") or data.get("level") or ""
        text = data.get("summary") or data.get("excerpt") or data.get("text") or ""
        sources = [*data.get("sources", []), *data.get("media", [])]
        images = data.get("images", [])
        gallery = []
        for i, (label, filename) in enumerate(pics):
            try:
                buf = vision.preview_bytes(filename)
                encoded = base64.b64encode(buf).decode("ascii")
                caption = escape(label)
                if i < len(images):
                    z = images[i]
                    caption = link(
                        z.get("source"),
                        f"{i + 1} · {z.get('engine', '图片')} · 查看来源",
                    )
                gallery.append(
                    f'<figure><img loading="lazy" src="data:{vision.image_type(buf)};base64,{encoded}"><figcaption>{caption}</figcaption></figure>'
                )
            except Exception:
                gallery.append("<p>缓存缺失</p>")
        refs = "".join(
            "<li>" + link(z.get("url"), z.get("title")) + "</li>" for z in sources
        )
        blocks.append(
            f"""<article id="{escape(data.get("evidence_id", ""))}"><small>{escape(name)}　{escape(description)}</small><h2>{escape(question)}</h2><div>{"".join(gallery)}</div><pre>{escape(text)}</pre><ul>{refs}</ul></article>"""
        )
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>参考板与审片 · V5.4</title>
    <style>body{max-width:1100px;margin:auto;padding:32px 18px;background:#f7f7f5;color:#203248;font:15px/1.65 system-ui}article{padding:22px;background:white;margin-bottom:24px;border-radius:10px;overflow-wrap:anywhere}div{display:flex;gap:12px;flex-wrap:wrap}figure{margin:0;width:30%;min-width:190px;flex-grow:1}img{width:100%;object-fit:contain;max-height:430px;cursor:zoom-in}img:active{max-height:none}figure:has(img:active){width:100%}pre{white-space:pre-wrap;font:inherit}a,small{color:#185793}h2{font-size:19px}</style>
    <style>article:target{outline:2px solid #247a75}summary{padding:10px 0;cursor:pointer;color:#185793}article a{scroll-margin-top:12px}article{scroll-margin-top:16px}</style>
    <h1>参考板与审片 · V5.4W</h1><p>点击来源核对参考图，按住图片可放大。看过的画面与实际发送的附件分开记录。网页链接不能证明看过视频，公开图片的发布授权需另行确认。</p>"""
    dest = Path(root) / "研究资料.html"
    tmp = dest.with_suffix(".html.tmp")
    tmp.write_text(page + "".join(blocks) + "</html>", encoding="utf8")
    tmp.replace(dest)
    return dest


def update(root, state, pending=()):
    rows = []
    if (root/"tool-00-01.json").exists():
        data,pics=json.loads((root/"tool-00-01.json").read_text("utf8"))
        rows.append(("E00-01 · 用户素材","用户素材",{**data,"evidence_id":"E00-01"},pics))
    for k in range(1, state["turn"] + 1):
        path = root / f"turn-{k:02}.json"
        if not path.exists():
            continue
        output = json.loads(path.read_text("utf8")).get("output", [])
        for i, call in enumerate(
            (v for v in output if v.get("type") == "function_call"), 1
        ):
            tool = call["name"]
            key = f"E{k:02}-{i:02}"
            entry = state.get("evidence", {}).get(key)
            if not entry and tool not in {
                "search_web",
                "search_videos",
                "search_images",
                "browse_page",
                "read_page",
                "find_in_page",
                "mcp__studio__detect_cuts",
                "mcp__studio__video_view",
                "mcp__studio__video_overview",
            }:
                continue
            args = json.loads(call["arguments"])
            data, pics = json.loads(
                (root / f"tool-{k:02}-{i:02}.json").read_text("utf8")
            )
            if isinstance(data, dict):
                if entry:
                    data["evidence_id"] = key
                rows.append(
                    (
                        f"{key} · {tool}" if entry else f"{k:02} · {tool}",
                        entry["topic"]
                        if entry
                        else args.get("query")
                        or args.get("url")
                        or args.get("file", ""),
                        data,
                        pics,
                    )
                )
    if rows or pending or state.get("decisions") or state.get("reminder_turn"):
        export(root, rows, state, pending)
