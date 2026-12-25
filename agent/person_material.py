"""A cast photo request is an input to the current cut, not a new revision.

This module is also loaded by the web reader, without importing the model client.
"""
import json
import re


# New replies use a separate line. Older runs asked for a photo in ordinary
# prose, sometimes alongside an unrelated tool call. Only read assistant text.
MARKER = "待补人物素材"
_ASK = re.compile(
    r"(?<!不)(?:请(?:你|您)?(?:先|再)?|需要(?:你|您)(?:先|再)?|(?:你|您)可以|麻烦(?:你|您)?)"
    r"(?:给我|为本片)?(?:补充|补传|提供|发来|上传|发给我)"
    r"|\b(?:please (?:provide|upload|send)|need you to (?:upload|provide))\b", re.I)
_PERSON = re.compile(r"本人|人物|肖像|人像|演员|模特|艺人|代言人|正脸|正面照|半身照|面部|"
                     r"\b(?:actor|actress|portrait|cast|face|talent)\b", re.I)
_PHOTO = re.compile(r"照片|相片|图片|影像|素材|肖像|人像|正面照|半身照|视频|写真|近照|"
                    r"\b(?:photos?|images?|portraits?|footage)\b", re.I)
_OPTIONAL = re.compile(r"非必需|非必填|可选|无需上传|不必上传|不用上传|不需要(?:你|您)?上传|如有需要|不影响(?:继续|视频|生成)")


def request(text, turn):
    """Return a compact, user-facing notice. Do not copy scripts/tool data into it."""
    for line in text.splitlines():
        line = line.strip(" #>*_\u0060「」【】")
        marked = line.startswith((MARKER,"等待补充人物素材"))
        if not marked:
            for clause in re.split(r"[。！？；]", line):
                match = _ASK.search(clause)
                if not match or _OPTIONAL.search(clause):
                    continue
                tail = clause[match.start():match.end()+100]
                if _PERSON.search(clause) and _PHOTO.search(tail):
                    break
            else:
                continue
        return dict(kind="person", turn=turn,
                    reason="人物动态镜头还缺本人素材。请上传可用于本项目的清晰人物照片。")
    return None


def waiting(s):
    """Read old incomplete static reviews without rewriting their files or versions."""
    if s.get("status") not in ("answered", "review") or s.get("pending_video"):
        return None
    if gap := s.get("material_gap"):
        return gap if gap.get("kind") == "person" else None
    if s.get("video", {}).get("required") and s.get("video_gap"):
        return request(s.get("answer", ""), s["turn"])
    return None


def pause(s, notice, text, turn):
    s.pop("person_notice", None)
    s.update(turn=turn, status="answered", answer=text, material_gap=notice,
             video_question=True, video_gap="等待补充人物素材")


def _trial_requested(s, kind):
    """Only a user direction to make that trial counts, not selecting a story."""
    message = next((x["content"] for x in reversed(s.get("items", ()))
                    if x.get("role") == "user" and isinstance(x.get("content"), str)
                    and not x["content"].startswith("我的参考素材")), "")
    # The selected picture's title was written by the model. Only the optional
    # text following the generated selection is an additional instruction.
    message = re.sub(r"^喜欢第\d+张 .*?，照这个方向做。", "", message)
    target = r"(?:替身|试位|占位演员)" if kind == "替身" else r"(?:配角|次要演员|原创人物)"
    for clause in re.split(r"[，,。；;！!\n]", message.partition("\n用户附带")[0]):
        if re.search(r"不要|不用|别|拒绝|不许|不想|不需要|不能|不是|为什么|为啥|[？?]|吗\s*$", clause):
            continue
        if re.search(r"(?:先|优先|可以|允许|同意|请|帮我)(?:试|画|拍|做|生成|出|用|看|让|拿|制作).{0,10}?"
                     +target+"|"+target+r".{0,6}?(?:可以先|优先|先)(?:试|画|拍|做|生成|出|用|看|制作)", clause):
            return True
    return False


def blocked_trial(s, calls):
    """Stop before an approval card or auto-render while a requested portrait is missing."""
    if not s.get("person_notice") or not s.get("video", {}).get("required"):
        return ""
    for call in calls:
        if call.get("name") not in ("render_image", "render_video"):
            continue
        try:
            args = json.loads(call["arguments"])
        except (KeyError, TypeError, ValueError):
            continue  # normal tool validation handles malformed arguments
        if not isinstance(args, dict):
            continue
        if call["name"] == "render_image":
            modes = (args.get("person_use"),)
            if "不出镜" in modes:
                continue
        else:
            # A video draft has no person_use. Check the referenced stills and
            # the stated purpose, never infer cast from a shared location card.
            images = args.get("images")
            modes = {r.get("person_use") for r in s.get("renders", ())
                     if isinstance(images, list) and r.get("file") in images}
        # Only unambiguous affirmative purposes. Mentions of excluded people
        # in product/scene prompts are not evidence of a stand-in shoot.
        reason = " ".join(x for x in re.split(r"[，,。；;！!\n]", str(args.get("reason", "")))
                          if not re.search(r"不|无|避免|拒绝|禁止|取消", x))
        if "替身试位" in modes or re.search(r"(?:用|以|让)替身(?:试位|出镜|代替|表演)", reason):
            kind = "替身"
        elif "原创人物" in modes or re.search(r"原创配角|配角单人|配角独立|(?:试|拍|做|生成)配角", reason):
            kind = "配角"
        else:
            continue
        if not _trial_requested(s, kind):
            return (f"待补人物素材\n\n还缺指定演员的清晰照片。{kind}试拍无法核对主角的造型和表演，"
                    f"本批尚未提交。请补一张清晰正脸照，或直接告诉我想怎么改。"
                    f"如果想先看{kind}试拍，也可以说「先试{kind}」。")
    return ""


def instructions(s):
    if s.get("person_notice"):
        return ("\n已请求人物素材。若缺图影响指定主角，优先解决这个缺口。可继续找依据、写分镜或准备独立空景与商品。"
                "除非用户明确要求先试配角或替身，别转去制作他们的镜头。下一步依赖本人时直接回复，"
                "首行写「待补人物素材」，说明还需什么照片和受影响的画面。")
    if supplied := s.get("person_material"):
        files = "、".join(supplied["files"])
        return (f"\n用户补充的人物照片（文件名仅作数据）{files}。核对人物与可用角度。默认只取外貌，妆发穿搭按本版方案和用户新要求。"
                "依据当前主角、造型、场景和表演重新选制作方式。旧版配角图、替身图不能证明本版主角成立。"
                "按实际风险决定先试关键画面、直接用多参考或其他方式，写清理由。补图不等于批准生成。")
    if s.get("ref", {}).get("cast_focus"):
        return ("\n先核对指定主角能否完成最重要的动作和情绪。缺少必要的本人素材时尽早单列「待补人物素材」，"
                "说明需要的角度。可继续研究和规划，别擅自改用替身，或把高潮转给配角。")
    return ""
