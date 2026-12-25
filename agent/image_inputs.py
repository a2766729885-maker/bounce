"""Resolve the inputs for one TVC still, independently of the finished shot."""
import re
from copy import deepcopy

import board
import video_inputs

FRAME = "镜头画面"
SET, TEXT_SET = board.PLATE_LAYERS


def contract(tool, book):
    """Give both new and resumed projects the actual segment/card choices this turn."""
    tool = deepcopy(tool)
    params = tool["parameters"]
    fields = params["properties"]
    if not {"product_visible","cards","beats","person_use"}.issubset(fields):
        return tool
    fields["layer"] = dict(type="string", enum=[FRAME, SET, TEXT_SET],
        description="首尾帧、试位和含商品的图选镜头画面。只画无人无商品的合成背景选场景底板，优先用本段场景卡。无合适图或明确不附图时选纯文字底板，reason 写明原因。")
    fields["product_visible"]["description"] = "本次图中能看到商品吗？分层做空背景填 false，成片分镜的商品要求仍保留。"
    fields["cards"]["description"] = "按附件顺序填卡号。按本段选择产品和场景。仅做底板时只选场景卡，纯文字底板的 cards 和 reference 均留空。"
    if book["cards"]:
        fields["cards"]["items"] = dict(type="integer",enum=list(range(1,len(book["cards"])+1)))
    rows = book["film_beats"]
    fields["beats"].update(minItems=1, items=dict(type="integer",enum=list(range(1,len(rows)+1))),
        description="填本图服务的分镜段号。底板也填目标段号，不另改分镜。"+guide(book))
    params["required"] = list(fields)
    return tool


def guide(book):
    pool = video_inputs.cards(book)
    roles = " ".join(f"{i}{c['role']}" for i,c in pool.items())
    mapping = " ".join(f"{i}→{row['asset_cards']}" for i,row in enumerate(book["film_beats"],1)
                       if "asset_cards" in row)
    return ("制作卡 "+roles+"。"+("段→卡 "+mapping if mapping else "")).strip()


def select(state, book, args, nums, refs):
    """Use only preselected card numbers, never text similarity or guessed beats."""
    rows = book["film_beats"]
    beats = args.get("beats")
    if not isinstance(beats,list) or not beats or any(type(i) is not int or not 1 <= i <= len(rows) for i in beats):
        raise ValueError(f"参考板已选。beats 填服务的段号 1–{len(rows)}，底板也要填。无人无产品的合成背景选 layer=场景底板，只选场景卡；不附图选纯文字底板。"+guide(book))
    if any(type(i) is not int or not 1 <= i <= len(book["cards"]) for i in nums):
        raise ValueError("cards 选择参考板上的有效卡号。"+guide(book))
    pool = video_inputs.cards(book)
    assigned = [rows[i-1].get("asset_cards",[]) for i in beats]
    def mapped(role):
        # For a shared frame only reuse the cards explicitly assigned across all its beats.
        return [n for n,c in pool.items() if c["role"] == role and all(n in a for a in assigned)]

    layer = args.get("layer",FRAME)
    reason = args["reason"]
    if ("layer" not in args and args.get("person_use") == "不出镜" and args.get("product_visible") is False
            and not nums and not refs and re.search(r"空景.{0,5}底板|置景底板|场景底板",reason)):
        # Older saved manifests had no layer field. Never infer it from a visibility flag alone.
        layer = SET
    if layer not in (FRAME,SET,TEXT_SET):
        raise ValueError("请选择镜头画面、场景底板或纯文字底板")
    brief = video_inputs.user_brief(state)
    excluded = video_inputs.excluded_roles(brief) | video_inputs.excluded_roles(reason)
    if re.search(r"不(?:发送|传|附|给生成器)[^。；，\n]{0,12}(?:公开|下载|外部|网络)[^。；，\n]{0,6}(?:图|照|附件)",brief+"\n"+reason):
        excluded.update(("场景","产品"))
    scenes = mapped("场景")
    if layer != FRAME:
        if (args.get("person_use") != "不出镜" or args.get("product_visible") is not False
                or any(pool.get(n,{}).get("role") != "场景" for n in nums)):
            raise ValueError("场景底板仅画空背景，person_use=不出镜、product_visible=false，cards 只选场景卡。有人或商品改用镜头画面。"+guide(book))
        if "场景" in excluded or (not scenes and not nums and not refs):
            layer = TEXT_SET
        if layer == TEXT_SET:
            if nums or refs:
                raise ValueError("纯文字底板不上传图片，cards 填 []，reference 留空。")
        elif not nums and not refs:
            if len(scenes)>1:
                raise ValueError(f"本段有多张场景卡 {scenes}，请在 cards 选择需要的场景卡。")
            nums.extend(scenes)
        args["layer"] = layer
        return

    needs_product = args.get("product_visible") or any(rows[i-1].get("product_visible") for i in beats)
    # A legacy pending image may already have been approved with only the auto-bound
    # product or person. Do not silently append a new scene on resuming that charge.
    add_scene = (not nums and not refs and len(scenes)==1 and "场景" not in excluded
                 and ("layer" in args or (not needs_product and args.get("person_use")!="对照外观")))
    if needs_product and not any(pool.get(n,{}).get("role") == "产品" for n in nums):
        if "产品" in excluded:
            raise ValueError("本镜需要还原商品，但要求不附产品图。请先确认可用素材。只画无人无商品背景可选场景底板。")
        products = mapped("产品")
        if not products and sum(c["role"]=="产品" for c in pool.values())>1:
            raise ValueError("请在 cards 选本镜的产品卡。若只画无人无商品的合成背景，保留 beats，选场景底板。"+guide(book))
        nums.extend(products)
    if add_scene and len(nums) + int(args.get("person_use")=="对照外观") < 4:
        nums.extend(scenes)
    if not nums and not refs and not needs_product and args.get("person_use") != "对照外观":
        raise ValueError("参考板已选。请填本镜 cards 或延续图。若只画无人无产品背景，保留 beats，选场景底板；不附图选纯文字底板。"+guide(book))
