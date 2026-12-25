"""Find real photographs, keep source metadata and materialise usable inputs."""

import asyncio
import hashlib
import io
import json
import re
import urllib.request
from urllib.parse import urlsplit
from bs4 import BeautifulSoup

import httpx

import fieldwork
from project import folder, Image, ImageOps, src
from react_agent import research, vision

API = "https://api.openverse.org/v1/images/"
HOSTS = {"live.staticflickr.com", "upload.wikimedia.org", "images.pexels.com"}
LIMIT = 8 * 1024 * 1024


def checked_picture(key,role):
    """Preflight remote pixels with the same limits used at attachment time."""
    raw=vision.preview_bytes(key)
    if len(raw)>LIMIT:
        raise ValueError("参考过大，请换图")
    try:
        with Image.open(io.BytesIO(raw),formats=("JPEG","PNG","WEBP")) as im:
            if im.width*im.height>24000000 or min(im.size)<220 or getattr(im,"is_animated",False):
                raise ValueError("尺寸不足或非静图")
            suffix={"JPEG":".jpg","PNG":".png","WEBP":".webp"}[im.format]
            size=list(im.size)
            im.verify()
    except (OSError,ValueError,Image.DecompressionBombError) as exc:
        raise ValueError(f"{role}图不适合附图，请找清晰静图（短边至少220像素）或改为仅借原理") from exc
    return raw,suffix,size


def usable_photo(pic,role):
    if pic.get("time") is not None or not pic.get("preview") or not fieldwork.clean_url(pic.get("source")):
        return False
    try:
        checked_picture(pic["preview"],role)
        return True
    except (ValueError, OSError, KeyError):
        return False


def use_seen_photo(root,card):
    """Only materialise the exact, verified pixels seen in this project's receipt."""
    if not fieldwork.clean_url(card["url"]) or card.get("time") is not None or card["level"] not in (
        "摄影候选","产品候选","人物候选","作品页配图","来源图片","参考图"):
        raise ValueError("该来源只能提取原理。产品、人物、场景或美术请用有出处的清晰静图")
    raw,suffix,size=checked_picture(card["key"],card["role"])
    name="visual-"+card["key"][:24]+suffix
    path=folder(root,"assets")/name
    try:
        with path.open("xb") as f:
            f.write(raw)
    except FileExistsError:
        pass
    file="assets/"+name
    if src(root,file).read_bytes()!=raw:
        raise ValueError("项目中的参考文件与已见图片不一致，请重选")
    card.update(file=file,sha256=card["key"],size=size,origin="已见公开静图，发布授权未核")


def prepare_cards(root,state,b,args):
    development=b.get("development",{})
    for card,requested in zip(b["cards"],args["cards"]):
        role=requested.get("role")
        if role is None:  # Saved boards created by the earlier schema.
            continue
        if role not in ("原理","产品","场景","人物","美术"):
            raise ValueError("请选择支持的参考用途")
        card["role"]=role
        if role=="原理":
            card["file"]=""
            continue
        original=card["key"]==development.get("key") and not development.get("keep")
        if original and role!="产品":
            raise ValueError("主参考只借原理；用单独的制作卡提供人物、场景和美术。用户指定保留时填写 keep")
        if not card.get("file"):
            if state["ref"].get("offline"):
                raise ValueError("离线项目只能用已导入素材")
            use_seen_photo(root,card)
        # A product can also be the main inspiration, if it was verified directly.
        if original:
            development={**development,"product_match":True}
            b["development"]=development
        if card.get("origin"):
            card["level"]+=" · "+role+"参考（发布授权未核）"
        else:
            card["level"]+=" · "+role+"参考"
    product=args.get("product","").strip()
    if state["ref"].get("concept_only"):
        product="仅示意，用户同意用示意款预览，未核实实物款式。"
    b["product"]=product
    has_product=any(c.get("role")=="产品" and c.get("file") for c in b["cards"])
    if product and product!="无" and not has_product:
        if not product.startswith("仅示意") or len(product)<9:
            raise ValueError("请选有依据的产品卡。缺实物先找产品图；确无匹配素材时写「仅示意」及缺口，勿凭文字还原")
        if not state["ref"].get("concept_only") and not any(row.get("queries",{}).get("product") for row in state.get("studies",[])):
            raise ValueError("请先用 develop_reference 的 product_query 定向补找实物图，再判断是否只能示意")
    if product and product!="无":
        b["insight"]+="\n实物依据 · "+product


def bind_person(b,nums,args,state=None,refs=()):
    """Keep acting inspiration separate from an explicitly requested appearance reference."""
    if args.get("person_use")!="对照外观":
        return
    choices=[i for i,c in enumerate(b["cards"],1) if c.get("role")=="人物" and c.get("file")]
    if not choices:
        raise ValueError("要求对照外观，但没有可附图的人物卡。请补选实际人物图，若只做试位请明确标为替身。")
    upload=(state or {}).get("person_material") or {}
    if upload.get("files") and upload.get("board_turn")==b.get("turn"):
        current=[i for i in choices if b["cards"][i-1]["file"] in upload["files"]]
        originals=[i for i in choices if not b["cards"][i-1].get("supplement")]
        if current and len(originals)<=1:
            import video_inputs
            if "人物" in video_inputs.excluded_roles(video_inputs.user_brief(state)):
                raise ValueError("用户限制了人物图片的使用，先核对可用范围。")
            selected=[i for i in current if i in nums or b["cards"][i-1]["file"] in refs]
            if len(current)>1 and not selected:
                raise ValueError(f"请从用户补充的人物卡 {current} 选择与本镜匹配的角度。")
            obsolete=set(choices)-set(current)
            if any(b["cards"][i-1]["file"] in refs for i in obsolete):
                raise ValueError("旧人物图与本次补图冲突，请明确本镜的演员及附件。")
            if set(nums)&obsolete:
                raise ValueError(f"核对本镜人物，改用本版用户人物卡 {current}，不要混入旧人物图。")
            nums.extend(i for i in (selected or current) if i not in nums)
            return
    if not set(choices).intersection(nums):
        if len(choices)>1:
            raise ValueError(f"有多张人物卡 {choices}，请选本镜实际使用的卡号。")
        nums.append(choices[0])


def bind_product(b,nums,args,lines):
    if not args.get("product_visible"):
        return
    choices=[i for i,c in enumerate(b["cards"],1) if c.get("role")=="产品" and c.get("file")]
    if not choices:
        if b.get("product","").startswith("仅示意"):
            if lines is not None:
                lines.append("产品仅示意，不虚构型号、标志和精确细节。")
            return
        raise ValueError("画面出现主推实物，需先补有图的产品卡或明确说明实物缺口")
    if not set(choices).intersection(nums):
        if len(choices)>1:
            raise ValueError("有多张产品图，请明确本镜要还原的产品卡编号")
        nums.append(choices[0])
    if lines is not None:
        lines.append("产品外观服从产品附件中可辨认的版型、色块与细节。延续图用于机位和人物衔接，勿用它替代实物。")


def eligible(row):
    licence = row.get("license")
    cert = (row.get("license_url") or "").lower()
    if licence not in ("by", "cc0") or row.get("mature"):
        return False
    prefix = "licenses/by" if licence == "by" else "publicdomain/zero"
    if not re.fullmatch(
        r"https?://creativecommons\.org/" + prefix + r"/\d\.\d/?", cert
    ):
        return False
    return (
        re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", str(row.get("id")))
        and fieldwork.clean_url(row.get("foreign_landing_url"))
        and (licence == "cc0" or row.get("creator"))
    )


async def get_bytes(client, href, kind, **kwargs):
    async with client.stream("GET", href, **kwargs) as r:
        r.raise_for_status()
        if not r.headers.get("content-type", "").lower().startswith(kind):
            raise ValueError("格式不符合预期")
        data = bytearray()
        async for part in r.aiter_bytes(65536):
            if len(data) + len(part) > LIMIT:
                raise ValueError("图片超过读取上限")
            data.extend(part)
        return bytes(data)


def decode(raw):
    with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as im:
        if im.width * im.height > 24000000 or min(im.size) < 220:
            raise ValueError("分辨率不可用")
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1600, 1600))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=94)
        return out.getvalue(), list(im.size)


def materialize(root, row, data, size, version):
    key = hashlib.sha256(data).hexdigest()
    target = folder(root, "assets") / ("photo-" + key[:18] + ".jpg")
    if not target.exists():
        target.write_bytes(data)
    if hashlib.sha256(target.read_bytes()).hexdigest() != key:
        raise ValueError("图片已变化")
    return dict(
        file="assets/" + target.name,
        preview=vision.cache_preview(fieldwork.preview_bytes(data)),
        source=row["foreign_landing_url"],
        id=row["id"],
        engine="Openverse",
        caption=str(row.get("title") or "")[:120],
        author=str(row.get("creator") or "")[:120],
        license=row["license_url"],
        size=size,
        version=version,
        sha256=key,
    )


async def photo(client, root, row):
    if not eligible(row):
        return None
    original = fieldwork.clean_url(row.get("url"))
    options = []
    if original and urlsplit(original).hostname in HOSTS:
        options.append((original, "来源图片"))
    options.append((API + row["id"] + "/thumb/", "Openverse 预览尺寸"))
    for url, label in options:
        try:
            raw = await get_bytes(client, url, "image/")
            data, size = await asyncio.to_thread(decode, raw)
            return materialize(root, row, data, size, label)
        except (ValueError, httpx.HTTPError, OSError, Image.DecompressionBombError):
            continue
    return None


async def openverse(root, query):
    query = research.public_query(query)
    if not query or len(query) > 140:
        return {"error": "请使用简短的公开搜索词"}, []
    try:
        async with httpx.AsyncClient(
            proxy=urllib.request.getproxies().get("https"),
            timeout=12,
            trust_env=False,
            follow_redirects=False,
            headers={"User-Agent": "TVC-Study/5.4V (reference research)"},
        ) as client:
            raw = await get_bytes(
                client,
                API,
                "application/json",
                params=dict(q=query, license="cc0,by", page_size=10, mature="false"),
            )
            rows = json.loads(raw).get("results", [])
            rows = [r for r in rows if isinstance(r, dict) and eligible(r)]
            data = await asyncio.gather(*(photo(client, root, r) for r in rows[:6]))
    except (ValueError, OSError, httpx.HTTPError, TimeoutError) as exc:
        return {"error": "Openverse 暂不可用 " + fieldwork.error_label(exc)}, []
    images = list({r["file"]: r for r in data if r}.values())[:4]
    if not images:
        return {
            "error": "没有合适候选，请换成动作或地点的简短英文词，或使用用户素材。"
        }, []
    return dict(
        images=images,
        scope="可将合适的 file 作为生图附件。核对实拍、动作、角度，排除插画、明显合成或无关结果。仅参考动作、空间、材质等，勿暗示真实人物代言。许可为源站索引标注，保留作者与链接，正式使用前复核。",
    ), [[f"实拍候选 {i} · {x['file']}", x["preview"]] for i, x in enumerate(images, 1)]


def photo_info(url,raw):
    """Only a CC0-labelled single-photo page and its own download. Never a sponsored link."""
    if not re.fullmatch(r"https://negativespace\.co/[\w-]+/",url):
        return None
    page=BeautifulSoup(raw,"html.parser")
    title=page.select_one("h1.entry-title")
    cover=page.select_one('meta[property="og:image"]')
    words=" ".join(page.get_text(" ",strip=True).split())
    if not title or not cover or "with a CC0 license" not in words:
        return None
    name=title.get_text(" ",strip=True)
    if not name.endswith(" Free Stock Photo"):
        return None
    caption=name.removesuffix(" Free Stock Photo")
    match=re.search(re.escape(name)+r"\s+By\s+(.{1,90}?)\s+in\s+",words)
    if not match or caption not in words.split("with a CC0 license")[0][-130:]:
        return None
    images=[a.get("href") for a in page.select("a[href]") if "Download Free" in a.get_text(" ",strip=True)]
    images.append(cover.get("content",""))
    safe=[u for u in images if re.fullmatch(r"https://negativespace\.co/wp-content/uploads/\d{4}/\d{2}/negative-space-[\w-]+\.jpg",u)]
    if not safe:
        return None
    return dict(id=url.split("/")[-2],title=caption,foreign_landing_url=url,creator=match[1],
                license_url="https://negativespace.co/license/",links=list(dict.fromkeys(safe)))


async def alternate(root,query):
    result=await research.search_web("site:negativespace.co "+query)
    urls=list(dict.fromkeys(r["url"] for r in result.get("results",[]) if re.fullmatch(
        r"https://negativespace\.co/[\w-]+/",r.get("url",""))))
    async with fieldwork.public_session() as client:
        async def one(url):
            raw,final,_=await fieldwork.fetch(client,url,2_500_000,fieldwork.HTML)
            row=photo_info(final,raw)
            if not row:
                return
            for link in reversed(row["links"]):
                try:
                    raw,actual,_=await fieldwork.fetch(client,link,LIMIT,fieldwork.IMAGES)
                    if actual!=link:
                        continue
                    data,size=await asyncio.to_thread(decode,raw)
                    image=materialize(root,row,data,size,"CC0 标注照片")
                    return {**image,"engine":"Negative Space"}
                except (ValueError,OSError,TimeoutError,fieldwork.aiohttp.ClientError,Image.DecompressionBombError):
                    continue
        jobs=[asyncio.create_task(one(u)) for u in urls[:3]]
        if not jobs:
            return []
        try:
            await asyncio.wait(jobs,timeout=12)
        finally:
            for job in jobs:
                if not job.done():
                    job.cancel()
            batch=await asyncio.gather(*jobs,return_exceptions=True)
    return [x for x in batch if isinstance(x,dict)]


async def find(root,query):
    if not research.public_query(query) or len(query)>140:
        return {"error":"请使用简短的公开关键词"},[]
    found,pics=await openverse(root,query)
    if pics:
        return found,pics
    try:
        images=await asyncio.wait_for(alternate(root,query),timeout=28)
    except (OSError,ValueError,TimeoutError,httpx.HTTPError):
        return found,pics
    if not images:
        return found,pics
    return dict(images=images,scope="来源页标注 CC0，仅作素材候选。"),[
        [f"照片 {i} · {im['file']}",im["preview"]] for i,im in enumerate(images,1)]
