"""Video work in the normal tool loop. Approve exact batches, recover by ID only."""
import asyncio
import json
import re
import subprocess
from pathlib import Path

import board
import materials
import person_material
import video88
import video_models
import video_inputs
from api import log, read
from project import VIDEO, src

RENDER = "render_video"
EDIT = "mcp__studio__edit_timeline"
THREE = "mcp__studio__render_three"
LIMITED = re.compile(
    r"(?:只|仅|(?<!预)先)(?:想|要|做|出|看|写|给|生成|提供|需要|研究|找|搜|帮我)*"
    r"(?:[一二三四五六七八九十\d]+[个版张支份])?(?:剧本|脚本|文案|分镜|参考|策划|方案|创意|海报|图片|静帧|故事板|概念|预演|预览|提示词)"
    r"|(?:暂不|不用|不要|无需|别|不需要|先不)(?:做|生|生成|出|制作|提交|渲染)?(?:动态|成片|视频|影片)"
    r"|(?:storyboard|script|concept|stills?) only|no video", re.I)
PREVIEW = re.compile(
    r"(?:先|只|仅|暂时|预览|展示|列出|确认|看看|准备|给我看)[^。！？\n]{0,36}"
    r"(?:视频(?:生成)?(?:参数|设置|提示词)|生成参数|参数预览|参数草稿|(?:看|展示|列出|确认)参数)"
    r"|(?:视频生成参数|生成参数)[^。！？\n]{0,20}(?:确认|同意|审核|展示|预览)")


async def initialize(s):
    cfg=s["ref"]
    if not (cfg.get("enabled") and cfg.get("film")) or cfg.get("study_only") or cfg.get("offline"):
        return
    brief=s["items"][0]["content"].split("\n用户附带")[0]
    if not video88.token():
        s["video_unavailable"]=True
        return
    try:
        available=await video88.models()
    except Exception as exc:
        log("未能读取视频模型",type(exc).__name__)
        s["video_unavailable"]=True
        return
    names=[n for n in video_models.MODELS if n in available]
    if names:
        s["video"]=dict(models=names,required=not bool(LIMITED.search(brief)))
        if PREVIEW.search(brief):
            s["video"].update(required=True,preview=True)
    else:
        s["video_unavailable"]=True


def consultation(text):
    """Explicit questions about the current work do not grant or revoke a brief."""
    t=re.sub(r"\s+","",text).rstrip("?？。!！")
    if re.match(r"^(?:先)?(?:只讨论|只聊聊|只回答|先别动|先别改|先不要改)[，,:：。]",t):
        return True
    if re.search(r"你(?:来)?决定|就选哪个|你看着办|按你(?:的)?建议(?:来|做|改)|就按.{1,12}做",t):
        return False
    # A polite request can also end in 吗. Keep direct edits and mixed requests
    # on the ordinary production path, including an edit after an explanation.
    if t.endswith(("了吗","了没","过吗","是吗","对吗","是吧","对吧")) and not re.search(
            r"(?:帮我|替我|请你?|顺便|然后|接下来|给我)(?:先|再|直接|现在)?(?:改|换|做|生成|提交)",t):
        return True
    if re.search(r"(?:帮我|给我|替我|麻烦你|请你?|顺便|然后|接下来|[，,。！？!?]|^)"
                 r"[你再就先]{0,4}(?:现在|直接|继续|按.{0,24}?|把.{0,24}?)?"
                 r"(?:改|换|做|重做|重新|调|删|加|生成|制作|提交|出图|执行|取消|暂停|停止)",t):
        return False
    return bool(re.search(
        r"为什[么麼]|为啥|怎么回事|什么原因|怎么考虑|怎么决定|怎么选的|什么意思|依据是|"
        r"你(?:的意思|建议|觉得|认为|怎么看)|有没有必要|是否需要|是不是应该|有何区别|有什么区别|"
        r"解释一下|说说|分析一下|请问|想知道|想问一下|怎么想的|怎么设计的|"
        r"用(?:了|的是)哪|分别是|是什么|有哪些|有几[张段个种]|有没有用|能不能解释|"
        r"(?:是吗|对吗|是吧|对吧|怎么选|哪个好|哪个更好|哪种更好|合适吗|有必要吗)[?？。!！]*$|"
        r"^(?:why\b|what do you think\b|do you recommend\b|should we\b)",text.strip(),re.I))


def feedback(s,text):
    if not s.get("video"):
        return
    if consultation(text):
        return
    if PREVIEW.search(text):
        s["video"].update(required=True,preview=True)
    elif LIMITED.search(text) or text in ("暂不生成","先不生成","取消生成"):
        s["video"]["required"]=False
        s["video"].pop("preview",None)
    elif re.search(r"(?:制作|生成|导出|做|需要|继续|交付)(?:完整|动态|一支|这个|这条|的)*(?:视频|成片|TVC)",text,re.I):
        s["video"]["required"]=True
    s.pop("video_reminder",None)
    s.pop("video_gap",None)
    s.pop("video_reviewed",None)


def tools(s):
    if not s.get("video"):
        return []
    files={"type":"array","items":{"type":"string"}}
    return [board.fn(RENDER,
        "拟定视频生成草稿。先完成参考板，再单独或并列调用本工具。用户先在网页看实际输入和参数，只有明确点击确认才提交本批。之后回传文件、实帧和音轨标记。"
        "选择合适的时长、输入和运镜，剪辑时可取其中一段。端点1支持首帧，2支持首尾帧。模型规格如下\n"+
        video_models.guide(s["video"]["models"]),
        model={"type":"string","enum":s["video"]["models"]},
        purpose=dict(type="string",enum=["成片","技术预演"],description="按委托准备成片。仅用户明确要求或同意预演时选技术预演，不能自行降级替换原表演。"),
        reason=board.field("简述覆盖镜头、本版已有画面验证了什么、为何采用此种输入、主要风险和素材分工。涉及剪辑余量时说明生成几秒、成片用几秒。技术预演注明未验证项。"),
        omissions=dict(type="array",items=board.obj(dict(
            card=board.field("本段明确未用的制作卡号","integer"),
            reason=board.field("这张图的具体限制和替代做法。人物受限不影响独立商品或场景。"))),
            description="仅列有具体冲突或替代做法的未用卡。制作草稿不上传，权限待核实的制作图仍放进 images，留到提交前确认。其余填 []。"),
        mode={"type":"string","enum":["text","first","pair","reference"]},
        images=dict(files,description="按段落的 asset_cards 填拟附的实际路径。reference 按图序说明外貌、产品和置景分工。first 首帧，pair 先首后尾，text 留空。"),
        videos=dict(files,description="仅 reference 可传本项目视频文件，其他填 []"),
        beats={"type":"array","items":{"type":"integer"},"description":"对应本片 film_beats 段号，从1起。无分段填 []"},
        seconds=board.field("本次生成整秒数","integer"),resolution=board.field("如 720p"),
        ratio=board.field("如 16:9 或 9:16"),
        prompt=board.field("实际视频指令。按时间描述本次覆盖的动作、构图、运镜、切换与声音，符合分镜意图。"))]


def production_advice(b):
    """Read actual cut boundaries. Never change the storyboard or submit extra jobs."""
    beats=b.get("film_beats",[])
    if not beats or any("join" not in beat for beat in beats):
        return ""
    groups=[]
    first=1
    for i,beat in enumerate(beats,1):
        if beat["join"]=="切镜衔接" or i==len(beats):
            groups.append(str(i) if first==i else f"{first}–{i}")
            first=i+1
    route=b.get("production_route",{})
    summary=(f"原定{route['mode']}，{route['plan']}。" if route else "")
    summary+=f"按切点共 {len(groups)} 个镜头（段号 "+ " / ".join(groups)+"）。"
    summary+="镜头数不决定请求数。一次可生成多镜，同一镜头也可衔接多段素材。以用户偏好和模型能力为据。"
    text=" ".join([b.get("design",{}).get("sound",""),b.get("timing","").split("\n\n")[0]]+
                  [str(x.get(k,"")) for x in beats for k in ("edit","adapt")])
    if re.search(r"BPM|同步|对拍|卡点|静音|抽走|停奏|口型|对嘴|\d+\.\d+\s*秒",text,re.I):
        summary+="按实际接触、口型复核同步。精确的停声、落音交给时间线，不能只靠提示词。"
    if re.search(r"角标|字标|动效|字幕|叠字|图形动画|logo",text,re.I):
        summary+="精确字标与图形可后期分层叠加。"
    return summary


def status(s):
    """Only live project constraints. Video capabilities belong to the available tool."""
    if not s.get("video"):
        return "本项目未接通视频生成。按需求交付可用素材并注明动态部分缺口。" if s.get("video_unavailable") else ""
    if not s["video"]["required"]:
        return "仅按用户指定范围交付阶段成果，不提交视频。"
    extra="目标是按时长剪好的动态视频。"
    if books:=board.active_boards(s):
        if note:=production_advice(books[-1]):
            extra+="\n"+note
    if s["video"].get("preview"):
        extra+="\n本次先交付待确认的参数预览。通过 render_video 保存本地草稿并停下。优先复用已有输入，不要自行提交素材，用户未点击确认时不生成视频。"
    if s.get("video_reminder"):
        extra+="\n交付复核发现"+s["video_reminder"]+"。能继续制作时请调用工具，遇到真实阻碍就明确说明。"
    extra+=video_inputs.guide(s)
    extra+=person_material.instructions(s)
    if parked:=current_drafts(s):
        extra+="\n用户暂缓生成这些视频草稿："+json.dumps([d["label"] for d in parked],ensure_ascii=False)
        extra+="。保留它们，不重新请求、不重复准备。按已定分镜继续做其他独立片段的素材和参数。缺上段尾帧时只记录依赖，不能编造已生成的文件。其余片段都准备完就简短说明进展，等待用户恢复草稿。"
    return extra


def current_drafts(s):
    board_turn=(board.active_boards(s) or [{}])[-1].get("turn")
    return [d for d in s.get("deferred_videos",[]) if d["board_turn"]==board_turn]


def approval(root,s,calls,*,deferred=(),edited=False):
    if not s.get("video",{}).get("required") or s["ref"].get("replace"):
        raise ValueError("当前不允许生成视频")
    b=(board.active_boards(s) or [{}])[-1]
    if not b and (s["ref"].get("autonomous") or not s["ref"].get("draft_only")):
        raise ValueError("请先完成本片的参考板，再提交视频")
    if materials.required(s):
        if not b:
            raise ValueError("请先确认实物商品及分镜")
        materials.check_board(s,b)
    plans=[]
    for index,call in enumerate(calls):
        if call["name"]!=RENDER:
            raise ValueError("视频须单独一批。先完成有依赖的素材或其他工具调用。")
        if index in deferred:
            # An unavailable image in an excluded clip must not stop its siblings.
            # Restoring it always goes through plan() and preview again.
            plans.append(s["pending_video"]["plans"][index])
            continue
        a=json.loads(call["arguments"])
        beats=a["beats"]
        n=len(b.get("film_beats",[]))
        if (not isinstance(beats,list) or n and not beats
                or any(type(i)!=int or not 1<=i<=n for i in beats)):
            raise ValueError(f"请核对本片的分段编号，共 {n} 段。没有分段时填 []")
        plan=video_models.plan(root,a,s["video"]["models"])
        plan.update(video_inputs.metadata(b,a))
        plan.update(beats=beats,board_turn=b.get("turn"),
                    timeline=[dict(number=i,start=b["film_beats"][i-1]["start_s"],
                                   end=b["film_beats"][i-1]["until_s"]) for i in beats])
        plans.append(plan)
    turn=s["turn"]+1
    data=[root.name,turn,calls,plans]
    batch=dict(turn=turn,plans=plans)
    if deferred:
        if len(set(deferred))>=len(plans) or any(type(i)!=int or not 0<=i<len(plans) for i in deferred):
            raise ValueError("请至少保留一段，或暂缓整批继续准备后续。")
        batch["deferred"]=sorted(set(deferred))
        data.append(batch["deferred"])
    if edited:
        batch["calls"]=calls
    return dict(batch,token=video88.fingerprint(data))


def pending_output(root,pending):
    if "calls" in pending:
        return pending["calls"]
    return read(root/f"turn-{pending['turn']:02}.json")["output"]


def review_proposal(root,state,calls,batch):
    # Only a new proposal enters here. Replaying a pending approval must never
    # silently add files after a user has edited or inspected the draft.
    corrected=video_inputs.complete_inputs(state,calls,batch,root=root)
    if corrected!=calls:
        batch=approval(root,state,corrected,edited=True)
    notice=video_inputs.review_new(state,batch)
    if notice and corrected==calls:
        notice+=" 当前模型规格或可用文件不满足补图要求时，请调整输入。"
    b=(board.active_boards(state) or [{}])[-1]
    route=b.get("production_route",{}).get("mode")
    beats=b.get("film_beats",[])
    # An independent insert or alternative take doesn't establish the full film's route.
    if route in ("整段生成","分段生成") and len(beats)>1:
        parts=[set(p["beats"]) for p in batch["plans"]]
        full=set(range(1,len(beats)+1))
        if route=="分段生成" and parts==[full]:
            notice=(notice+" 原方案为分段生成，当前草稿用一次请求覆盖全片。").strip()
        elif route=="整段生成" and full not in parts and set().union(*parts)==full:
            notice=(notice+f" 原方案为整段生成，当前草稿用 {len(parts)} 次请求覆盖全片。").strip()
    return batch,notice


def deferred_result():
    return ({"deferred":True,"not_sent":True,
             "notice":"用户暂不生成这段，已保存参数。继续准备其他独立片段，勿重复申请本段。"},[])


def park(s,turn,index,call,plan):
    times="、".join(f"{x['start']:g}–{x['end']:g} 秒" for x in plan["timeline"])
    label=f"第 {turn} 轮 · 片段 {index+1:02}"+(" · "+times if times else "")
    s.setdefault("deferred_videos",[]).append(dict(
        id=f"{turn}-{index}",label=label,board_turn=plan["board_turn"],plan=plan,call=call))


def existing(root,turn):
    return any(root.glob(f"v{turn:02}-*.json"))


async def review_edit(root,data,args):
    if not data.get("file") or not (data.get("renderer") or data.get("animated_layers")
            or any(Path(x["file"]).suffix.lower() in VIDEO for x in args.get("clips",[]))):
        return data,[]
    try:
        meta,pics=await asyncio.to_thread(video88.review,src(root,data["file"],VIDEO))
    except (OSError,ValueError,subprocess.SubprocessError):
        return dict(data,warning="未能解码输出画面，请检查时间线和素材。"),[]
    if data.get("renderer") and meta["different_samples"]<2:
        data=dict(data,warning="三维素材未核实运动，请检查几何体与相机关键帧。")
    return dict(data,verified=meta),pics


def record_local(s,data,turn):
    """Only decoded outputs enter the project catalogue. No provider job or billing receipt."""
    meta=data.get("verified")
    if not meta or not data.get("file"):
        return
    b=(board.active_boards(s) or [{}])[-1]
    s.setdefault("video_clips",[]).append(dict(file=data["file"],turn=turn,
        board_turn=b.get("turn"),beats=[],local=True,inputs=[],trial=False,
        model=data.get("renderer","Three.js"),reason="本地三维素材，待剪辑复核",
        seconds=meta["seconds"],audio=meta["audio"],different_samples=meta["different_samples"]))


def record(s,calls,results,turn,plans):
    for i,(c,(data,_)) in enumerate(zip(calls,results)):
        if c["name"]!=RENDER:
            continue
        if data.get("deferred"):
            park(s,turn,i,c,plans[i])
            continue
        if not data.get("file"):
            s["video_issue"]=data.get("error","视频未生成")
            continue
        a=json.loads(c["arguments"])
        s.setdefault("video_clips",[]).append(dict(file=data["file"],turn=turn,
            board_turn=(board.active_boards(s) or [{}])[-1].get("turn"),beats=a["beats"],
            trial=video_inputs.is_trial(plans[i]),inputs=[x["file"] for x in plans[i]["inputs"]],
            model=data["model"],seconds=data["seconds"],reason=a["reason"],audio=data["audio"],
            receipt=data["receipt"],different_samples=data["different_samples"]))


def gap(s):
    if not s.get("video",{}).get("required"):
        return ""
    if drafts:=current_drafts(s):
        return f"已保留 {len(drafts)} 段视频草稿，尚未提交"
    edit=(s.get("edits") or [{}])[-1]
    if not edit or edit.get("stills_only"):
        return "还没有剪出动态成片"
    if any(r["turn"]>edit["turn"] for k in ("renders","video_clips") for r in s.get(k,[])):
        return "新素材尚未剪入本版成片"
    if not edit.get("verified") or edit["verified"]["different_samples"]<2 or edit.get("warning"):
        return "成片的画面变化或时长还未通过核对"
    tests={x["file"] for x in s.get("video_clips",[]) if x.get("trial")}
    if any(x["file"] in tests for x in edit["clips"]):
        return "当前剪辑包含技术预演片段，仍待核对正式方案"
    sources={x["file"] for x in s.get("video_clips",[]) if x["different_samples"]>1}
    sources.update(x for x in s["ref"].get("assets",[]) if Path(x).suffix.lower() in VIDEO)
    route=(board.active_boards(s) or [{}])[-1].get("production_route",{})
    # Animated titles alone cannot turn a photographic storyboard into a performed film.
    motion_design=route.get("mode")=="本地制作" and edit.get("animated_layers")
    if not motion_design and not any(x["file"] in sources for x in edit["clips"]):
        return "时间线缺少可核实的动态视频源"
    target=s["ref"].get("target_seconds")
    if target and abs(target-edit["verified"]["seconds"])>.06:
        return f"导出时长与目标 {target:g} 秒不符"
    return ""


def should_continue(s,reason):
    # One correction for premature completion. A question, a refusal or a failed job must not loop.
    if not reason or s.get("video_reminder") or s.get("video_issue") or current_drafts(s):
        return False
    since=max(s.get("revised_at",0),s.get("revision",{}).get("turn",0),s.get("video_feedback_turn",0))
    return any(x["turn"]>since for k in ("boards","renders","edits","video_clips") for x in s.get(k,[]))
