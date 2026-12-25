"""Offline HTML for the exact reference and critique pixels sent to the model."""

from html import escape as esc
import base64
from react_agent import vision
import board


def image(key, label):
    try:
        raw = vision.preview_bytes(key)
        url = (
            "data:"
            + vision.image_type(raw)
            + ";base64,"
            + base64.b64encode(raw).decode("ascii")
        )
        return f'<figure><img src="{url}" loading="lazy" alt="{esc(label)}"><figcaption>{esc(label)}</figcaption></figure>'
    except (OSError, ValueError):
        return "<p>未找到对应缓存，详见原始回执。</p>"


def render(root, state, pending):
    boards = list(state.get("boards", []))
    if pending:
        for data, _ in board.stage(root, state, pending).values():
            if "board" in data:
                boards.append({**data["board"], "pending": True})
    if not boards and state.get("status")!="choosing":
        return "<article><h2>视觉参考板</h2><p>尚未选定可用参考图。检索过的图片和主动选用的图片分开记录。</p></article>"
    parts = [
        """<style>
    .panel{background:#192a36;color:white}.panel small{color:#b8d8e1}.panel h2{margin:8px 0 0}
    .pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(270px,100%),1fr));gap:16px}
    .pair>figure{width:100%;min-width:0}.pair img{width:100%;max-height:320px;object-fit:contain;background:#f3f2ed;border-radius:6px}
    .pair img:active{max-height:none}.pair figure:has(img:active){grid-column:1/-1}
    .pair figcaption{font-size:13px;overflow-wrap:anywhere}article strong{color:#08685f}article p{margin:6px 0}
    .review{padding:14px 18px;background:#f5f7f6;display:block;margin-top:14px;border-left:3px solid #1f7d71}
    </style>"""
    ]
    if state.get("status")=="choosing":
        if state["look"].get("topic") or state["look"].get("pool"):
            parts.append(f'<h3>{esc(state["look"]["question"])}</h3>')
        for i,opt in enumerate(state["look"]["options"],1):
            number=i if state["look"].get("pool") else chr(64+i)
            label=f'{number} · {opt["title"]}' + (' · '+opt["change"] if opt["change"] else "")
            parts.append(image(opt["key"],label) if opt["key"] else f'<p>{esc(label)}</p>')
    for b in reversed(boards):
        pending_label = " · 待授权时预览" if b.get("pending") else ""
        parts.append(
            f'<article class="panel"><small>第 {b["turn"]} 轮　/　参考板{pending_label}</small><h2>{esc(b["direction"])}</h2></article>'
        )
        if b.get("development"):
            d=b["development"]
            fields="".join(f"<p><b>{label}</b>　{esc(d[k])}</p>" for k,label in (
                ("observation","原作细节"),("principle","为什么有效"),("drop","舍弃"),
                ("scene","新画面"),("test","如何核对")))
            parts.append(f'<article><h3>从原作到新画面</h3>{fields}</article>')
        if "insight" in b:
            parts.append(f'<article><b>主参考如何影响本片</b><p>{esc(b["insight"])}</p><p>{esc(b["timing"])}</p></article>')
        for n, c in enumerate(b["cards"], 1):
            source = esc(c["source"])
            fields = "".join(
                f"<p><b>{label}</b>　{esc(c[k])}</p>"
                for k, label in (
                    ("observe", "图中依据"),
                    ("adapt", "用于本片"),
                    ("exclude", "舍弃"),
                    ("check", "验收"),
                )
            )
            if c.get("level"):
                fields+=f'<p>{esc(c["level"])} · {esc(c.get("file") or "只作观察")}</p>'
                if c.get("url","").startswith("https://"):
                    fields+=f'<p><a href="{esc(c["url"])}" rel="noreferrer">原始来源</a> {esc(c.get("author",""))} {esc(c.get("license",""))}</p>'
            pic = image(c["key"], f"参考 {n} · {source} 中的第 {c['number']} 张")
            parts.append(
                f'<article class="pair">{pic}<section><a href="#{source}">查看来源与同组画面 ↘</a><h2>{esc(c["shot"])}</h2>{fields}</section></article>'
            )
        for cid, pair in state.get("comparisons", {}).items():
            if pair["board_turn"] != b["turn"]:
                continue
            parts.append(
                f'<article><small>{esc(cid)} / 第 {pair["turn"]} 轮 · 实际回传的对照</small><h2>{esc(pair["file"])}</h2><div class="pair">'
            )
            parts.extend(image(key, label) for label, key in pair["pixels"])
            parts.append("</div>")
            reviews = [x for x in state.get("reviews", []) if x["comparison"] == cid]
            if not reviews:
                parts.append("<p>已回传对照画面，尚无模型审片记录。</p>")
            for review in reviews:
                label = {"keep": "保留", "revise": "建议修改", "limited": "仍有局限"}[
                    review["verdict"]
                ]
                parts.append(
                    f'<div class="review"><strong>第 {review["turn"]} 轮 · 模型判断 · {label}</strong><p>{esc(review["difference"])}</p><p>{esc(review["action"])}</p></div>'
                )
            parts.append("</article>")
    return "".join(parts)
