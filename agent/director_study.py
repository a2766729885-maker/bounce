"""A receipt-backed reading of other work, separate from proposing our film."""
import math
import re

import board
import film_choice
import film_length
import film_study
from react_agent import vision

NAME = "study_reference"
METHODS = ("表演调度", "摄影", "镜内连续", "切镜衔接", "整片节奏", "结尾")


def missing_methods(findings, treatment):
    """An acting reference need not also be a reference for the planned edit."""
    seen = {m for f in findings for m in f.get("methods", [])}
    if treatment == "待比较":
        return [] if seen.intersection(("镜内连续", "切镜衔接")) else ["镜头衔接"]
    wanted = ("镜内连续", "切镜衔接") if treatment == "两者结合" else (treatment,)
    return [m for m in wanted if m and m not in seen]


def shots(s):
    """Only new TVC runs use the revised tool contracts. Keep pending projects replayable."""
    return tvc(s) and s["ref"].get("shot_design", False)


def cast_requested(brief):
    """A casting suggestion is a search priority, not confirmation of a spokesperson."""
    if re.search(r"无人出镜|不出镜|不露脸|纯(?:商品|产品|静物)|(?:仅|只)(?:做|用|拍)?(?:商品|产品|配音|旁白)|"
                 r"(?:不用|不需要|不要|无|不含|不选|没有)(?:任何|真人|明星)?(?:代言人?|模特|人物|演员|人出镜)|"
                 r"product[ -]only|no (?:people|actors|models)|voice[ -]?over only", brief, re.I):
        return False
    return bool(re.search(r"代言人?|出镜|主演|模特|女主|男主|人物表演|演员|群像|运动员|舞者|跑者|"
                          r"\b(?:ambassador|spokesperson|starring|actor|actress|model wearing)\b", brief, re.I))


def cast_focus(s):
    return shots(s) and s["ref"].get("cast_focus", False)


def can_retry(s):
    cfg = s["ref"]
    return (shots(s) and cfg.get("attempts", 0) < 2 and cfg.get("invalid", 0) < 2
            and not any(r.get("retry_fit") for r in s.get("studies", []))
            and not any(r.get("development") for r in s.get("studies", [])))


def retry_fit(s):
    """One targeted search after an explicit mismatch, even if playback succeeded."""
    if not shots(s) or s["ref"].get("invalid", 0) >= 2:
        return False
    for r in reversed(s.get("studies", [])):
        if "findings" in r:
            return bool(r.get("retry_fit"))
        if r.get("fit_search") or r.get("rewatch",{}).get("from_preview"):
            return False
    return False


def reread(s):
    if not shots(s):
        return False
    # A second film or close viewing can answer a question the main film could not.
    last = next((r for r in reversed(s.get("studies", [])) if "findings" in r), None)
    if not last or board.active_boards(s):
        return False
    for row in s.get("evidence", {}).values():
        if row["turn"] <= last["turn"]:
            continue
        groups = {}
        for img, key in zip(row.get("media", []), row.get("visuals", [])):
            if ("time" in img and img.get("group") and not img.get("preview_only") and key not in s["ref"].get("skip", [])
                    and img.get("level") != "播放器页面配图"):
                groups.setdefault(img["group"], set()).add(img["time"])
        if any(len(times) >= 2 for times in groups.values()):
            return True
    return False


def tvc(s):
    return enabled(s) and s["ref"].get("tvc_primary", False)


def definition(tvc_primary=False, shot_design=False):
    p = board.field
    spec = board.fn(NAME, "仅记录原作的导演选择及作用，单独调用。只用此前返回的实际画面。",
        findings=dict(type="array", description="只选有启发的发现。全不适用时传空数组并填写舍弃原因。",
            items=board.obj(dict(
                source=p("此前实际看过的回执编号，如 E01-01"),
                frames=dict(type="array", minItems=1, items={"type":"integer"},
                            description="挑出足以核实这个发现的关键图号。同一片源按时间排列，可不连续。单图只写一个图号。"),
                observe=p("可看到的画面关系或变化，标明具体导演选择"),
                effect=p("这样的安排如何影响观众注意力、情绪或信息获取？只写观感，不带原作专有名词或造型"),
                without=p("若删去、调换或改用常见处理，会失去什么"),
                principle=p("跨题材仍有用的手法及适用条件，不写本片方案")))),
        rejected=p("舍弃哪些参考和理由。已有视频却只采用静图时说明视频的局限，其余可留空"))
    if tvc_primary:
        item = spec["parameters"]["properties"]["findings"]["items"]
        item["properties"]["use"] = dict(type="string", enum=["广告整体","广告片段","仅视觉"],
            description="根据实际内容判断适用范围。非广告、照片、单帧和仅可借用造型的参考选仅视觉。")
        if shot_design:
            item["properties"].update(
                methods=dict(type="array", items=dict(type="string", enum=list(METHODS)),
                    description="仅列选帧实际支持的手法。摄影指可判断的机位或运镜，镜内连续指可见的连续调度。切镜不明就不标切镜衔接。静图填 []。"),
                fit=dict(type="string", enum=["主体","辅助"],
                         description="这段时序能指导本片主体叙事才选主体。仅有产品特写、片尾等局部启发时选辅助。"),
                performance_frames=dict(type="array", items={"type":"integer"},
                    description="从 frames 选能看出主角参与产品表现的不同时间点图号。无人、局部手脚、偶然入画、单图填 []。"),
                camera=p("用背景、构图或遮挡说明固定、运镜或无法确定，分清人物动作。仅视觉填空"),
                edit=p("哪几个景别怎样连接或停留，叙事有何变化？区分实际看到与推测。仅视觉填空"))
        item["required"] = list(item["properties"])
    return spec


def enabled(s):
    cfg = s.get("ref", {})
    return cfg.get("study_first", False) and not (cfg.get("offline") or cfg.get("draft_only"))


def prior(s):
    """Only completed, non-vetoed findings from this project may drive a decision."""
    skip = set(s["ref"].get("skip", []))
    return {f["id"]: f for row in s.get("studies", []) if s.get("film_after",-1)<row.get("turn", 0) <= s["turn"]
            for f in row.get("findings", []) if not skip.intersection(f["keys"])}


def _work(s, source, number):
    # The frame URL can name a CDN rather than the actual work page.
    for r in s.get("studies", []):
        if r.get("source") == source:
            for w in r.get("works", []):
                if number in w.get("numbers", []):
                    return w
    return {}


def candidates(s, findings):
    """Prefer a suitable full spot, then an observed passage. Never infer time from a still."""
    chosen = s.get("film_choice", {}).get("identity")
    films = [f for f in findings if len(f["times"]) >= 2 and f.get("use") != "仅视觉"
             and (not chosen or film_choice.identity_of(_work(s, f["source"], f["frames"][0])) == chosen)
             and (not shots(s) or f.get("fit") == "主体")
             and (not cast_focus(s) or len(f.get("performance_frames", [])) >= 2)]
    whole = [f for f in films if f.get("use") == "广告整体"]
    target = s["ref"].get("target_seconds")
    near = [f for f in whole if target and film_length.near(f.get("duration"),target)]
    return [f["id"] for f in (near or whole or films)]


def selectable(s, findings):
    """Length orders the shortlist. A better fully observed film can still win."""
    findings=list(findings)
    ids=candidates(s,findings)
    if shots(s):
        ids.extend(f["id"] for f in findings if f["id"] not in ids and f.get("use")=="广告整体"
                   and candidates(s,[f]))
    return ids


def declined(s):
    """Don't force another reading of the same unsuitable material."""
    last = next((r for r in reversed(s.get("studies", [])) if "findings" in r), None)
    return bool(last and not last["findings"] and not prior(s) and not any(
        e.get("visuals") and e["turn"] > last["turn"] for e in s.get("evidence", {}).values()))


def unused_samples(s):
    """Focus subsequent turns on cited frames. Keep stills and fresh rewatch receipts."""
    examined = set()
    keep = set()
    for f in prior(s).values():
        keep.update(f["keys"])
        if f["times"]:
            first = s["evidence"][f["source"]]["media"][f["frames"][0]-1]
            if (tvc(s) and f.get("use") == "广告整体" and f.get("duration")
                    and f["duration"] <= 20):
                # The director still needs the intervals between the cited moments.
                row = s["evidence"][f["source"]]
                keep.update(k for m,k in zip(row["media"],row["visuals"])
                            if m.get("group")==first.get("group") and k not in s["ref"].get("skip",[]))
            examined.add((f["source"], first.get("group")))
    if not examined:
        return set()
    discard = set()
    for source, row in s["evidence"].items():
        for img, key in zip(row.get("media", []), row.get("visuals", [])):
            if "time" in img and (source, img.get("group")) in examined:
                discard.add(key)
            else:
                keep.add(key)
    return discard - keep


def finding(s, number):
    row = prior(s).get(number) if type(number) is int else None
    if not row:
        raise ValueError("只能引用此前 study_reference 已返回且用户未否定的发现编号")
    return row


def _read(s, entry, index):
    fields = ("source", "observe", "effect", "without", "principle")
    board.require_text(entry, fields)
    fact = {k: entry[k].strip() for k in fields}
    row = s.get("evidence", {}).get(fact["source"], {})
    media, keys = row.get("media", []), row.get("visuals", [])
    nums = entry.get("frames")
    if (not isinstance(nums, list) or not nums or
            any(type(n) is not int or not 1 <= n <= min(len(media),len(keys)) for n in nums)
            or nums != sorted(set(nums)) or row["turn"] > s["turn"]):
        raise ValueError("使用此前实际回传的 E 编号和递增图号，单张照片只填一个图号")
    images = [media[n-1] for n in nums]
    selected = [keys[n-1] for n in nums]
    first = images[0]
    if any(im.get("level") == "播放器页面配图" or k in s["ref"].get("skip", [])
           or im.get("preview", k) != k for im,k in zip(images, selected)):
        raise ValueError("不能使用播放器封面、已被否定或无法核实的画面")
    times = [im["time"] for im in images if "time" in im]
    if len(nums) > 1 and (len(times) != len(nums) or first.get("group") is None or
                         any(im.get("group") != first["group"] for im in images)):
        raise ValueError("一条时序发现只能引用同一部影片。不同作品或静图请分开记录")
    if (any(type(t) not in (int,float) or not math.isfinite(t) or t < 0 for t in times)
            or times != sorted(set(times))):
        raise ValueError("请核对实际取得的时间码")
    for key in selected:
        vision.preview_bytes(key)
    if tvc(s):
        work = _work(s, fact["source"], nums[0])
        if s.get("declined_films") and film_choice.identity_of(work) in s["declined_films"]:
            raise ValueError("用户已要求换一组，请使用新片源")
        duration = film_length.measured(work)
        use = entry.get("use", "广告片段" if len(times) >= 2 else "仅视觉")
        if work.get("preview_only") or any(im.get("preview_only") for im in images):
            use="仅视觉"
            fact["limitation"]="粗看预览只能比较画面。要研究时序，用 rewatch_film 复看该组并引用新的实帧回执。"
        if use not in ("广告整体","广告片段","仅视觉") or (use != "仅视觉" and len(times) < 2):
            raise ValueError("照片和单帧只能作视觉依据。广告时序需要同一支片不同时刻的画面")
        # Close-viewing receipts have no overview flag. Check the actual returned
        # timestamps, not just the three moments the model chose to cite.
        if use == "广告整体" and (not duration or work.get("partial") or work.get("truncated")
                or (work.get("coverage") or film_study.coverage(duration, work.get("times",[]))).get("missing")
                or {min(2, int(t*3/duration)) for t in times} != {0,1,2}):
            use = "广告片段"
        fact.update(use=use, duration=duration)
        if shots(s):
            fit = entry.get("fit")
            people = entry.get("performance_frames")
            if fit not in ("主体","辅助") or not isinstance(people, list):
                raise ValueError("请判断主体或辅助用途，并列出人物表演的实际帧号，无则填 []")
            if (any(type(i) is not int or i not in nums for i in people)
                    or people != sorted(set(people)) or (people and len(times) < 2)):
                raise ValueError("人物依据须为同条发现中实际可见的递增视频图号，静态照片填 []")
            if use != "仅视觉":
                board.require_text(entry, ("camera", "edit"))
                fact.update(camera=entry["camera"].strip(), edit=entry["edit"].strip())
            if use == "仅视觉":
                fit = "辅助"
            elif cast_focus(s) and len(people) < 2:
                fit = "辅助"
                fact["limitation"] = "缺少人物与产品互动的连续画面，只作局部借鉴。"
            fact.update(fit=fit, performance_frames=people)
            # Old tool manifests lack methods. Do not invent proof from their prose.
            methods = entry.get("methods", [])
            if not isinstance(methods, list) or any(m not in METHODS for m in methods):
                raise ValueError("请按实际观察选择能借鉴的手法")
            fact["methods"] = [m for m in METHODS if m in methods and use != "仅视觉"
                               and (m != "整片节奏" or use == "广告整体")
                               and (m != "结尾" or (duration and times[-1] >= duration - min(2, duration*.2)))
                               and (m != "表演调度" or len(people) >= 2)]
    return dict(fact, id=index, frames=nums, keys=selected, times=times,
                work=first.get("work") or first.get("caption") or first.get("level","参考图"))


def study(s, args):
    entries = args.get("findings")
    rejected = args.get("rejected", "").strip()
    if not isinstance(entries, list) or not (entries or rejected):
        raise ValueError("只提交有具体依据的发现。如均不适用，请说明原因")
    start = 1 + sum(len(row.get("findings", [])) for row in s.get("studies", []))
    findings = [_read(s, e, n) for n, e in enumerate(entries, start)]
    if not rejected and not any(f["times"] for f in findings) and any(
            "time" in m for r in s.get("evidence", {}).values() for m in r.get("media", [])):
        raise ValueError("已有影片实帧。若只选静图，请在 rejected 写明影片为何不适合")
    if shots(s):
        all_found = [*prior(s).values(), *findings]
        ids = selectable(s, all_found)
        if s.get("film_choice", {}).get("identity") and not ids:
            if rejected:
                s["film_choice"]["mismatch"] = rejected
            raise ValueError("没有从用户选定的主参考中取得主体发现，请核对所选片的回执。局部不足请说明原因。")
        if s.get("film_choice", {}).get("identity"):
            s["film_choice"]["settled"] = True
        retry = not ids and can_retry(s)
        if ids:
            note = f"主体可参考发现 {ids}。其他发现可单独指导摄影或衔接。"
            if len(ids)>1:
                note+="同等适用优先近片长。按关键表演、空间与剪辑选择，在 choice 点明相对另一支的优势。"
            if missing_methods(all_found, "待比较"):
                note += "镜头衔接尚无依据。复看关键段，或在发展方案时补找能示范拟用拍法的短片。"
            if not any("整片节奏" in f.get("methods", []) for f in all_found):
                note += "未核实整片节奏，片段仅支持局部。"
        elif retry:
            note = "原片无法指导本片主体。有合适预览可先 rewatch_film 深看该组，否则用 find_references 换词补找一次。"
        else:
            note = "未找到能指导主体的广告。仅借有依据的局部，其余自行设计并交代局限。"
        return dict(findings=findings, rejected=rejected, film_candidates=ids, retry_fit=retry, next=note)
    if tvc(s) and findings:
        ids = candidates(s, [*prior(s).values(), *findings])
        if not ids and not rejected and any("time" in m for r in s["evidence"].values() for m in r.get("media",[])):
            raise ValueError("请说明现有视频为何不适合作为广告主参考，再决定是否换片")
        return dict(findings=findings, rejected=rejected, film_candidates=ids,
                    next=(f"从广告发现 {ids} 选择主发现。说明对主体镜头关系和节奏的影响，照片可辅助制作。"
                          if ids else "没有可采用的广告时序。可补找适用的 TVC，或仅借视觉，自行安排节奏并说明局限。"))
    return dict(findings=findings, rejected=rejected,
                next="按发现编号选择手法，再用 develop_reference 提出独立拍法。" if findings else
                     "没有采用这些参考。请换来源，或说明缺口，勿拿已舍弃的素材制作。")


def transfer(s, args):
    """Reuse the observation verbatim. No second opportunity to retrofit it."""
    if retry_fit(s) or reread(s):
        raise ValueError("先补找或研究新取得的主体参考，再决定拍法")
    f = finding(s, args.get("finding"))
    board.require_text(args, ["choice"])
    if tvc(s):
        ids = selectable(s, prior(s).values())
        if (ids or s.get("film_choice", {}).get("identity")) and f["id"] not in ids:
            raise ValueError(f"已有适用的广告时序，请从发现 {ids} 选择主参考，照片可留作制作参考")
    mid = len(f["frames"]) // 2
    return dict(args, source=f["source"], number=f["frames"][mid],
                observation=f["observe"], principle=f["principle"])


def beat_schema(shot_design=False):
    spec = dict(type="array", minItems=1,
        description="仅编排本片。各段从上段结束处开始，最后一段止于本片时长。可跨段复用发现。",
        items=board.obj(dict(
            finding=board.field("起作用的发现编号。自主设计填 0。主发现至少落到一个段落","integer"),
            adapt=board.field("实际画面、动作或景别怎样组织观众注意力，换了什么做法"),
            until_s=board.field("本片该段结束的累计秒数","number"))))
    if shot_design:
        item = spec["items"]
        item["properties"].update(
            finding=board.field("实际启发本段的发现编号。自主设计填 0，辅助发现不必强用","integer"),
            adapt=board.field("起幅到落幅。主体在哪里、做什么、光线和空间如何让观众看明白？静帧写实际构图"),
            product_visible=board.field("本段能看见主推实物吗？局部、穿戴也算。","boolean"),
            asset_cards=dict(type="array",items={"type":"integer"},
                description="本段需要保持的产品、场景、造型或人物对应的制作卡号（cards 从 1 起）。同一场景跨段沿用。只借原理的卡不填，无适用图填 []。"),
            camera=board.field("景别、机位、固定或如何运动及理由。合成和静帧写画面怎样组织"),
            camera_from=board.field("摄影依据的发现编号，须支持摄影。自行决定填 0。","integer"),
            join=dict(type="string", enum=["镜内连续","切镜衔接","结尾"],
                      description="本段到下一段的连接。连续镜头可跨多段，最后一段填结尾。"),
            edit_from=board.field("该连接或结尾的发现编号，须有对应手法。自主设计填 0。","integer"),
            edit=board.field("与前后镜是接着拍、切镜还是转场，依据哪个动作、声音或信息分配这段时间？"),
            transfer=board.field("原作的具体安排使这一段发生了什么改变，哪里另做选择？自主设计写原因"))
        item["required"] = list(item["properties"])
    return spec


def map_beats(s, b, beats):
    main = b["development"]["finding"]
    mapped, keys, lines = [], [], []
    begin = 0
    for i, beat in enumerate(beats, 1):
        board.require_text(beat, ["adapt"])
        end, number = beat.get("until_s"), beat.get("finding")
        if type(end) not in (int,float) or not math.isfinite(end) or end <= begin:
            raise ValueError("本片各段的结束时间须逐段递增")
        label, effect = "自主设计", ""
        if type(number) is not int or number != 0:
            f = finding(s, number)
            keys.extend(f["keys"])
            effect = f["effect"]
            label = f"发现 {number} · " + f["source"] + " 图 " + "、".join(map(str,f["frames"]))
            if f["times"]:
                label += " · 约 " + "、".join(f"{t:g}" for t in f["times"]) + " 秒"
        row = dict(start_s=begin, until_s=end, finding=number, adapt=beat["adapt"], effect=effect)
        if "product_visible" in beat:
            if type(beat["product_visible"]) is not bool:
                raise ValueError("请明确本段是否可见商品")
            row["product_visible"]=beat["product_visible"]
        mapped.append(row)
        lines.append(f"第{i}段 {begin:g}–{end:g} 秒 · {label}\n{beat['adapt']}")
        if shots(s):
            for key, title in (("camera","摄影"), ("edit","剪辑"), ("transfer","取舍")):
                if not isinstance(beat.get(key), str) or not beat[key].strip():
                    raise ValueError(f"请在第 {i} 段完成{title}设计（{key}）")
                row[key] = beat[key].strip()
                lines[-1] += f"\n{title} · {row[key]}"
            if "join" in beat:
                join = beat["join"]
                if join not in ("镜内连续","切镜衔接","结尾") or (join=="结尾") != (i==len(beats)):
                    raise ValueError("仅最后一段的连接填结尾，其他段标明到下一段是镜内连续或切镜衔接")
                row["join"] = join
                for field, method in (("camera_from","摄影"), ("edit_from",join)):
                    ref = beat.get(field, 0)
                    if type(ref) is not int or ref != 0:
                        src = finding(s, ref)
                        if method in src.get("methods", []):
                            keys.extend(src["keys"])
                        else:
                            row.setdefault("unsupported", []).append(method)
                            ref = 0
                    row[field] = ref
        begin = end
    if shots(s) and (target := s["ref"].get("target_seconds")) and abs(begin-target) > .05:
        raise ValueError(f"分镜结束于 {begin:g} 秒，请按用户要求的 {target:g} 秒安排")
    if not mapped:
        raise ValueError("请安排本片分镜")
    auxiliary = shots(s) and not candidates(s, [finding(s,main)])
    def uses_main(x):
        return main in (x["finding"], x.get("camera_from"), x.get("edit_from"))
    if not auxiliary and not any(map(uses_main, mapped)):
        raise ValueError(f"说明主发现 {main} 实际影响本片哪一段。若不适用请重新选用手法")
    if tvc(s):
        f = finding(s,main)
        if auxiliary:
            lines.insert(0, "没有匹配主体的广告。以下仅作局部借鉴，主体调度与节奏自主设计。")
        elif f.get("use") == "仅视觉":
            lines.insert(0, "没有选用合适的广告主参考。仅借视觉，镜头节奏自主设计。")
        else:
            if len(mapped)>1 and not any(map(uses_main, mapped[:-1])):
                raise ValueError("广告主参考只关联到最后一段。请说明它对主体镜头的实际影响，或换用更贴切的参考")
            lines.insert(0, f"主参考 · {f['work']} · {f['use']}\n{f['principle']}")
    b.update(film_keys=list(dict.fromkeys(keys)), film_beats=mapped,
             timing=b["timing"]+"\n\n"+"\n\n".join(lines))
