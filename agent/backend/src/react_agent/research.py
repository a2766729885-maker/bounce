"""Public search. Return short excerpts and attributed thumbnails, never execute page content."""
import asyncio
import base64
import json
import os
import re
from urllib.parse import parse_qs, urlsplit

import httpx
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "DesignAgent/0.2 (local research prototype; language zh)"}
LIMIT = 2_500_000


def public_query(q: str, *, limit=170) -> str:
    q = " ".join(q.split())
    if not 1 <= len(q) <= limit or re.search(
        r"(?i)sk-[a-z0-9_-]{10,}|bearer\s|api[_-]?key\s*[:=]|data:image|[\w.+-]+@[\w.-]+\.\w+|[a-z]:\\", q
    ):
        return ""
    return q


def page_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 1800:
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username:
            return value
    except ValueError:
        pass
    return ""


async def limited_get(client, url, *, params=None, limit=LIMIT):
    # Only called on fixed search services or on verified thumbnail hosts.
    async with client.stream("GET", url, params=params, follow_redirects=False) as response:
        response.raise_for_status()
        chunks = bytearray()
        async for part in response.aiter_bytes(65536):
            if len(chunks) + len(part) > limit:
                raise ValueError("Source exceeds the size limit")
            chunks.extend(part)
        return bytes(chunks)


def text_hits(content: bytes, engine: str) -> list[dict]:
    soup = BeautifulSoup(content, "html.parser", from_encoding="utf-8")
    ddg = engine == "DuckDuckGo"
    hits = {}
    for node in soup.select(".result" if ddg else "li.b_algo"):
        a = node.select_one("a.result__a" if ddg else "h2 a")
        if a is None or node.select_one(".badge--ad, .result__badge"):
            continue
        href = str(a.get("href", ""))
        args = parse_qs(urlsplit(href).query)
        if ddg and "uddg" in args:
            href = args["uddg"][0]
        elif not ddg and "bing.com/ck/" in href:
            token = args.get("u", [""])[0]
            if not token.startswith("a1"):
                continue
            try:
                href = base64.urlsafe_b64decode(token[2:] + "===").decode()
            except ValueError:
                continue
        snippet = node.select_one(".result__snippet" if ddg else "p")
        if page_url(href):
            hits[href] = dict(title=a.get_text(" ", strip=True)[:150], url=href,
                              snippet=snippet.get_text(" ", strip=True)[:350] if snippet else "")
        if len(hits) == 5:
            break
    return list(hits.values())


async def search_web(query: str) -> dict:
    """搜索公开网页并给出标题、摘要和原文链接。只传简短公开关键词，不传个人资料和客户原文。"""
    q = public_query(query)
    if not q:
        return {"error": "请使用不含隐私信息的简短公开搜索词。"}
    async with httpx.AsyncClient(headers=HEADERS, timeout=8, trust_env=True) as client:
        if os.getenv("TAVILY_API_KEY"):
            try:
                r = await client.post("https://api.tavily.com/search",
                                      headers={"Authorization": "Bearer " + os.environ["TAVILY_API_KEY"]},
                                      json={"query": q, "max_results": 5})
                r.raise_for_status()
                hits = [{"url": i["url"], "title": str(i.get("title", ""))[:150],
                         "snippet": str(i.get("content", ""))[:350]}
                        for i in r.json()["results"] if page_url(i.get("url"))]
                if hits:
                    return {"engine": "Tavily", "results": hits[:5]}
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                pass
        for engine, url in (("DuckDuckGo", "https://html.duckduckgo.com/html/"),
                            ("Bing", "https://www.bing.com/search")):
            try:
                raw = await limited_get(client, url, params={"q": q})
                hits = await asyncio.to_thread(text_hits, raw, engine)
                if hits:
                    return {"engine": engine, "results": hits}
            except (ValueError, httpx.HTTPError):
                continue
    return {"results": [], "error": "没有取得网页摘要，可能受网络或限流影响。请勿编造来源。"}


def image_hits(content: bytes, engine: str) -> list[dict]:
    rows = []
    if engine == "Bing":
        soup = BeautifulSoup(content, "html.parser", from_encoding="utf-8")
        for a in soup.select("a.iusc[m]")[:18]:
            try:
                x = json.loads(str(a.get("m")))
                rows.append((x["purl"], x["turl"], x.get("t"), "", ""))
            except (KeyError, TypeError, ValueError):
                continue
    else:
        for x in json.loads(content).get("results", [])[:12]:
            rows.append((x.get("foreign_landing_url"), x.get("thumbnail"), x.get("title"),
                         x.get("creator"), x.get("license")))
    seen, safe = set(), []
    for url, thumb, title, author, license_id in rows:
        if not page_url(url) or not page_url(thumb) or thumb in seen:
            continue
        if not re.fullmatch(
            r"https://(?:t(?:s|h)?\d?\.mm\.bing\.net/th\?[^#\\\s]+|api\.openverse\.org/v1/images/[a-fA-F0-9-]+/thumb/)", thumb
        ):
            continue
        seen.add(thumb)
        safe.append({"url": url, "thumbnail": thumb, "title": str(title or "参考图片")[:128],
                     "author": str(author or "")[:80], "license": str(license_id or "")[:30]})
    return safe


async def search_images(query: str, source: str = "auto") -> dict:
    """搜索真实参考图候选，并把缩略图交给模型。用具体视觉关键词，英文效果通常更好。source 可用 auto、bing 或 openverse。"""
    from react_agent.vision import cache_preview

    q = public_query(query)
    if not q or source.lower() not in ("auto", "bing", "openverse"):
        return {"error": "请检查公开关键词或搜索来源。"}
    async with httpx.AsyncClient(headers=HEADERS, timeout=9, trust_env=True) as client:
        async def preview(hit):
            try:
                image = await limited_get(client, hit["thumbnail"], limit=550_000)
                key = await asyncio.to_thread(cache_preview, image)
                return {**{k: v for k, v in hit.items() if k != "thumbnail"}, "preview": key}
            except (httpx.HTTPError, OSError, ValueError):
                return None

        for engine, url in (("Openverse", "https://api.openverse.org/v1/images/"),
                            ("Bing", "https://www.bing.com/images/search")):
            if source.lower() not in ("auto", engine.lower()):
                continue
            try:
                params = {"q": q, "adlt": "strict"} if engine == "Bing" else {"q": q, "page_size": 8}
                content = await limited_get(client, url, params=params)
                hits = await asyncio.to_thread(image_hits, content, engine)
                # Some public search pages return completely unrelated trending photos.
                if engine == "Bing":
                    terms = [t.rstrip("s") for t in re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", q.lower())]
                    if terms:
                        hits = [h for h in hits if any(t in h["title"].lower() for t in terms)]
                previews = await asyncio.gather(*(preview(h) for h in hits[:5]))
                distinct = {h["preview"]: h for h in previews if h}
                if distinct:
                    return {"engine": engine, "images": list(distinct.values())[:4]}
            except (ValueError, httpx.HTTPError, AttributeError):
                continue
    return {"images": [], "error": "没有取得可查看的参考图。可换英文视觉关键词，或请用户上传实拍图。"}
