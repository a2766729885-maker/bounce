"""Turn a verified inspiration into an independent production search and a shot constraint."""
import hashlib

import board
import director_study
import direction
import film_length
import materials
import works
from project import src
from react_agent import vision

NAME = "develop_reference"


def definition(study_first=False):
    p=board.field
    basis = (dict(finding=p("此前 study_reference 返回的主发现编号，用它发展本片拍法","integer"))
             if study_first else dict(
                 source=p("已实际看到的主参考 E 编号"), number=p("图号，从 1 开始","integer"),
                 observation=p("指出画面里能核对的具体关系或随时间发生的变化"),
                 principle=p("这个安排为什么有效？用可在不同场景复用的因果关系解释观众反应")))
    return board.fn(NAME,"用已研究的手法构想新表现，并按它找真实制作依据。结果返回后再选图。",
        **basis,
        drop=p("原作中应舍弃的具体布景、人物动作或呈现手法"),
        scene=p("本片用什么不同的情境、动作或调度实现同一目的？写出可见画面"),
        test=p("去掉原作符号后，成图上看见什么才说明效果成立"),
        keep=p("默认留空，原作仅提取原理。只在主图是要精确保留的指定主体或场景时，填用户明确要求保留的原话，允许主图作附件"),
        work_query=p("针对新表现的公开专业案例或短片检索词，含场景或关键动作"),
        visual_query=p("针对新情境找真实场景、使用方式或摄影案例的公开词"),
        photo_query=p("适合新场景的短英文实景照片关键词，找可作附件的参考；不需要则空"))

def active(s):
    if not s.get("ref",{}).get("develop"):
        return None
    latest=next((r for r in reversed(s.get("studies",[])) if r.get("development")),None)
    if latest and latest["turn"]<=s.get("film_after",-1):
        return None
    if latest and director_study.enabled(s) and latest["development"].get("finding") not in director_study.prior(s):
        return None
    if latest and latest["development"]["key"] in s["ref"].get("skip",[]):
        return None
    return latest

def eligible(row,n):
    media=row.get("media",[])
    return n<=len(row.get("visuals",[])) and 1<=n<=len(media) and media[n-1].get("level")!="播放器页面配图"

def usable(s):
    return any(eligible(row,n) and key not in s["ref"].get("skip",[])
               for row in s.get("evidence",{}).values() for n,key in enumerate(row.get("visuals",[]),1))

def needed(s):
    cfg=s["ref"]
    if not cfg.get("develop") or cfg["offline"] or cfg.get("draft_only") or cfg.get("replace"):
        return False
    if cfg.get("bad_development",0)>=2:
        return False
    if active(s):
        return False
    return usable(s)


def pending_research(s):
    """One chance to cover an omitted search before boarding, never retry an empty result."""
    if not director_study.shots(s) or board.active_boards(s) or s["ref"].get("bad_development"):
        return []
    row = active(s)
    if not row or not row["development"].get("treatment"):
        return []
    # A follow-up attempt, even an unsuccessful one, exhausts this reminder.
    if sum(bool(r.get("development")) for r in s["studies"]) > 1:
        return []
    d = row["development"]
    gaps = []
    if not d["searched_film"]:
        gaps.extend(director_study.missing_methods(director_study.prior(s).values(), d["treatment"]))
    if not d["searched_space"] and d["space"] in ("新置景", "待选品"):
        gaps.append("场景与走位")
    return gaps


def plan(s,a):
    if director_study.enabled(s):
        a=director_study.transfer(s,a)
    fields=("source","observation","principle","drop","scene","test")
    board.require_text(a,fields)
    scoped = director_study.shots(s) and a.get("treatment")
    if not scoped and not any(a.get(k,"").strip() for k in ("work_query","visual_query","photo_query","product_query","cast_query","visual_retry")):
        raise ValueError("请至少填写一项需要的检索词。只找实物填 product_query，只找人物填 cast_query。")
    n=a["number"]
    row=s.get("evidence",{}).get(a["source"],{})
    if type(n)!=int or not eligible(row,n):
        raise ValueError("主参考必须是之前实际看过的画面，请核对 E 编号和图号")
    key=row["visuals"][n-1]
    if key in s["ref"].get("skip",[]):
        raise ValueError("用户已经否定了这张参考")
    vision.preview_bytes(key)
    if a["scene"].strip() in (a["observation"].strip(),a["principle"].strip(),a["drop"].strip()):
        raise ValueError("请具体说明如何换到本项目的情境")
    keep=a.get("keep","").strip()
    if keep and not any(i.get("role")=="user" and isinstance(i.get("content"),str)
                        and not i["content"].startswith("我的参考素材") and keep in i["content"].split("\n用户附带的素材文件名")[0]
                        for i in s.get("items",[])):
        raise ValueError("保留原图需引用用户指定主体或场景的原话，否则 keep 留空")
    result=dict(**{k:a[k].strip() for k in fields},number=n,key=key,keep=keep,choice=a.get("choice","").strip())
    if scoped:
        result["alternative"]=a.get("alternative","").strip()
        result.update(treatment=a["treatment"], space=a["space"],
                      searched_film=bool(a.get("work_query","").strip()),
                      searched_space=any(a.get(k,"").strip() for k in ("visual_query","photo_query","visual_retry")))
    if director_study.enabled(s):
        result["finding"]=a["finding"]
        if director_study.tvc(s):
            f=director_study.finding(s,a["finding"])
            result.update(primary_use=f["use"],primary_keys=f["keys"],work=f["work"])
            if director_study.shots(s) and not director_study.candidates(s, [f]):
                result.update(primary_use="局部借鉴",limitation="没有匹配的主体广告，主体调度与节奏自主设计。")
    return result

async def search(root,s,a):
    a=direction.prepare_search(s,a)
    if materials.required(s) and not a.get("product_query","").strip() and not any(materials.candidates(s)):
        term=materials.product_query(s)
        if term:
            a={**a,"product_query":term}
            if isinstance(a.get("intent"),dict):
                a["intent"]={**a["intent"],"product":"按前轮公开品牌线索补找主推商品，需看图核实具体款式。"}
    try:
        d=plan(s,a)
    except (ValueError,KeyError,OSError,TypeError,AttributeError) as exc:
        return {"error":str(exc)[:180],"not_sent":True},[]
    seen={im["source"] for row in s["evidence"].values()
          for im in row.get("media",[]) if im.get("source")}
    seen.update(w["url"] for r in s.get("studies",[]) for w in r.get("works",[]) if w.get("url") and w.get("player"))
    keys={k for row in s["evidence"].values() for k in row.get("visuals",[])}
    target=film_length.first_target(s)
    work=a.get("work_query","").strip()
    visual=a.get("visual_query","").strip() or a.get("visual_retry","").strip()
    motion=a.get("motion_question","") if work else ""
    if work and d.get("treatment"):
        target=s["ref"].get("target_seconds")
        motion=motion.strip() or f"观察{d['treatment']}怎样交接注意力，核对先后景别、动作、机位与切点。"
    query=dict(work=works.work_terms(work,watch=bool(motion.strip()),target_seconds=target),
               visual=works.work_terms(visual,watch=False),photo=works.compact_query(a.get("photo_query",""),140),
               **{k:works.work_terms(a.get(k+"_query",""),watch=False) for k in ("product","cast")})
    contrast=works.work_terms(a.get("visual_retry",""),watch=False)
    if (s["ref"].get("creative") and d.get("space") in ("新置景","待选品") and query["visual"]
            and contrast and contrast.casefold()!=query["visual"].casefold()):
        query["contrast"]=contrast
    if not any(query.values()) and d.get("treatment"):
        return dict(development=d,level="沿用已有资料",notes=["沿用已核对画面，未发起新检索。"],
                    next="沿用已查看的资料。没有新检索结果，说明采用的依据和限制。"),[]
    if any(all(q.casefold()==r["queries"].get(k,"").casefold() for k,q in query.items()
               if k!="photo" or not work or k in r["queries"])
           for r in s.get("studies",[]) if r.get("queries")):
        return {"error":"检索词与之前相同。请按缺口换词，或直接使用已有资料。","not_sent":True},[]
    # A fresh query must not just return the original pixels with a different receipt ID.
    data,pics=await works.find(root,d["scene"],work,visual,a.get("photo_query",""),
        film=s["ref"]["film"],exclude=seen,exclude_keys=keys,motion_question=motion,target_seconds=target,supplement=True,
        require_product=materials.required(s),compare_sets="contrast" in query,
        **{k:a[k] for k in ("intent","visual_retry","product_query","cast_query") if k in a})
    if data.get("error"):
        return data,pics
    previous=active(s)
    if previous and previous["development"]["key"]==d["key"]:
        # Filling a missing lane must not erase product or location receipts for this direction.
        d["since"]=previous["development"].get("since",previous["turn"])
    data["development"]=d
    data["next"]="把制作图重新当成灵感看，尤其是服饰、人物、置景在同一张图里形成的关系。结合实物重审场景与收尾，优于原构想可以换方向。"
    if options:=data.get("scene_options"):
        d["scene_options"]=options
        if all(o["numbers"] for o in options):
            data["next"]+=" 根据用户的审美偏好调整场景与调度，在 design.setting 用图号注明取舍依据。" if s["ref"].get("interactive") else " 按 scene_options 图号比较两组实景在同一动作下的效果。在 design.setting 用一句话注明选、舍或组合的依据。"
        else:
            data["next"]+=" 置景对照未取得两组不同画面。只按实见图号取舍，不虚构另一组，也不必凑图。"
    if d.get("treatment") and any(len(w.get("times",[])) >= 2 for w in data.get("works",[])):
        data["next"]="先用 study_reference 单独研究补到的片段，按新依据重审拍法。"+data["next"]
    if materials.required(s):
        data["next"]+=" 商品图只是候选，先核对款式与来源。图不匹配时只补查商品，不要先写整份分镜。"
    if "finding" in d:
        data["next"]+=f"主发现 {d['finding']}，原作卡可选 {d['source']} 图 {d['number']}。本片各段在 film_beats 中标发现编号或 0。"
    if not pics:
        data.setdefault("notes",[]).append("未找到不同的制作画面。换词再找，或说明限制，不能声称已有新参考。")
    return data,pics

def enrich(s,b,a):
    if not s["ref"].get("develop") or s["ref"]["offline"] or s["ref"].get("draft_only"):
        return
    study=active(s)
    if not study:
        raise ValueError("先用 develop_reference 选实际看过的主图并按新表现寻找制作参考")
    d=study["development"]
    primary=next((c for c in b["cards"] if c["key"]==d["key"]),None)
    if director_study.enabled(s):
        f=director_study.finding(s,d.get("finding"))
        # Any observed image in the chosen finding can represent it on the board.
        if not primary:
            primary=next((c for c in b["cards"] if c["source"]==f["source"] and c["number"] in f["frames"]),None)
            if primary:
                d=dict(d,key=primary["key"],number=primary["number"])
        if primary:
            primary["observe"]=f["observe"]
    if not primary:
        raise ValueError(f"参考板需含原作 {d['source']} 图 {d['number']}，只迁移原理")
    # A follow-up look at an actual work found during development also counts.
    sources=set()
    since=d.get("since",study["turn"])
    for r in s["studies"]:
        if r.get("source") and r["turn"]>=since:
            if "rewatch" not in r or r["rewatch"]["source"] in sources:
                sources.add(r["source"])
    earlier={k for row in s["evidence"].values() if row["turn"]<since for k in row.get("visuals",[])}
    production=[i for i,c in enumerate(b["cards"],1) if c["source"] in sources and c["key"] not in earlier
                and c["level"]!="播放器页面配图"]
    rejected=a.get("reject_production","").strip()
    if not production and not rejected and not d.get("treatment"):
        raise ValueError("选一张新场景的实际制作参考，或在 reject_production 写明为何都不适用，别用旧图补数")
    if not d["keep"] and not (s["ref"].get("guided") and
          a["cards"][b["cards"].index(primary)].get("role")=="产品"):
        primary["file"]=""
    b.update(development=d,production=production,rejected="" if production else rejected)
    if not production and rejected:
        b["insight"]+="\n未采用新制作参考，"+rejected

def apply(root,s,b,nums,refs,lines,*,text_plate=False):
    if not b or not b.get("development"):
        return refs
    d=b["development"]
    study=active(s)
    if not study or study["turn"]>=b["turn"]:
        raise ValueError("画面方案已更新，请先用新一轮的参考更新参考板")
    if not d["keep"] and not b["development"].get("product_match"):
        media=s["evidence"][d["source"]].get("media",[])
        file=media[d["number"]-1].get("file") if len(media)>=d["number"] else None
        if file:
            # Explicit render_image.reference must not silently undo the board decision.
            original=src(root,file)
            digest=hashlib.sha256(original.read_bytes()).digest()
            refs=[f for f in refs if hashlib.sha256(src(root,f).read_bytes()).digest()!=digest]
    carry=any(r["file"] in refs for r in s.get("renders",[]))
    has_product=any(n in nums and c.get("role")=="产品" and c.get("file") for n,c in enumerate(b["cards"],1))
    if b["production"] and not text_plate and not any(n in b["production"] for n in nums) and not carry and not has_product:
        raise ValueError("请选择适用的制作卡，或承接本项目已生成的图")
    if lines is None:
        return refs
    if b.get("preferences") or (s.get("visual_feedback") and b["turn"]>s["visual_feedback"]):
        # The search hypothesis can be obsolete after a scene change.
        lines.append(f"本镜结合最新调度和置景：{b['direction']}。{b.get('design',{}).get('setting','')}")
        return refs
    if "finding" not in d:
        lines.append(f"目标效果：{d['principle']}")
    lines.extend([f"全片情境（仅画本镜指定的瞬间）：{d['scene']}",
                  f"实际调度以本镜描述和定稿方向为准：{b['direction']}",
                  f"不要复刻：{d['drop']}",f"画面验证：{d['test']}"])
    return refs
