"""Lean project receipts. A reference, a design decision and an attachment are distinct."""
import hashlib
import json
import math
import re

import board
import director_study
import photos
import reference
from project import src
from react_agent import official, vision

BASIS = [*reference.DESIGN_FIELDS, "timing"]
ROLES = ["原理","产品","人物","场景","美术"]


def definition():
    p=board.field
    card=board.obj(dict(**board.CARD,role=dict(type="string",enum=ROLES,
        description="仅借鉴用原理。可附图的造型、道具等用美术，场景用场景。"),
        basis=dict(type="array",items=dict(type="string",enum=BASIS),
                   description="这张图实际支持哪些设计项。例如穿搭用 cast，投影关系可用 setting，勿自动等同于灯光。")))
    beat=board.obj(dict(
        start_s=p("开始秒","number"),until_s=p("结束秒","number"),
        adapt=p("画面、动作与变化"),camera=p("怎么拍"),edit=p("如何衔接或持续"),
        transfer=p("具体设计依据或待试的问题，无则空"),finding=p("对应已记录发现编号，无填0","integer"),
        asset_cards=dict(type="array",items={"type":"integer"},description="本段准备实际附上的制作卡序号，无则 []")))
    return board.fn(board.SET,"展示或修订制作方案。可以只做画面或一镜到底。无需先研究或检索。没有参考、没有分镜时相应数组可空。无需的文字留空。",
        direction=p("当前创作主张与可见结果"), insight=p("选择依据、已验证与未验证的部分"),
        design=board.obj({k:p(v) for k,v in reference.DESIGN_FIELDS.items()}),
        timing=p("整体节奏或视线顺序"), timing_from=p("有整片节奏发现填编号，无填0","integer"),
        cards=dict(type="array",items=card),film_beats=dict(type="array",items=beat),
        production_route=board.obj(dict(mode=dict(type="string",enum=["整段生成","分段生成","混合制作","本地制作","待定"]),
                                        plan=p("制作方式与取舍，可随试作调整"))))


def confirmed(s):
    return (not s["ref"].get("creative") or
            reference.choice_answered(s,"创意方向") or reference.story_delegated(s))


def lookup(s,source,number):
    row=s.get("evidence",{}).get(source,{})
    keys=row.get("visuals",[])
    if (type(number)!=int or not 1<=number<=len(keys) or row["turn"]>s["turn"]):
        raise ValueError(f"请核对已看过的图号 {source}#{number}")
    key=keys[number-1]
    item=reference.asset(row,number)
    if key in s["ref"].get("skip",[]) or key!=item.get("preview",key) or item.get("level")=="播放器页面配图":
        raise ValueError("请用未被否定、已看到的真实参考画面")
    vision.preview_bytes(key)
    card=dict(source=source,number=number,key=key)
    card.update(reference.card_data(s,card))
    return card


def materialize(root,s,card):
    if card.get("time") is not None:
        raise ValueError("视频抽帧仅用于研究。要附图请选制作静图。")
    if not card.get("file"):
        if s["ref"]["offline"]:
            raise ValueError("离线项目只能使用本地素材")
        photos.use_seen_photo(root,card)
    path=src(root,card["file"])
    digest=card.get("sha256") or reference.asset(s["evidence"][card["source"]],card["number"]).get("sha256")
    if digest and hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
        raise ValueError("已见素材内容变化，请重新核对")
    return card["file"]


def save(root,s,a,turn):
    if not confirmed(s):
        raise ValueError("先用 ask_choice 让用户确认开放创意。试画可以直接用 render_image，无需先定稿。")
    board.require_text(a,["direction"])
    cards=[]
    for row in a["cards"]:
        board.require_text(row,["adapt"])
        c=lookup(s,row["source"],row["number"])
        if c["key"] in {old["key"] for old in cards}:
            raise ValueError("同一张图请合并用途，一个 basis 可以包含多项")
        if row["role"] not in ROLES or any(field not in BASIS for field in row["basis"]):
            raise ValueError("请核对参考用途")
        c.update({k:row[k] for k in (*board.CARD,"basis","role")})
        if c["role"]=="原理":
            c["file"]=""
        else:
            materialize(root,s,c)
        cards.append(c)
    beats=a["film_beats"]
    facts=director_study.prior(s)
    covered=[]
    for row in beats:
        start,end=row["start_s"],row["until_s"]
        if (not all(type(t) in (float,int) and math.isfinite(t) for t in (start,end))
                or not 0<=start<end):
            raise ValueError("时段应为递增的非负秒数")
        board.require_text(row,["adapt"])
        for n in row["asset_cards"]:
            if type(n)!=int or not 1<=n<=len(cards) or not cards[n-1].get("file"):
                raise ValueError("asset_cards 只选方案中有附件的卡号")
        number=row.pop("finding",0)
        if number:
            if number not in facts:
                raise ValueError("请用已记录的研究编号，未单独记录填0")
            fact=facts[number]
            covered.extend(fact["keys"])
            row.update(finding=number,effect=fact["effect"])
    rhythm=a["timing_from"]
    if rhythm:
        if facts.get(rhythm,{}).get("use")!="广告整体":
            raise ValueError("整体节奏需要全片依据。借局部请在具体时段说明，timing_from 填 0")
        covered.extend(facts[rhythm]["keys"])
    book=dict(turn=turn,direction=a["direction"],timing=a["timing"],insight=a["insight"],cards=cards,
              design=a["design"],product=a["design"].get("subject",""),film_beats=beats,
              film_keys=list(dict.fromkeys(covered)),timing_from=rhythm,production_route=a["production_route"])
    return book


def bind(root,s,call,book):
    """Resolve exactly the model's requested attachments. Do not append plan prose."""
    args=json.loads(call["arguments"])
    board.require_text(args,["reason","prompt"])
    refs=[]
    pool=(book or {}).get("cards",[])
    for token in args["reference"].split("|"):
        token=token.strip()
        if not token:
            continue
        if match:=re.fullmatch(r"(E\d+-\d+)#(\d+)",token):
            c=lookup(s,match[1],int(match[2]))
            c["role"]="美术"
            token=materialize(root,s,c)
        src(root,token)
        refs.append(token)
    if book and args.get("person_use")=="对照外观" and any(c.get("role")=="人物" for c in pool):
        photos.bind_person(book,args["cards"],args,s,refs)
    for n in args["cards"]:
        if type(n)!=int or not 1<=n<=len(pool) or not pool[n-1].get("file"):
            raise ValueError("只有当前板中有文件的制作卡可附图。无板试帧请传 reference 和空 cards")
        refs.append(materialize(root,s,pool[n-1]))
    refs=list(dict.fromkeys(refs))
    if len(refs)>official.image_limit():
        raise ValueError(f"当前生图请求至多附 {official.image_limit()} 张。请按视觉目的选择。")
    if any(type(n)!=int or not 1<=n<=len((book or {}).get("film_beats",[])) for n in args["beats"]):
        raise ValueError("请核对关联分镜编号。无分镜或只探索时 beats 填 []")
    if args.get("person_use")=="对照外观" and not refs:
        raise ValueError("对照外观需要实际人物附件")
    args["reference"]="|".join(refs)
    call["arguments"]=json.dumps(args,ensure_ascii=False)
