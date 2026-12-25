"""Separate a request for a real product from permission to use a stand-in."""
import re

import photos
from react_agent import research


def product_brief(text):
    if re.search(r"不(?:用|要|需|需要)(?:拍|展示|突出|还原)?(?:商品|产品|单品|实物)|纯品牌形象|不露产品", text):
        return False
    return bool(re.search(
        r"新品|新款|新系列|最新系列|主推(?:商品|产品|款|单品)|实物还原|商品广告|产品广告|"
        r"(?:(?:这|同|某)一?款|(?:这|那)一?(?:件|双|台|瓶|套)(?:商品|产品|鞋|衣|外套|设备|饮料|服装))|"
        r"(?:给|为)[^。！？\n]{0,42}(?:球鞋|跑鞋|运动鞋|夹克|外套|跑服|运动服|香水|手表|手机|饮料|耳机)\s*(?:做|拍|制作)|"
        r"款号|货号|(?<![a-z])sku(?![a-z])|\b(?:new (?:release|collection|arrival|product)s?|product launch)\b",
        text, re.I))


def concept_consent(text):
    # Only a user's affirmative choice, never the model's board or a quoted question.
    return bool(re.fullmatch(
        r"(?:好[，, ]*)?(?:允许|同意|可以|请)?(?:先)?(?:用|使用|做|做个|按)?(?:示意款|示意图|占位款)"
        r"(?:做概念预览|继续|做概念版|试做)?[。！! ]*", text.strip()))


def required(s):
    cfg=s.get("ref",{})
    return cfg.get("product_required",False) and not cfg.get("concept_only")


def resume_legacy(s):
    """Adopt the current rule only between requests on compatible guided projects."""
    cfg=s.get("ref",{})
    if ("product_required" in cfg or not cfg.get("subject_checks") or not cfg.get("shot_design")
            or not cfg.get("guided") or cfg.get("offline") or cfg.get("study_only")):
        return
    brief=s["items"][0]["content"].split("\n用户附带")[0]
    cfg["product_required"]=product_brief(brief)
    if cfg["product_required"] and any(i.get("role")=="user" and isinstance(i.get("content"),str)
                                        and concept_consent(i["content"]) for i in s["items"][1:]):
        cfg["concept_only"]=True


def needs_board(s,boards):
    if not required(s):
        return False
    latest=boards[-1] if boards else {}
    return latest.get("product","").startswith("仅示意") or not any(
        c.get("role")=="产品" and c.get("file") for c in latest.get("cards",[]))


def candidates(s):
    """IDs eligible for visual inspection, never a claim of SKU authenticity."""
    skip=set(s["ref"].get("skip",[]))
    for source,row in s.get("evidence",{}).items():
        for n,(key,pic) in enumerate(zip(row.get("visuals",[]),row.get("media",[])),1):
            if key in skip or pic.get("time") is not None:
                continue
            if pic.get("level")=="用户图片" and pic.get("file"):
                yield source,n,key
            elif pic.get("level") in ("产品候选","作品页配图","来源图片","参考图") and photos.usable_photo(pic,"产品"):
                yield source,n,key


def product_query(s):
    """Use only public terms already sent to the brand search, never the raw brief."""
    for row in s.get("studies",[]):
        brand=research.public_query(row.get("queries",{}).get("brand",""))
        if not brand:
            continue
        base=re.sub(r"(?i)site:\S+|\b(official|campaign|collection|lookbook|commercial|latest|new|arrivals?)\b|官网|广告片|宣传片|广告|新品"," ",brand)
        if base.strip():
            return research.public_query(" ".join(base.split())[:110]+" new arrivals product photos")
    return ""


def alternate(query,expanded):
    """Narrow to a named item when the search engine returned one, drop site filters."""
    base=re.sub(r"(?i)site:\S+|\b(product|images?|photos?|new|arrivals?|official)\b"," ",query)
    base=" ".join(base.split())
    if not base:
        return ""
    for item in expanded:
        match=re.search(r'"([^"]{3,72})"',research.public_query(item,limit=500))
        if match and match[1].casefold() not in base.casefold():
            return research.public_query(base[:78]+' "'+match[1]+'"')
    return research.public_query(base[:138]+" detail photography")


def instruction(s):
    if not s["ref"].get("product_required"):
        return ""
    if not required(s):
        return "\n用户明确同意用示意款做概念预览。product 标明仅示意，不能宣称已还原新品。"
    policy=("需要实物。先用 develop_reference 的 product_query 补查，取得匹配实物再选产品卡。"
            "没有合适实物时请用户补图或指定款号，不能擅用示意款。")
    if s.get("studies"):
        ids=[f"{source} 图{n}" for source,n,_ in candidates(s)]
        if ids:
            policy+="\n待核对的静图（可能含其他主题，逐图确认实物再决定）"+"、".join(ids[:12])
        else:
            policy+="\n当前缺商品候选，先补实物。"
    return policy


def pause(s,reason):
    s["material_gap"]=dict(turn=s["turn"],reason=reason)
    s.update(status="answered",answer=reason+" 已保留前面的看片和创意。可以发商品图、商品链接或具体款号，也可以明确回复「允许用示意款」。")


def check_board(s,b):
    if not required(s):
        return
    keys={key for _,_,key in candidates(s)}
    if not any(c.get("role")=="产品" and c.get("file") and c.get("key") in keys for c in b["cards"]):
        raise ValueError("需要匹配的实物产品卡。请选商品候选或用户商品图，仍不匹配就补查或请用户提供。")
    if b.get("product","").strip() in ("","无") or b["product"].startswith("仅示意"):
        raise ValueError("请说明产品卡对应的具体候选款和可核对的细节。未获用户同意不能用示意款。")
    if b.get("film_beats") and all(x.get("product_visible") is False for x in b["film_beats"]):
        raise ValueError("商品片的所有分镜都没有出现商品。请明确安排展示实物的段落。")
