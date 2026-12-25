"""Keep what makes a film work visible from research through the first image review."""
import re

import board


def contracts(tools):
    """Use decisions in existing calls. No extra planning or scoring calls."""
    p = board.field
    for tool in tools:
        name = tool["name"]
        spec = tool["parameters"]
        fields = spec["properties"]
        if name == "study_reference":
            fields["rejected"]=p("有多个候选时，按片名或组号写选用与舍弃的可见差别。只有预览就只比画面；只用静图时说明原片的局限。无可比对象可空。")
            row = fields["findings"]["items"]["properties"]
            row["effect"] = p("观众最想继续看哪一刻，为什么？写出画面中产生这种反应的关系，避免‘展示清楚’之类泛评。")
            row["without"] = p("抽掉哪一个具体条件，整段感染力就消失？连同造型、布景、声音或剪辑在其中的作用一起判断，仅谈能核对的内容。")
        elif name == "develop_reference":
            # Put the creative choice before narrowing the search to a particular set.
            spec["properties"] = {
                "finding": fields["finding"],
                "alternative": p("会改变故事、人物关系或核心视觉的另一支片应先 ask_choice，未选时填另一方案的开场与结果。已选、已委托或仅有拍法差别时留空。"),
                "choice": p("按用户选择说明主参考的吸引力如何成立。比较同一故事内的表现取舍，不替用户决定不同故事。"),
                **{k:v for k,v in fields.items() if k not in ("finding","choice")}}
            row = spec["properties"]
            row["scene"] = p("写出本片具体的开场与结果。产品特性、人物处境或视觉规则如何引出动作、空间、摄影与剪辑？留给新资料改变方案的余地。")
            row["cast_query"] = p("有人出镜且穿搭未定时，用主题、场合或文化线索查全身造型大片或 lookbook。有本人照片也可跨人选找穿搭，避免预先限定整套衣服。仅需选角时查人物。已有充分依据或不涉及留空。")
            row["intent"]["properties"]["cast"] = p("要比较的造型或选角依据。已有造型或用户指定整套穿搭时，注明沿用依据。不涉及留空。")
            row["visual_query"] = p("置景 A，找能启发人物与环境关系的美术作品。实地结构另用 photo_query。无需要可空。")
            row["visual_retry"] = p("新置景或待选品时，同批搜 B。保留同一动作，改变空间结构、人物关系或光源，不能只换同义词。已限定场景可比较同地两种调度，沿用原图或只补商品时留空。")
        elif name == board.SET:
            creative = board.obj(dict(
                signature=p("去掉文案后，哪一幅具体画面仍值得记住？原作最有吸引力的关系在此怎样重现或被更好的发现替代？"),
                styling=p("人物与环境如何相互定义？指出真实图号或片中时点、造型和场景的视觉联系，以及保住哪一处细节。不涉及人物就写主体与空间。"),
                payoff=p("以最后一帧能看见或听见的结果回答前面建立的期待。去掉品牌字还剩什么？若刻意停住，写清停在哪个不可替代的瞬间。"),
                ending=dict(type="string", enum=["随动作结束","声音或图形收束","定格或留白","独立标版"],
                            description="按实际收束方式归类。保持人物姿态给文字留区也算定格或留白。品牌可在任意时刻出现。")))
            spec["properties"] = {"creative": creative, **fields}
            spec["properties"]["production_route"]=board.obj(dict(
                mode=dict(type="string",enum=["整段生成","分段生成","混合制作","本地制作"],
                          description="按用户偏好和实际工具能力选。镜头数与生成次数可不同。"),
                plan=p("一句话说明本片怎样生成、怎样后期，影响选择的关键取舍是什么。保留用户指定拍法。")))
            fields["timing"] = p("从实际看到的动作或节奏发展剪辑。写明哪次注意力转移决定切点或延续，如何压缩或展开。不预切末段。")
            fields["design"]["properties"]["cast"] = p("出镜者的性格和动作、可见的全套搭配、材质与妆发。区分已核实单品与拟搭配。只指定人物时另行设计穿搭。候选未确认时仍设计完整原创角色。无人则写明。")
            fields["design"]["properties"]["setting"] = p("最终空间、陈设与走位。有两组实图时用实际图号说明取舍，哪处差异改变了主体动作或观感？若均不合适或缺图，说明自拟部分。")
            fields["insight"] = p("制作图改变了哪个决定？什么部分是自主设计？若舍弃关键表演、改成让字或独立尾板，写出实际的表达需要。")
        elif name == board.REVIEW:
            fields["impact"] = dict(type="string", enum=["成立","局部需修","方向失效","本帧不足判断"],
                description="先按本帧的任务判断参考产生的观感是否仍在。只核对可见部分，静帧不判节奏。丢掉主要表现力选方向失效。")
            fields["difference"] = p("第一眼看见了什么？对照本段参考与应有的吸引力，点出能看见的最大差距。再查穿帮和连续性。")
            fields["repair_result"] = dict(type="string", enum=["无返修目标","已解决","仍有偏差","无法确认"],
                description="有 repair 对照时核实指定偏差是否真被修好，逐项给出目标与实见，遮挡不能算通过。无 repair 时填无返修目标。")
        elif name == "render_image":
            fields["repair"] = p("若承接旧图并纠错，写出必须重新核验的可见差异和目标。单纯续镜、首次生成填空。")
        spec["required"] = list(spec["properties"])


def user_text(s):
    return "\n".join(i["content"].split("\n用户附带的素材文件名")[0] for i in s.get("items", [])
        if i.get("role")=="user" and isinstance(i.get("content"), str)
        and not i["content"].startswith("我的参考素材"))


def prepare_search(s, a):
    """Restore a missing styling lane in the existing parallel search, never send the brief."""
    cfg=s["ref"]
    if not cfg.get("creative") or not a.get("treatment"):
        return a
    intent = dict(a.get("intent") or {})
    if a.get("visual_retry") and not a.get("visual_query") and not intent.get("visual"):
        intent["visual"] = intent.get("photo") or "用备选美术作品核对空间与主体关系。"
    # One fallback search at most, no names or private material from chat.
    if (cfg.get("cast_focus") and not cfg.get("offline") and not cfg.get("draft_only")
            and not a.get("cast_query","").strip()
            and any(a.get(k,"").strip() for k in ("product_query","visual_query","visual_retry","photo_query","work_query"))
            # A supplied portrait can settle casting without settling wardrobe.
            and not intent.get("cast","").strip()
            and not any((r.get("queries") or {}).get("cast") or r.get("development") for r in s.get("studies",[]))
            and not re.search(r"不(?:要|用|许|必|需)?(?:再)?(?:查|搜|找)(?:索)?(?:模特|人|造型|穿搭|服装)|"
                              r"(?:仅|只)用已有|照图穿|(?:沿用|保留|照搬|保持).{0,8}(?:造型|穿搭|服装|衣服)|"
                              r"(?:造型|穿搭|衣服|服装)不(?:要)?(?:变|改|换)|不(?:要)?换装", user_text(s))):
        query = "character styling full look wardrobe campaign photography"
        if re.search("时装|穿搭|服装|鞋|穿用|运动服|外套|服饰", str(a.get("scene",""))+str(intent.get("basis",""))):
            query = "fashion campaign full look editorial styling portrait"
        a = {**a, "cast_query": query}
        intent["cast"] = "程序补查造型。只借剪裁、妆发、色彩与姿态，人物身份不随图引入。"
    return {**a, "intent": intent}


def resolve(s, b, args):
    if not isinstance(args.get("creative"), dict):
        return
    c = args["creative"]
    board.require_text(c, ("signature","styling","payoff","ending"))
    b["creative"] = {k:c[k].strip() for k in ("signature","styling","payoff","ending")}
    route=args.get("production_route")
    if isinstance(route,dict) and route.get("mode") and (plan:=route.get("plan","").strip()):
        b["production_route"]=dict(mode=route["mode"],plan=plan)
        # The existing plan view reads the first paragraph. Keep this out of media prompts.
        b["timing"]=b["timing"].rstrip()
        lead,sep,rest=b["timing"].partition("\n\n")
        b["timing"]=lead.rstrip()+"\n制作方式 · "+route["mode"]+" · "+plan+sep+rest
    b["insight"] += "\n" + "\n".join(label+" · "+c[key] for label,key in
        (("记忆点","signature"),("造型与空间","styling"),("最后一镜","payoff")))
    if s.get("direction_note"):
        b["reconsidered"] = s["direction_note"]["risks"]


def risks(s,b):
    """Specific reasons for one second look. A deliberate simple treatment is allowed."""
    issues=[]
    brief=user_text(s)
    beats=b.get("film_beats",[])
    if not beats:
        return issues
    last=beats[-1]
    c=b.get("creative",{})
    cast=b.get("design",{}).get("cast","")
    text=" ".join(last.get(k,"") for k in ("edit","adapt","camera"))
    # A decision to remove a packshot is not a decision to insert one.
    text=re.sub(r"(?:不再|不|放弃|去掉|取消|舍弃|避免|无需|没有)(?:切去|切|用|做|设|加|给|留|是|要|需要)?(?:独立|单独|静态|产品|商品|品牌|的)*(?:尾板|定版|标版|尾版|留白|字区|落版)", "", text)
    static = c.get("ending") in ("定格或留白","独立标版")
    padding = re.search(r"留白|留字|空墙|尾[板版卡]|标版|定版|排字|排版|字区|落版|静留|左字右|右字左|只剩呼吸|"
                        r"(?:字|标志|标识).{0,8}留空|(?:停住|静止|留满|固定排|片尾).{0,18}(?:字|标|文案|信息)|"
                        r"(?:产品|商品|标志|字标).{0,10}(?:静态|静止|停留)", text)
    requested = re.search(r"留白|定格|标版|定版|尾板|尾版|片尾.{0,10}(?:静|标|字)|end ?card|packshot",brief,re.I) and not re.search(
        r"(?:不|别|取消|去掉|避免).{0,6}(?:留白|定格|标版|定版|尾板|尾版|end ?card|packshot)", brief, re.I)
    if (static or padding) and not requested:
        issues.append("收尾又靠停留或让字。试把片名和字去掉，最后一次动作、视线、声音或画面变化能完成前面的期待吗？比较一个从本片生长出来的收法。")
    if s["ref"].get("cast_focus"):
        if re.search(r"不露|背对|背影|背侧|不可辨|不露脸|无人|不出镜|只见|不见正脸|不见脸",cast) and not re.search(
            "背影|背对|不露|侧背|背侧|只见|不出镜",brief):
            issues.append("提案弱化了人物表演。即使用原创演员，怎样让观众看懂人物态度和她带来的变化？")
        if not any(card.get("role") in ("人物","美术") and card.get("file") for card in b["cards"]):
            issues.append("还没选人物或美术制作图。核对已看过的造型、服装与空间，采用合适实图或说清如何借其他画面完成原创造型。")
    if len(beats)>1 and not b.get("timing_from") and not any(
        x.get("camera_from") or x.get("edit_from") for x in beats[:-1]):
        if any(set(f.get("methods",[])) & {"摄影","整片节奏","切镜衔接","镜内连续"}
               for study in s.get("studies",[]) for f in study.get("findings",[])):
            issues.append("已看片中有摄影或剪辑发现，主体段却全为自主安排。比较原片和本片的视点与节奏，保留能带来同样效果的拍法或说明改动。")
    return issues


def challenge(s,b):
    if not s["ref"].get("creative") or s.get("direction_note") or board.active_boards(s):
        return None
    issues=risks(s,b)
    if not issues:
        return None
    return dict(direction_note=dict(risks=issues, first=b["direction"]),
        notice="暂存第一稿，未生成。"+ " ".join(issues) +
        " 用已收集的素材重新提交完整方案。优先兑现原本看重的观感，有具体依据可以保留选择，在 insight 说清取舍。只提醒这一次。", not_sent=True)


def repair_target(s, book, args):
    """Revisit a requested correction alongside the actual image it was based on."""
    if not book.get("creative"):
        return
    refs=args.get("reference","").split("|")
    sources={r["file"] for r in s.get("renders",[]) if r.get("board_turn")==book["turn"]}
    target=args.get("repair","").strip()
    prior=next((f for f in refs if f in sources), "")
    if not target:
        for r in reversed(s.get("reviews",[])):
            pair=s.get("comparisons",{}).get(r["comparison"],{})
            if pair.get("file") in sources and pair["file"] in refs:
                if r["verdict"]=="revise":
                    target=r["action"]
                    prior=pair["file"]
                break
    return dict(target=target,before=prior) if target else None


def review(data,s):
    r = data.get("review")
    if not r:
        return
    pair=s.get("comparisons",{}).get(r["comparison"],{})
    if pair.get("repair") and r.get("repair_result")!="已解决":
        if r["verdict"]=="keep":
            r["verdict"]="limited"
        r["limit"]=(r.get("limit","")+" 返修目标尚未核实通过。"+pair["repair"]["target"]).strip()
        data["next"]="指出实际偏差，必要时换调度或分层制作。不可原样重试或称返修已完成。"
    if r.get("impact") not in ("方向失效","局部需修"):
        return
    if r["verdict"] == "keep":
        r["verdict"]="revise"
    if r["impact"] == "方向失效":
        data["next"]="回到该镜头的角色、场景和结尾目的。先更改造成问题的选择，必要时更新参考板或补查。保持已有授权边界，勿原样重试。"
