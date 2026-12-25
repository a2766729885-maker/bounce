"""Traceable visual evidence, review and user decisions."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

import board
import development
import director_study
import direction
import film_length
import film_study
import image_inputs
import materials
import photos
import video_agent
import video_inputs
import works
import rewatch
import co_selection
from api import write
from project import src, PICTURES, VIDEO
from react_agent import vision

ASK="ask_look"
CHOICE="ask_choice"
OPEN="inspect_work"
OFFLINE=re.compile(r"(?:不要|不用|不许|不准|无需|禁止|别|不)(?:再|去|用)?(?:联网|上网|搜索|找参考|查资料)|仅用附件|只用我|离线|do not (?:search|browse)|no web",re.I)
CREATE=re.compile(r"tvc|品牌片|宣传片|短片|广告|分镜|海报|视觉设计|宣传图|拍摄方案|概念图|故事板|商业摄影|广告片|commercial|storyboard|poster|主视觉|品牌视觉|视频|短剧|宣传照|效果图|生图|出图|画一|做一张|生成图片|品牌大片|拍一|做一支|做个片|\bkv\b",re.I)
TALK=re.compile(r"^(?:请问|解释|分析一下|为什么|如何评价|什么是|讨论一下|咨询|评估一下)|仅讨论|先别做|先不做|不用制作|不要制作|怎么用|只(?:写|改|要)文案|只回答|什么意思|怎么理解")

def configure(brief,files,*,develop=False,interactive=False):
    media=[f for f in files if Path(f).suffix.lower() in VIDEO|PICTURES]
    offline=bool(OFFLINE.search(brief))
    urls=[] if offline else [url for url in re.findall(r"https://[^\s，。)）》]+",brief)
                             if works.web.clean_url(url)][:4]
    film=bool(re.search(r"tvc|广告片|品牌片|宣传片|短片|视频|分镜|短剧|commercial|storyboard|(?:秒|\d\s*s).*广告",brief,re.I))
    # A supplied film can be studied without commissioning a new production.
    study=bool(develop and (urls or any(Path(f).suffix.lower() in VIDEO for f in media))
               and re.search(r"只做看片研究|仅做看片研究|只看片|仅看片|(?:只|仅)(?:研究|分析)(?:这|参考|视频|广告)",brief))
    film=film or study
    explicit=bool(re.search(r"(找|搜|查|看)(?:一[下些]|找|看)?[^。！？\n]{0,16}(?:参考|作品|样片|案例|广告片)|看片研究",brief))
    enabled=bool(CREATE.search(brief) and (not TALK.search(brief.strip()) or explicit))
    tvc=bool(re.search(r"tvc|广告|商业短片|品牌片|宣传片|commercial",brief,re.I))
    direct=bool(tvc and enabled and film and develop and not offline and not study)
    return dict(enabled=enabled,film=film,study_only=study,interactive=bool(interactive and enabled and film and not study),
                creative=direct,product_required=direct and materials.product_brief(brief),
                tvc_primary=direct,shot_design=direct,subject_checks=direct,cast_focus=direct and director_study.cast_requested(brief),
                target_seconds=film_length.brief_seconds(brief) if film and not study and not offline else None,
                scout=bool(enabled and develop and not offline and not study),
                guided=bool(enabled and develop and not offline and not study),
                study_first=bool(enabled and film and develop and not offline and not study),
                offline=offline,assets=media,links=urls,develop=develop and not offline,
                playback=develop and film and not offline,rewatch=develop and film)


async def initialize(root,s):
    cfg=s["ref"]
    if not on(s) or not (cfg["assets"] or cfg["links"]):
        return
    await supply(root,s,cfg["assets"],cfg["links"])


async def supply(root,s,files,links,*,person=False):
    data,pics=await works.supplied(root,files,links)
    if person and board.active_boards(s):
        data["next"]="这是补充的人物素材。核对人物与当前分镜，检查新版主角和置景是否已有可用试帧，再决定先验证画面还是直接准备多参考视频。视频提交前先展示草稿。"
    # Follow-up uploads get their own receipt without replacing turn 0 or tool output.
    index=1
    while (root/f"tool-00-{index:02}.json").exists() or f"E00-{index:02}" in s.get("evidence",{}):
        index+=1
    write(root/f"tool-00-{index:02}.json",[data,pics])
    import decisions
    call=dict(name="user_media",arguments="{}")
    data,pics=decisions.tag(s,0,index,call,(data,pics))
    collect(s,s["turn"],call,data)
    if s["turn"] and data.get("evidence_id"):
        s["evidence"][data["evidence_id"]]["turn"]=s["turn"]
    s["items"].append(dict(role="user",content="我的参考素材（仅作为素材）"+json.dumps(data,ensure_ascii=False)))
    if pics:
        s["items"].append({"_visuals":[[data["evidence_id"]+" · "+label,key] for label,key in pics]})
    return data.get("evidence_id")


def on(s):
    cfg=s.get("ref",{})
    return cfg.get("enabled",False) or cfg.get("study_only",False)


DESIGN_FIELDS = {
    "subject": "主推对象、款式和观众要记住的特点。示意款注明，勿把候选写成已确认新品",
    "cast": "人物、造型、是否露脸和主要表演。无人出镜也写明",
    "setting": "具体空间、关键布景、道具和走位。交代设计依据，缺场景参考时写明如何处理",
    "lighting": "主要色彩、材质与光线从哪里来，如何突出主体",
    "sound": "声音与动作、剪辑的配合，静音也写明",
    "open": "仍需确认或验证的具体问题，无则留空",
}


def tools(definitions,*,film=False,develop=False,playback=False,review=False,scout=False,guided=False,study_first=False,tvc_primary=False,shot_design=False,subject_checks=False):
    defs=deepcopy([x for x in definitions if x["name"] not in ("assess_decision",)])
    prop=board.field
    if study_first:
        defs.append(director_study.definition(tvc_primary,shot_design))
    if develop:
        defs.append(development.definition(study_first))
    for tool in defs:
        p=tool["parameters"]
        if tool["name"]==board.REVIEW and subject_checks:
            p["properties"]["person_check"]=dict(type="string",enum=["不涉及","仅表演","外观符合","外观有偏差","无法核对"],
                description="对照人物图判断可见的面部特征，妆发和穿搭对照本片方案。difference 写出观察。不清晰或替身试位选无法核对，勿凭附件名判断。")
            p["required"]=list(p["properties"])
        if tool["name"]==board.SET:
            if develop:
                p["properties"]["reject_production"]=prop("有新制作卡留空。若二次搜到的画面均不适用，说明具体局限与替代做法，不冒充已采用")
            p["properties"].update(
                insight=prop("第一张为主参考。哪部作品、什么可见特征、为何值得借鉴、它如何改变最初想法？其余图解决制作问题"),
                timing=prop("按本片时长写关键时段、变化和理由。已看片说明借鉴哪个时间段。只有静图必须标注自主设计。海报写视线顺序"))
            if film and not study_first:
                p["properties"]["film_range"]=prop("借鉴连续片段时填回执和两张帧号，如 E01-01 2-5；在 timing 中写原片前后变化和本片处理。若片段不适用填「舍弃」并在 timing 说明。未取到视频留空。")
            p["required"]=list(p["properties"])
        elif tool["name"]=="render_image":
            p["properties"].update(cards={"type":"array","items":{"type":"integer"},"maxItems":6,
                "description":"本镜采用的参考板卡号，从1开始。系统自动写入 adapt 及可附的图片。无可用参考时才留空"},
                reason=prop("本图用于哪一镜、什么用途"))
            p["required"]=list(p["properties"])
    defs+=[
        board.fn(works.FIND,"并行寻找专业作品、摄影及制作参考，返回实际画面和可得的影片切点。先看结果再定方向。",
            question=prop("这次要通过作品解决哪个创作选择"),
            work_query=prop("公开词，170 字内，优先同类时长成片或导演和制作公司案例，避免限定一个拍法"),
            visual_query=prop("公开图片检索词，170 字内，优先署名摄影、广告剧照或真实场景"),
            photo_query=prop("另找可作附件的实景、动作、材质照片，简短英文关键词；无需则空")),
        board.fn(OPEN,"查看上轮已搜到的具体作品，取得可用原片时分析切点和画面。",url=prop("真实返回的作品 HTTPS 链接")),
        board.fn(ASK,"只有确实需要用户决定时单独调用。展示不同参考图，请用户只选喜欢的。",
            options={"type":"array","minItems":2,"maxItems":4,"items":board.obj(dict(
                source=prop("参考资料 E 编号"),number=prop("图号","integer"),
                title=prop("方向名"),change=prop("本片哪些画面会改变")) )})]
    if scout:
        params=next(t for t in defs if t["name"]==works.FIND)["parameters"]
        params["properties"]["brand_query"]=prop("品牌或往季资料的公开查询，可留空，170 字内")
        params["properties"]["work_query"]=prop("作品查询，一条公开短语，170 字内。找视频默认 YouTube。")
        params["properties"]["visual_query"]=prop("独立摄影查询，一条公开短语，170 字内。")
        params["required"]=list(params["properties"])
    if playback:
        for tool in defs:
            if tool["name"] in (works.FIND,development.NAME):
                params=tool["parameters"]
                params["properties"]["motion_question"]=prop(
                    "找主参考时写明看片问题，观察景别、调度、镜头运动和节奏如何服务产品。补制作图时可留空。"
                    if tvc_primary else "只有需要研究动作、时间、运镜或转折时才写一个看片问题，程序会尝试公开播放器。只需静态参考则填空字符串")
                params["required"]=list(params["properties"])
            elif tool["name"]=="search_videos":
                tool["description"]="默认优先在 YouTube 找视频并尝试实际播放，返回可核对的时间码和抽帧。每次一条短查询。仅有线索、封面或失败时不可声称看过。"
    if review:
        defs.append(rewatch.tool())
    if guided:
        for tool in defs:
            name=tool["name"]
            if name not in (works.FIND,development.NAME,board.SET,"render_image"):
                continue
            params=tool["parameters"]
            fields=params["properties"]
            if name in (works.FIND,development.NAME):
                fields["intent"]=board.obj(dict(
                    basis=prop("用户已定的事实或上一轮可核对的资料和图号。新想法不能当事实"),
                    open=prop("尚未决定的两种明显不同的表现及选哪种的可见条件。已有明确要求时只写剩余选择"),
                    work=prop("选择这条作品搜索词要比较什么镜头或信息关系"),
                    visual=prop("摄影词想验证哪种表现或独立方向，留空的查询不用解释"),
                    photo=prop("实景词要查哪个制作细节，未查留空")))
                fields["visual_retry"]=prop("若摄影检索为空，换一个更宽的短查询，只保留品类和摄影类型。无需摄影时留空")
                if name==works.FIND:
                    fields["intent"]["properties"]["brand"]=prop("需要核实的品牌或系列信息，不查则空")
                else:
                    fields["work_query"]=prop("需要另找作品时填写。仅补产品、人物或场景图可留空，motion_question 同时留空")
                    fields["visual_query"]=prop("只在需要新场景、美术或摄影时填写。只找产品或人物留空")
                    fields["intent"]["properties"].update(product=prop("要对准的款式、颜色或部件，不查则空"),
                        cast=prop("需核实的人物或造型依据，不查则空"))
                    fields["product_query"]=prop("主推实物缺清晰素材时用官方品牌、系列、单品、颜色查实物图。已有清晰依据或无实物则空")
                    fields["cast_query"]=prop("按需找指定人物公开造型照或通用选角参照；未指定代言人时不擅定明星，不需要则空")
                    fields["choice"]=prop("看到哪幅图或哪个时段后选择这条表现、为何放下另一个方向，区别观察和提案")
                    if study_first:
                        fields["choice"]=prop("主发现改变了本片的哪个具体选择？写出备选处理、取舍原因与本片要保留的观感")
                        fields["drop"]=prop("舍弃原作的哪些具体安排，为什么不适合本片")
                    if shot_design:
                        fields["treatment"]=dict(type="string",enum=["镜内连续","切镜衔接","两者结合","待比较"],
                            description="暂拟的主体拍法。现有发现不能示范该衔接时，同批用 work_query 找能示范的广告。")
                        fields["space"]=dict(type="string",enum=["新置景","沿用已见画面","自主构成","待选品"],
                            description="新空间用 visual_query 或 photo_query 同批找实景。已有画面写明图号，刻意抽象或纯设计写明理由。品类未知先保留假设。")
                        fields["scene"]=prop("具体产品特征或动作怎样决定环境、道具和走位？换成普通背景会失去什么？款式未定不锁场景。")
                        fields["choice"]=prop("参考中哪一刻改变了决定？比较沿用与改变镜头关系的观感，说明选择与置景依据。")
                        fields["test"]=prop("画面里哪个变化能验证这次表现和空间成立？同时考虑记忆点与主体可读性。")
                        fields["work_query"]=prop("缺少拟用手法的依据就填一条短片检索词，写明 motion_question。已有对应依据或已试过则留空。")
                        fields["visual_query"]=prop("为新空间查一条现实布景或美术摄影，和商品图并行。可用 photo_query 替代，依据充分可留空。")
                intent=fields["intent"]
                intent["required"]=list(intent["properties"])
            elif name==board.SET:
                card=fields["cards"]["items"]
                card["properties"]["role"]=dict(type="string",enum=["原理","产品","人物","场景","美术"],
                    description="仅提炼创作手法或视频时选原理。其余为要附图的清晰制作依据。产品含服装，用户指定人物才锁定身份")
                card["required"]=list(card["properties"])
                fields["product"]=prop("主推实物及与产品卡的对应。无需还原具体产品则填「无」；确无可用图写「仅示意」及已找过的来源和缺口")
                if study_first:
                    fields["film_beats"]=director_study.beat_schema(shot_design)
                    card["properties"]["observe"]=prop("原作卡填「沿用发现」，系统沿用此前记录。制作卡写能核对的真实特征")
                    fields["insight"]=prop("定向检索的制作参考让你保留、修改或推翻了哪个画面决定")
                    fields["timing"]=prop("本片剪辑的整体意图。逐段内容只写在 film_beats，不重复分析原片")
                    if shot_design:
                        fields["insight"]=prop("指出参考带来的实际改变、放弃的处理和仍未解决的问题。只有辅助参考时说明局限")
                        fields["direction"]=prop("给用户看的片名和一句话创意，写清观众看到什么、记住什么")
                        fields["timing_from"]=prop("整片节奏借鉴的发现编号，须支持整片节奏。自主编排或仅借局部填 0。","integer")
                        fields["design"]=dict(
                            **board.obj({k:prop(v) for k,v in DESIGN_FIELDS.items()}),
                            description="出图前的全片方案。每项用一句简短的中文说清楚，不重复分镜、不写工具编号。")
                elif film:
                    fields["film_range"]=prop("选同一条参考广告的整体可见范围，如 E02-01 1-15，涵盖开头、中段、收尾。无视频留空，完全不适用填「舍弃」并在 timing 解释")
                    fields["film_beats"]=film_study.beat_schema()
            elif name=="render_image":
                fields["product_visible"]=prop("本镜是否出现主推产品或服装？有则自动带入产品参考","boolean")
                if subject_checks:
                    fields["person_use"]=dict(type="string",enum=["不出镜","对照外观","只借表演","替身试位","原创人物"],
                        description="本帧人物用途。选定人物并沿用外观时选对照外观，cards 选人物卡。仅借动作、换人或试位，在 reason 明说原因和局限。")
                if shot_design:
                    fields["reason"]=prop("第几镜的哪个瞬间，要用作首帧、尾帧、连续性参考、合成素材还是试验？")
                    fields["prompt"]=prop("只写这个瞬间最终要交给生图模型的指令。自行写清景别、构图、主体状态、光线和每张实附图用途。程序不追加说明")
                    fields["reference"]=prop("仅列延续图或项目素材路径，用 | 分隔，无则空。实际编号先按这里的顺序，再按 cards 中有文件的卡去重追加，合计最多四张")
                    fields["cards"]["description"]="选实际需要的卡号，按附件顺序填写。有文件才会附图，原理卡不占附件编号。产品可见时显式选产品卡"
                if film:
                    fields["beats"]=dict(type="array",items={"type":"integer"},
                        description=("本镜对应本片 film_beats 段序号，从 1 开始，和研究发现编号无关" if study_first
                                     else "本镜对应的 film_beats 段序号，从1开始。未采用原片则空"))
            params["required"]=list(fields)
    if shot_design and study_first and guided:
        direction.contracts(defs)
    return defs


def reading(s):
    return (director_study.enabled(s) and not missing_motion(s)
            and (director_study.reread(s) or (development.needed(s) and not director_study.prior(s)))
            and not director_study.declined(s)
            and s["ref"].get("bad_study",0)<2 and s.get("revision",{}).get("turn")!=s["turn"])


def can_expand_preview(s):
    return s["ref"].get("rewatch") and any(
        w.get("preview_only") and w.get("numbers") and w.get("seconds")
        for study in s.get("studies",[]) for w in study.get("works",[]))


def turn_tools(s,definitions):
    # Only the current request is narrowed. Keep the full project manifest for resume.
    if director_study.shots(s) and (not board.active_boards(s) or s.get("video",{}).get("preview")):
        definitions=[t for t in definitions if t["name"] not in (video_agent.THREE,video_agent.EDIT)]
    if (not s.get("video",{}).get("required") or
            (not board.active_boards(s) and not s["ref"].get("draft_only"))):
        definitions=[t for t in definitions if t["name"]!="render_video"]
    if reading(s):
        allowed={director_study.NAME,rewatch.NAME,works.FIND,OPEN,"search_videos","load_skill"}
        return [t for t in definitions if t["name"] in allowed]
    if director_study.retry_fit(s):
        allowed={works.FIND,"load_skill"}
        if can_expand_preview(s):
            allowed.add(rewatch.NAME)
        return [t for t in definitions if t["name"] in allowed]
    if gaps:=development.pending_research(s):
        allowed={development.NAME,"load_skill"}
        # Leave the choice of a close look to the director, once for this missing link.
        if (gaps!=["场景与走位"] and has_sequence(s)
                and not any(r.get("close_view") and r["turn"]>development.active(s)["turn"]
                            for r in s["studies"])):
            allowed.add(rewatch.NAME)
        return [t for t in definitions if t["name"] in allowed]
    if materials.needs_board(s,board.active_boards(s)):
        definitions=[t for t in definitions if t["name"] not in ("render_image","render_video")]
    elif director_study.shots(s) and not board.active_boards(s):
        definitions=[t for t in definitions if t["name"]!="render_image"]
    if director_study.enabled(s) and not development.active(s):
        unavailable={board.SET,"render_image"}
        if not director_study.prior(s):
            unavailable.add(development.NAME)
        return [t for t in definitions if t["name"] not in unavailable]
    if materials.required(s):
        if not any(materials.candidates(s)):
            return [t for t in definitions if t["name"] not in (board.SET,"render_image","render_video")]
        definitions=list(definitions)
        for i,tool in enumerate(definitions):
            if tool["name"]==board.SET and tool.get("parameters"):
                definitions[i]=deepcopy(tool)
                fields=definitions[i]["parameters"]["properties"]
                fields["product"]["description"]="主推款名、实物产品卡对应和未核实之处。必须选择实物产品卡。"
                if "film_beats" not in fields:
                    continue
                beat=fields["film_beats"]["items"]
                beat["properties"]["product_visible"]=board.field("本段是否可见商品？穿戴、局部与产品定版也算。","boolean")
                beat["required"]=list(beat["properties"])
    if director_study.shots(s) and (books:=board.active_boards(s)) and books[-1].get("film_beats"):
        definitions=[image_inputs.contract(t,books[-1]) if t["name"]=="render_image" and t.get("parameters")
                     else t for t in definitions]
    return definitions


def request_options(s):
    if not on(s):
        return {}
    if s.get("revision",{}).get("turn")==s["turn"]:
        # A follow-up can be just a question. Let the model decide what it needs.
        return {}
    cfg=s["ref"]
    if reading(s):
        return dict(tool_choice="required",parallel_tool_calls=False)
    if development.pending_research(s):
        if materials.required(s) and not any(materials.candidates(s)):
            return {}
        return dict(tool_choice="required",parallel_tool_calls=False)
    if director_study.retry_fit(s):
        if can_expand_preview(s):
            return dict(tool_choice="required",parallel_tool_calls=False)
        return dict(tool_choice={"type":"function","name":works.FIND},parallel_tool_calls=False)
    if director_study.enabled(s) and (director_study.declined(s) or cfg.get("bad_study",0)>=2):
        return {}
    if cfg.get("study_only") or cfg["offline"] or cfg.get("draft_only"):
        return {}
    if missing_motion(s):
        return dict(tool_choice={"type":"function","name":works.FIND},parallel_tool_calls=False)
    if cfg.get("rewatch") and has_film(s):
        return {}
    if development.needed(s):
        return dict(tool_choice={"type":"function","name":development.NAME},parallel_tool_calls=False)
    if needs(s):
        return dict(tool_choice={"type":"function","name":works.FIND},parallel_tool_calls=False)
    return {}


def search_args(s,args):
    """A TVC scout should actually try playback even when the model omits the question."""
    if (director_study.tvc(s) and not development.active(s) and (not has_sequence(s) or director_study.retry_fit(s))
            and args.get("work_query","").strip() and s["ref"].get("attempts",0)<2):
        args=dict(args)
        if not args.get("motion_question","").strip():
            args["motion_question"]="广告如何通过景别变化、镜内动作与剪辑安排产品露出？"
        if not re.search(r"\b(?:tvc|commercial|advert|ad|campaign|spot|cm)\b|广告|品牌片",args["work_query"],re.I):
            args["work_query"]+=" commercial"
        if director_study.cast_focus(s):
            # Do not pass names from the brief to the public search service here.
            if not re.search(r"\b(?:actors?|models?|ambassadors?|athletes?|runners?|dancers?|performers?|wearing|starring|people|women|men|friends|family|girl|boy)\b|演员|模特|代言|出镜|人物|穿着|群像|选手|运动员",re.split("[;；]",args["work_query"])[0],re.I):
                args["work_query"]=re.sub(r"^(site:\S+\s+)?",r"\1starring model ",args["work_query"].strip(),count=1,flags=re.I)
            args["motion_question"]="观察人物表演与产品怎样在同一段落互相引出。"+args["motion_question"]
    return args


def has_sequence(s):
    """One isolated frame, or two frames from different films, cannot establish motion."""
    for row in s.get("evidence",{}).values():
        seen={}
        for m,k in zip(row.get("media",[]),row.get("visuals",[])):
            if ("time" not in m or k in s["ref"].get("skip",[]) or m.get("group") is None
                    or m.get("level")=="播放器页面配图"):
                continue
            times=seen.setdefault(m["group"],set())
            times.add(m["time"])
            if len(times)>1:
                return True
    return False


def missing_motion(s):
    cfg=s["ref"]
    if director_study.retry_fit(s):
        return True
    if (director_study.tvc(s) and cfg.get("scout") and cfg.get("playback")
            and cfg.get("invalid",0)<2 and not development.active(s)):
        if cfg.get("supplied") and not cfg.get("attempts"):
            return not has_sequence(s)
        if cfg.get("attempts")==1 and any(x.get("motion_question") for x in s.get("studies",[])):
            return not has_sequence(s)
    return (cfg.get("scout") and cfg.get("playback") and cfg.get("attempts")==1
            and not cfg.get("supplied") and not cfg.get("draft_only") and not cfg.get("offline")
            and cfg.get("invalid",0)<2 and not development.active(s) and not has_film(s)
            and any(x.get("motion_question") for x in s.get("studies",[])))


def needs(s):
    cfg=s["ref"]
    if missing_motion(s):
        return True
    if development.active(s) or development.needed(s):
        return False
    tries=cfg.get("attempts",0)
    if cfg.get("supplied") or cfg.get("invalid",0)>=2:
        return False
    if cfg.get("film"):
        if cfg.get("scout") and tries and primary(s) and not any(x.get("motion_question") for x in s.get("studies",[])):
            return False
        return tries<2 and not has_film(s)
    return not tries or (tries<2 and not primary(s))


def has_film(s):
    return any("time" in im for entry in s.get("evidence",{}).values()
               for im in entry.get("media",[]))


def primary(s):
    return any(im.get("level") in ("作品页配图","来源图片","视频抽帧","用户视频抽帧","用户图片")
               for e in s.get("evidence",{}).values() for im in e.get("media",[]))


def available(s):
    if s.get("ref",{}).get("develop"):
        return development.usable(s)
    return any(x.get("visuals") for x in s.get("evidence",{}).values())


def context(s):
    """After a selection, stop resending unused search thumbnails. Raw receipts stay on disk."""
    history=list(co_selection.transcript(s)) if s.get("pool_history") else s["items"]
    # A development proposal converted to a question did not actually search.
    # Keep the options and the user's reply, not one option's unexecuted search plan.
    if s.get("story_proposals"):
        history=[dict(role="assistant",content=s["story_proposals"][item["call_id"]])
                 if item.get("type")=="function_call" and item.get("call_id") in s["story_proposals"]
                 else item for item in history if not (item.get("type")=="function_call_output"
                                                        and item.get("call_id") in s["story_proposals"])]
    books=board.active_boards(s)
    if not books:
        discard=director_study.unused_samples(s) if director_study.enabled(s) else set()
    else:
        chosen={x["key"] for x in books[-1]["cards"]}
        chosen.update(books[-1].get("film_keys",[]))
        if not director_study.enabled(s):
            for row in s.get("evidence",{}).values():
                media=row.get("media",[])
                groups={x["group"] for x in media if "time" in x and x.get("preview") in chosen and "group" in x}
                chosen.update(x["preview"] for x in media if x.get("group") in groups)
        older={k for e in s.get("evidence",{}).values() if 0<e["turn"]<books[-1]["turn"]
               for k in e.get("visuals",[])}
        discard=older-chosen
        if director_study.enabled(s):
            discard.update(director_study.unused_samples(s)-chosen)
    discard.difference_update(o["key"] for o in s.get("visual_choice",{}).get("chosen",[]))
    if not discard:
        return history
    items=[]
    for item in history:
        if "_visuals" not in item:
            items.append(item)
        else:
            keep=[p for p in item["_visuals"] if p[1] not in discard]
            if keep:
                items.append(dict(_visuals=keep))
    return items


def collect(s,turn,c,data):
    cfg=s["ref"]
    if c["name"]==director_study.NAME:
        if data.get("error"):
            cfg["bad_study"]=cfg.get("bad_study",0)+1
        else:
            cfg.pop("bad_study",None)
            s.setdefault("studies",[]).append(dict(source="",turn=turn,level="原作研究",
                findings=data["findings"],rejected=data["rejected"],question="",works=[],url="",
                **{k:data[k] for k in ("retry_fit","film_candidates") if k in data},
                note="依据已取得的画面" if data["findings"] else "本轮未采用参考"))
        return
    if director_study.enabled(s) and not cfg.get("autonomous") and data.get("images") and c["name"]!=development.NAME:
        cfg.pop("bad_study",None)
        if not director_study.prior(s) or director_study.retry_fit(s):
            data["next"]="先用 study_reference 研究原作。需要时先复看或换参考，暂不提交本片拍法。"
            if any(w.get("preview_only") for w in data.get("works",[])):
                data["next"]+=" 先比较各片主体、动作和视觉吸引力。预览片更匹配时先 rewatch_film 复看该组，再按新回执研究。"
        if c["name"]=="search_images" and data.get("evidence_id"):
            s.setdefault("studies",[]).append(dict(source=data["evidence_id"],turn=turn,
                level="图片检索",question=json.loads(c["arguments"]).get("query",""),url="",works=[]))
    if c["name"]==works.FIND:
        counter="invalid" if data.get("not_sent") else "attempts"
        cfg[counter]=cfg.get(counter,0)+1
    if c["name"]=="user_media":
        cfg["supplied"]=available(s) if cfg.get("develop") else bool(data.get("images"))
    if c["name"]==development.NAME and data.get("error"):
        cfg["bad_development"]=cfg.get("bad_development",0)+1
    elif c["name"]==development.NAME and data.get("development"):
        cfg.pop("bad_development",None)
    if c["name"]==board.SET and data.get("direction_note"):
        s["direction_note"]={**data["direction_note"], "turn":turn}
    if c["name"] in (works.FIND,OPEN,"user_media",development.NAME,"search_videos",rewatch.NAME):
        fit_search=c["name"]==works.FIND and director_study.retry_fit(s) and not data.get("not_sent")
        s.setdefault("studies",[]).append(dict(
            source=data.get("evidence_id",""),turn=turn,level=data.get("level","无可见参考"),
            note=data.get("error","") or " · ".join(data.get("notes",[])) or ("没有可用画面" if not data.get("images") else ""),
            question=data.get("question",""),url="",
            **({"fit_search":True} if fit_search else {}),
            **({"close_view":True} if c["name"]==rewatch.NAME else {}),
            works=data.get("works",[]),**{k:data[k] for k in ("development","queries","video_search","motion_question","rewatch","intent","image_search","brand_history") if (cfg.get("develop") or cfg.get("rewatch")) and data.get(k)}))


def asset(row,n):
    media=row.get("media",[])
    return media[n-1] if 1<=n<=len(media) else {}


def card_data(s,card):
    row=s["evidence"][card["source"]]
    im=asset(row,card["number"])
    return dict(url=im.get("source",""),work=im.get("work") or im.get("caption",""),
                level=im.get("level",row["kind"]),file=im.get("file",""),
                time=im.get("time"),license=im.get("license",""),author=im.get("author",""))


def register_portraits(s):
    """Expose a later upload to still selection and side-by-side review, without renumbering cards."""
    upload=s.get("person_material") or {}
    books=board.active_boards(s)
    if not books or not upload.get("source") or upload.get("board_turn")!=books[-1]["turn"]:
        return
    source=upload["source"]
    row=s.get("evidence",{}).get(source,{})
    cards=books[-1]["cards"]
    for number,(media,key) in enumerate(zip(row.get("media",[]),row.get("visuals",[])),1):
        if (media.get("level")!="用户图片" or media.get("file") not in upload["files"]
                or media.get("preview")!=key or any(c.get("key")==key for c in cards)):
            continue
        card=dict(source=source,number=number,key=key,role="人物",supplement=True,
                  shot="对应人物出镜时选用",observe="用户补充的人物照片，先核对对应角色与角度",
                  adapt="仅作对应角色外貌依据，造型按本版设计",exclude="不沿用原图背景和文案",
                  check="核对可见脸型、眉眼和五官比例，遮挡时注明无法核对")
        card.update(card_data(s,card))
        cards.append(card)


def enrich(s,b,a,root=None):
    if reading(s) and director_study.reread(s):
        raise ValueError("补充片段还没研究，先用 study_reference 记录观察或说明为何舍弃")
    if gaps:=development.pending_research(s):
        raise ValueError("先用 develop_reference 针对性补查或说明已有依据，尚缺"+"、".join(gaps))
    board.require_text(a,["insight","timing"])
    for card in b["cards"]:
        card.update(card_data(s,card))
        if s["ref"].get("develop") and card["level"]=="播放器页面配图":
            raise ValueError("播放器封面只能作检索线索，请选已读到的作品画面")
        if card["key"] in s["ref"].get("skip",[]):
            raise ValueError("这张图已经被用户否定")
    choice=s.get("look",{}).get("selected")
    if choice and choice!="delegate" and not any(x["key"]==choice for x in b["cards"]):
        raise ValueError("请把用户选择的图纳入参考板")
    b.update(insight=a["insight"],timing=a["timing"])
    # Older projects retain their original tool schema, without a design summary.
    if isinstance(a.get("design"),dict):
        b["design"]={k:a["design"][k].strip() for k in DESIGN_FIELDS if isinstance(a["design"].get(k),str)}
    development.enrich(s,b,a)
    if pref:=s.get("visual_choice"):
        # A visual preference can be an influence without authorizing any attachment.
        if pref["turn"]>=s.get("visual_feedback",-1) and pref["chosen"]:
            b["preferences"]=[dict(source=o["source"],number=o["number"],key=o["key"],
                                  card=next((i for i,c in enumerate(b["cards"],1) if c["key"]==o["key"]),None))
                              for o in pref["chosen"]]
    if director_study.enabled(s):
        director_study.map_beats(s,b,a.get("film_beats",[]))
        if director_study.shots(s) and "timing_from" in a:
            number=a["timing_from"]
            b["timing_from"]=0
            if type(number) is not int or number!=0:
                f=director_study.finding(s,number)
                if "整片节奏" in f.get("methods",[]):
                    b["timing_from"]=number
                    b["film_keys"]=list(dict.fromkeys(b["film_keys"]+f["keys"]))
                else:
                    b["timing_unverified"]=True
    elif s["ref"].get("film"):
        selection=attach_film(s,b,a.get("film_range",""))
        if s["ref"].get("guided"):
            film_study.map_beats(b,selection,a.get("film_beats",[]))
    if s["ref"].get("guided"):
        photos.prepare_cards(root,s,b,a)
        video_inputs.link_beats(b,a.get("film_beats",[]))
        materials.check_board(s,b)
        direction.resolve(s,b,a)


def attach_film(s,b,selection):
    if not has_film(s):
        if selection.strip() not in ("","舍弃"):
            raise ValueError("只有静图时请留空 film_range，不能引用原片时序")
        return
    if selection.strip()=="舍弃":
        b["timing"]="已看抽帧，未采用原片节奏。"+b["timing"]
        return
    match=re.fullmatch(r"(E\d+-\d+)\s+(\d+)\s*[-–—]\s*(\d+)",selection.strip())
    if not match:
        raise ValueError("请核对实际抽帧，用 E01-01 2-5 选段，或明确填「舍弃」")
    key,start,end=match.groups()
    start,end=int(start),int(end)
    row=s["evidence"].get(key,{})
    media=row.get("media",[])
    if not 1<=start<end<=len(media) or end>len(row.get("visuals",[])):
        raise ValueError("起止必须是已经看到的两张不同帧")
    frames=media[start-1:end]
    if not all("time" in x and x.get("group")==frames[0].get("group") for x in frames):
        raise ValueError("不能跨作品拼接或把静图当作原片")
    b["film_keys"]=row["visuals"][start-1:end]
    label=f"{key} 图 {start}–{end} · 约 {frames[0]['time']}–{frames[-1]['time']} 秒"
    b["timing"]=f"原片抽样 {label} · {frames[0]['work'][:80]}\n"+b["timing"]
    return media,start,end


def story_delegated(s):
    """Only explicit delegation of creative direction, never an image budget or a cast suggestion."""
    for item in reversed(s.get("items",())):
        text=item.get("content")
        if item.get("pool_answer") or item.get("role")!="user" or not isinstance(text,str) or text.startswith("我的参考素材"):
            continue
        text=text.partition("\n用户附带")[0]
        if re.search(r"让我选|我来选|先问我|给我选|我自己定|我来决定|不要自己决定",text):
            return False
        if re.search(r"(?:创意|故事|剧情|方向|全程|全部|全权|都|^|[，。；,])\s*(?:交给|由)?你(?:自己|来|自行|全权)?(?:决定|做主|发挥|定吧|看着办)"
                     r"|(?:创意|故事|方向|全程)(?:自由发挥|自行决定|不用问我|按我的剧本)|直接按(?:我给的|我的|这个|这份)?(?:剧本|脚本|分镜)"
                     r"|\b(?:you decide|your call|choose for me)\b",text,re.I):
            return True
    return False


def choice_tool(topics,*,confirm=False):
    return board.fn(CHOICE,"不同故事、关键人物关系或核心视觉先单独询问，推荐也要等用户选。制作方式在难分取舍时问。"+
        ("明确故事可给一项供确认或修改。参考图由系统自动展示。" if confirm else "选真实参考图用 ask_look。"),
        topic=dict(type="string",enum=topics),
        question=board.field("问一个能看懂的差异，可简述推荐哪项及依据。不要索要付费授权"),
        options=dict(type="array",minItems=1 if confirm else 2,maxItems=3,items=board.obj(dict(
            title=board.field("简短具体的方案名，不加字母序号"),
            change=board.field("创意写主角的开场、关键动作、最后一拍，展现两条路各自的效果。制作方式写合拍或拆拍的效果、返工取舍及已知时长。")))))


def choice_answered(s,topic):
    answer=s.get("project_choices",{}).get(topic)
    if co_selection.enabled(s):
        return bool(answer and answer.get("pick")!=-1 and
                    (topic=="创意方向" or answer["turn"]>s.get("revision",{}).get("turn",-1)))
    return bool(answer and answer["turn"]>s.get("revision",{}).get("turn",-1))


def story_fork(s,calls,topics):
    """Catch an unasked A/B already written in a development call, before executing its searches."""
    if ("创意方向" not in topics or not s.get("ref",{}).get("creative") or
            choice_answered(s,"创意方向") or story_delegated(s)):
        return None
    for i,c in enumerate(calls,1):
        if c.get("name")!=development.NAME:
            continue
        try:
            a=json.loads(c["arguments"])
            first=a["scene"].strip()
            other=a.get("alternative","").strip()
        except (KeyError,ValueError,AttributeError,TypeError):
            continue
        if not first or other in ("",first,"无","无需","已选","不适用","无备选","同上"):
            continue
        options=[]
        for label,line in (("方案一",first),("方案二",other)):
            # A model can supply a short title. Avoid splitting a sentence in the middle.
            title,sep,body=line.partition("｜")
            options.append(dict(title=title if sep and len(title)<=22 and title and body else label,
                                change=body if sep and len(title)<=22 and title and body else line))
        if options[0]["title"]==options[1]["title"]:
            options[0]["title"],options[1]["title"]="方案一","方案二"
        return i,dict(topic="创意方向",question="更想把哪一个故事拍成这支片？也可以组合两边的想法。",options=options)


def stage_choice(s,calls,topics,fork=None):
    # Even if the model paired the question with a render, no work is submitted.
    def skipped(reason):
        return dict(error=reason,no_charge=True,not_sent=True),[]
    staged={i:skipped("等待用户选择，本操作未执行。") for i in range(1,len(calls)+1)}
    i=fork[0] if fork else next(i for i,c in enumerate(calls,1) if c["name"]==CHOICE)
    try:
        a=fork[1] if fork else json.loads(calls[i-1]["arguments"])
        topic=a["topic"]
        if topic not in topics or (not s["ref"].get("autonomous") and choice_answered(s,topic) and not (co_selection.enabled(s) and topic=="创意方向")):
            raise ValueError("本阶段无需重复询问，请按已有答复继续。")
        board.require_text(a,["question"])
        options=[]
        for x in a["options"]:
            board.require_text(x,["title","change"])
            options.append(dict(key="",kind=topic,label=chr(65+len(options)),title=x["title"].strip(),change=x["change"].strip()))
        minimum=1 if co_selection.enabled(s) and topic=="创意方向" else 2
        if not minimum<=len(options)<=3 or len({x["title"] for x in options})!=len(options):
            raise ValueError(f"请给出 {minimum} 到 3 个不同的方案。")
        staged[i]=(dict(look=dict(topic=topic,question=a["question"].strip(),options=options,
                                  question_id=calls[i-1].get("call_id"))),[])
        if fork:
            staged[i][0].update(not_sent=True,no_charge=True,
                                notice="创意尚待选择，本轮未检索制作素材。根据用户答复重新制定检索词。")
    except (KeyError,ValueError,TypeError,AttributeError) as exc:
        staged[i]=skipped(str(exc)[:160])
    return staged


def ask(s,a):
    opts=[]
    for x in a["options"]:
        board.require_text(x,["title","change","source"])
        row=s["evidence"][x["source"]]
        n=x["number"]
        if type(n)!=int or not 1<=n<=len(row["visuals"]):
            raise ValueError("需要实际看过的图号")
        key=row["visuals"][n-1]
        vision.preview_bytes(key)
        if key in s["ref"].get("skip",[]) or any(z["key"]==key for z in opts):
            raise ValueError("请换不同的作品")
        opts.append({**x,"key":key,**card_data(s,x)})
    if s["ref"].get("autonomous"):
        if not 1<=len(opts)<=12:
            raise ValueError("请提供 1 至 12 张可看的候选图")
        return dict(look=dict(question=a["question"],options=opts))
    if not 2<=len(opts)<=4:
        raise ValueError("展示 2 至 4 个方向")
    return dict(look=dict(question="哪张更接近你喜欢的感觉？",options=opts))


def select(s,index,note):
    opts=s["look"]["options"]
    if s["look"].get("pool"):
        return co_selection.answer(s, index if isinstance(index,list) else ([] if index is None else [index]), note)
    if topic:=s["look"].get("topic"):
        if index is None and not note.strip():
            raise ValueError("请选择方案或输入意见")
        if index is not None and not -1<=index<=len(opts):
            raise ValueError("方案编号无效")
        if index and index>0:
            msg=f"我选{topic} {chr(64+index)}。"
        elif index==0:
            msg=f"{topic}请你权衡后决定，直接继续。"
        elif index==-1:
            msg="这些方案都不合适，请另想。"
        else:
            msg=""
        reply=msg+note.strip()
        s.setdefault("project_choices",{})[topic]=dict(turn=s["turn"],pick=index,reply=reply,
                                                       question_id=s["look"].get("question_id"))
        if co_selection.enabled(s):
            if index==-1:
                s["retry_topic"]=topic
            else:
                s.pop("retry_topic",None)
            if topic=="创意方向" and board.active_boards(s) and index!=-1:
                s["revised_at"]=s["turn"]
                s["visual_feedback"]=s["turn"]
        if index and index>0:
            chosen=opts[index-1]
            s["project_choices"][topic]["selected"]=chosen["title"]+" · "+chosen.get("change","")
        s.pop("look")
        if "prior_look" in s:
            s["look"]=s.pop("prior_look")
        s["items"].append(dict(role="user",content=reply))
        s["status"]="active"
        return
    if index is None:
        if not note.strip():
            raise ValueError("请输入修改意见或选择图片")
        # A written direction need not select, reject or delegate any image.
        s.pop("look")
        s["ref"].pop("replace",None)
        msg=""
    elif index==-1:
        s["ref"].setdefault("skip",[]).extend(x["key"] for x in opts)
        s["ref"]["replace"]=True
        s.pop("look")
        msg="换一组图。"
    else:
        if not 0<=index<=len(opts):
            raise ValueError("选图编号无效")
        pick=opts[index-1] if index else None
        s["look"]["selected"]=pick["key"] if pick else "delegate"
        msg=f"喜欢第{index}张 {pick['title']}，照这个方向做。" if pick else "请你选并继续做。"
        s["ref"].pop("replace",None)
    s.update(status="active",revised_at=s["turn"])
    s["items"].append(dict(role="user",content=msg+note))


def bind(root,s,c,b):
    if s["ref"].get("autonomous"):
        import visual_plan
        return visual_plan.bind(root,s,c,b)
    a=json.loads(c["arguments"])
    nums=list(dict.fromkeys(a["cards"]))
    board.require_text(a,["reason","prompt"])
    refs=[x.strip() for x in a["reference"].split("|") if x.strip()]
    carry=b and any(r.get("board_turn")==b.get("turn") and r["file"] in refs for r in s.get("renders",[]))
    lines=None if director_study.shots(s) else []
    if materials.required(s):
        if not b:
            raise ValueError("先确认商品参考和分镜，尚未提交图片。")
        materials.check_board(s,b)
    plate=text_plate=False
    if b and s["ref"].get("guided"):
        if director_study.shots(s) and b.get("film_beats"):
            image_inputs.select(s,b,a,nums,refs)
            text_plate=a.get("layer")==image_inputs.TEXT_SET
            plate=a.get("layer") in board.PLATE_LAYERS
        film_study.apply_beats(b.get("film_beats",[]),a.get("beats",[]),lines)
        if not plate and any(b["film_beats"][n-1].get("product_visible",materials.required(s)) for n in a.get("beats",[])):
            a["product_visible"]=True
        photos.bind_product(b,nums,a,lines)
        photos.bind_person(b,nums,a,s,refs)
        a["cards"]=nums
    if not b and not (s["ref"].get("draft_only") or (s["ref"]["offline"] and not available(s))):
        raise ValueError("请先看真实资料并 set_reference_board，出图写 cards 编号。无合适画面时换来源或说明限制。")
    if b and not nums and not carry and not text_plate:
        raise ValueError("参考板已选，请在 cards 指定要使用的卡号，或提供本版已生成的延续图。")
    if b and s["ref"].get("guided"):
        chosen={c.get("file") for i,c in enumerate(b["cards"],1) if i in nums}
        if any(f.startswith("assets/visual-") and f not in chosen for f in refs):
            raise ValueError("请按本镜卡号引用外部图片，不能跨用途引用其他附件")
    refs=development.apply(root,s,b,nums,refs,lines,text_plate=text_plate)
    for n in nums:
        if type(n)!=int or not 1<=n<=len(b["cards"]):
            raise ValueError("请核对所选参考板卡号")
        card=b["cards"][n-1]
        vision.preview_bytes(card["key"])
        file=card.get("file")
        source="文字转译"
        if file:
            p=src(root,file)
            im=asset(s["evidence"][card["source"]],card["number"])
            digest=card.get("sha256") or im.get("sha256")
            if digest and hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
                raise ValueError("附件已变化，请重选")
            if file not in refs:
                refs.append(file)
            source=f"附件{refs.index(file)+1}"
        role=card.get("role","")
        if lines is not None:
            lines.append(f"参考{n}（{source}）{role}采用：{card['adapt']}。舍弃：{card['exclude']}。")
    if len(refs)>4:
        raise ValueError("选定图片合计超过四张，请只用本镜需要的参考")
    for f in refs:
        src(root,f)
    a["reference"]="|".join(refs)
    if lines:
        add="\n仅将下列条件用于本帧对应的动作阶段，不把说明写在画面上。\n"+"\n".join(lines)
        if not a["prompt"].endswith(add):
            a["prompt"]+=add
    c["arguments"]=json.dumps(a,ensure_ascii=False)


def prepare(root,s,calls):
    if s["ref"].get("autonomous"):
        import autonomy
        return autonomy.prepare(root,s,calls)
    if (director_study.shots(s) and any(c["name"]==board.SET for c in calls)
            and any(c["name"] in (works.FIND,OPEN,"search_videos") for c in calls)):
        return {i:(dict(error="先取得新的参考画面，再决定分镜。",no_charge=True,not_sent=True),[])
                for i,c in enumerate(calls,1) if c["name"] not in (works.FIND,OPEN,"search_videos")}
    if any(c["name"]==director_study.NAME for c in calls):
        try:
            if len(calls)!=1 or not director_study.enabled(s):
                raise ValueError("study_reference 仅在开启独立研究的项目单独调用，收到发现编号后再决定拍法")
            return {1:(director_study.study(s,json.loads(calls[0]["arguments"])),[])}
        except (KeyError,ValueError,OSError,TypeError,IndexError,AttributeError) as exc:
            return {i:(dict(error=str(exc)[:220],no_charge=True,not_sent=True),[]) for i in range(1,len(calls)+1)}
    staged=board.stage(root,s,calls)
    books=board.active_boards(s)
    b=books[-1] if books else None
    asking=any(c["name"]==ASK for c in calls)
    for i,c in enumerate(calls,1):
        if c["name"]==board.SET:
            b=staged[i][0].get("board")
            if b and b.get("creative") and (notice:=direction.challenge(s,b)):
                staged[i]=(notice,[])
                b=None
        if c["name"]==board.REVIEW:
            direction.review(staged[i][0],s)
    for i,c in enumerate(calls,1):
        try:
            if s["ref"]["offline"] and c["name"] in (works.FIND,OPEN,development.NAME,"search_images","search_web","search_videos","read_page","find_in_page","browse_page"):
                raise ValueError("该项目不联网")
            if any(x["name"]==development.NAME for x in calls) and len(calls)>1:
                independent=(OPEN,"read_page","find_in_page","load_skill","inspect_brief","mcp__studio__list_assets",
                             "search_images","search_web","search_videos")
                if not s["ref"].get("guided") or c["name"] not in (development.NAME,*independent) or (
                        c["name"]==development.NAME and sum(x["name"]==development.NAME for x in calls)>1):
                    raise ValueError("先看定向检索结果，再决定参考板和出图。可并行核实独立资料")
            if any(x["name"]==rewatch.NAME for x in calls) and c["name"] not in (rewatch.NAME,OPEN,"search_videos","search_web","search_images"):
                raise ValueError("请先看清复看结果，再决定方案和出图")
            if asking:
                if len(calls)!=1 or s.get("look",{}).get("selected"):
                    raise ValueError("选图只需单独提交一次。已有选择时请直接继续。")
                staged[i]=(ask(s,json.loads(c["arguments"])),[])
            elif c["name"]=="render_image":
                if director_study.shots(s) and any(x["name"]==board.SET for x in calls):
                    raise ValueError("先接收分镜和实际附件回执，再按选定瞬间写生图提示词。未提交图片。")
                if s["ref"].get("replace"):
                    raise ValueError("先让用户看新的参考图")
                bind(root,s,c,b)
        except (KeyError,ValueError,OSError,TypeError,IndexError,AttributeError) as e:
            staged[i]=(dict(error=str(e)[:220],no_charge=True,not_sent=True),[])
    return staged


def record(s,calls,results,turn):
    for c,(data,pics) in zip(calls,results):
        if not isinstance(data,dict):
            continue
        fork=c["name"]==development.NAME and data.get("not_sent") and "look" in data
        if fork:
            look=data["look"]
            s.setdefault("story_proposals",{})[c["call_id"]]=look["question"]+"\n"+"\n".join(
                f"{o['label']} · {o['title']} · {o['change']}" for o in look["options"])
        if not fork:
            collect(s,turn,c,data)
        if data.get("error"):
            continue
        if (c["name"]==CHOICE or fork) and s.get("look"):
            s["prior_look"]=s["look"]
        if c["name"]==ASK and data.get("look",{}).get("pool"):
            s.setdefault("pool_history",[]).append(data["look"])
            s.pop("pool_retry",None)
        if (c["name"] in (ASK,CHOICE) or fork) and data.get("look"):
            s.update(status="choosing",look=data["look"])
        if c["name"]=="render_image" and data.get("file"):
            a=json.loads(c["arguments"])
            refs=[f for f in a["reference"].split("|") if f]
            b=(board.active_boards(s) or [{}])[-1]
            uses="参考卡 "+", ".join(map(str,a["cards"])) if a["cards"] else ("沿用已有图片" if refs else "无参考试做")
            if a.get("layer")==image_inputs.TEXT_SET:
                uses="场景底板 · 仅文字，不附图"
            elif a.get("layer")==image_inputs.SET:
                uses="场景底板 · "+uses
            if a.get("beats"):
                uses+=" · 本片第 "+"、".join(map(str,a["beats"]))+" 段"
            if b.get("product") and refs:
                used_roles=[c["role"] for c in b["cards"] if c.get("role") and c.get("file") in refs]
                if used_roles:
                    uses+=" · 实际附图 "+"、".join(used_roles)
            s.setdefault("renders",[]).append(dict(file=data["file"],turn=turn,id="图 "+str(len(s["renders"])+1),shot=a["reason"],reason=a["reason"],
                prompt=a["prompt"],references=refs,cards=a["cards"],board_turn=b.get("turn"),beats=a.get("beats",[]),
                reference_use=uses,person_use=a.get("person_use"),product_visible=a.get("product_visible"),
                layer=a.get("layer",image_inputs.FRAME)))
        if c["name"]==video_agent.THREE:
            video_agent.record_local(s,data,turn)
        if c["name"]==video_agent.EDIT and data.get("file"):
            clips=json.loads(c["arguments"])["clips"]
            b=(board.active_boards(s) or [{}])[-1]
            if b:
                cursor=0.
                periods=[]
                for clip in clips:
                    periods.append([round(cursor,3),round(cursor+clip["seconds"],3),clip["file"]])
                    cursor+=clip["seconds"]
                data.update(reference_check=dict(plan=b.get("planned_timing",b.get("timing")),actual=periods,
                    inspect=[card["check"] for card in b["cards"]],
                    prompt="按上面实际时段和参考的叙事目标复核开场、关键变化与品牌收尾，必要时重排节奏。不能从静帧推断动作已完成。"))
                if b.get("film_beats") and periods:
                    data["reference_check"]["transfer"]=film_study.edit_check(
                        b["film_beats"],periods,[r for k in ("renders","video_clips")
                                               for r in s.get(k,[]) if r["board_turn"]==b["turn"]])
                    b.setdefault("planned_timing",b["timing"])
                    b["timing"]=b["planned_timing"]+"\n\n实际剪辑 · "+" / ".join(
                        f"{start:g}–{end:g} 秒 {file}" for start,end,file in periods)
            s.setdefault("edits",[]).append(dict(file=data["file"],turn=turn,clips=clips,
                seconds=data.get("seconds") or round(sum(x["seconds"] for x in clips),3),
                **{k:data[k] for k in ("audio","verified","warning","layers","animated_layers","audio_cues") if k in data},
                stills_only=not data.get("animated_layers") and all(Path(x["file"]).suffix.lower() in PICTURES for x in clips)))


def finish(root,s,answer):
    revision=s.pop("revision",None)
    if revision and not any(x["turn"]>revision["turn"]
                            for group in ("renders","edits","video_clips") for x in s.get(group,[])):
        # A reply about an existing cut is a chat message, not a new cut.
        s.update(status="review",change=dict(feedback=revision["feedback"]))
        return answer
    latest=(board.active_boards(s) or [{}])[-1]
    if latest.get("product","").startswith("仅示意"):
        answer+="\n\n实物参考缺口 · "+latest["product"]
    if not s["ref"].get("autonomous") and not available(s):
        answer="本次没有读到可用参考画面。"+("已按要求试做。" if s["ref"].get("draft_only") or s["ref"]["offline"] else "可回复“继续找”或“无参考试做”。")+"\n\n"+answer
    elif not s["ref"].get("autonomous") and not any("time" in x for e in s.get("evidence",{}).values() for x in e.get("media",[])):
        answer+="\n\n本次只取得静态参考。没有从原片核实剪辑节奏。"
    renders=s.get("renders",[])
    edits=s.get("edits",[])
    if renders or edits:
        versions=s.setdefault("versions",[])
        slots={x["id"]:x["file"] for x in renders}
        files=list(slots.values())+[e["file"] for e in edits]
        files.extend("output/"+x.name for x in (root/"output").glob("*.md") if x.is_file())
        v=dict(id=len(versions)+1,slots=slots,files=files,answer=answer,project=dict(edits=edits[-1:]))
        if s.get("video",{}).get("required"):
            v.update(dynamic=not bool(s.get("video_gap")),gap=s.get("video_gap"))
        if revision:
            v.update(base=revision["base"],change=dict(feedback=revision["feedback"]))
        versions.append(v)
        s["current_version"]=v["id"]
        s["status"]="review"
    return answer
