"""Plain tools. No planning, review or automatic promotion of one shot to another."""

import json
from project import preview, src

from react_agent import official, skills, tools
import fieldwork
import decisions
import board
import works

from api import pixel, request

SIZES = {
    "1:1": "1024x1024",
    "9:16": "720x1280",
    "16:9": "1280x720",
    "3:4": "864x1152",
    "4:3": "1152x864",
    "2:3": "1024x1536",
    "3:2": "1536x1024",
}


def fn(name, description, /, **props):
    return dict(
        type="function",
        name=name,
        description=description,
        strict=True,
        parameters=dict(
            type="object",
            properties={
                k: dict(type="string", description=v) for k, v in props.items()
            },
            required=list(props),
            additionalProperties=False,
        ),
    )


def skill_tool():
    entries = skills.catalog()
    chapters = list(entries.get("tvc-direction",{}).get("sections",{}))
    schema = fn("load_skill", "单独补读当前缺少的方法，正文随下一轮请求生效。不能与搜索、生成等操作同批调用。",
                name="技能名", chapter="仅 tvc-direction 可选单章，其他技能或全篇填空字符串")
    fields = schema["parameters"]["properties"]
    fields["name"]["enum"] = list(entries)
    fields["chapter"]["enum"] = ["", *chapters]
    return schema


TOOLS = [
    decisions.DEFINITION,
    *board.TOOLS,
    fn("inspect_brief", "检查简报中的显式规格。", brief="简报"),
    skill_tool(),
    fn(
        "search_web",
        "官方联网研究，可多次搜索与打开来源。返回带引用摘要、来源及动作记录。",
        query="简短公开关键词",
    ),
    fn(
        "read_page",
        "研究已检索的页面，返回有打开与引用依据的官方摘要或原始正文节选。",
        url="搜索结果原始 HTTPS 链接",
        purpose="本次想从这个作品、创作者访谈或技术文档了解什么？只写公开问题",
    ),
    fn(
        "find_in_page",
        "在已发现的公开页面定位段落。要原文请用数字偏移，包括 0。",
        url="原始网址",
        keyword="页内关键词或留空",
        offset="原文字符偏移，空字符串时优先官方页内查找",
    ),
    fn(
        "search_images",
        "官方图片检索，返回带来源候选图。比较构图、物体结构和动作，排除无关配图，发布授权另核。",
        query="简短公开视觉关键词",
    ),
    fn(
        "search_videos",
        "查找广告原片、导演作品或幕后视频网页。只返回线索，使用 browse_page 看页面与可用视频入口，不能当作已看片。",
        query="公开片名、品牌、导演或影片内容",
    ),
    fn(
        "browse_page",
        "Playwright 只读查看已检索公开网页。返回页面截图、可用正文、视频入口和链接。禁用脚本，不代表看过视频。",
        url="已检索 HTTPS 链接",
        scroll="纵向像素位置，首页填 0",
    ),
    fn(
        "render_image",
        "生成或编辑一张图片并返回画面。可附本项目已有图片、用户参考图或合成图。",
        prompt="实际生图指令",
        ratio="可选 " + ", ".join(SIZES),
        reference=f"参考图相对路径，本项目最多{official.image_limit()}张，多个用竖线 | 分隔。无则填空字符串",
    ),
    fn("view_image", "查看已生成或导入的图片。", file="项目图片相对路径"),
]


async def tool(root, call, slot, urls, *, authored=False):
    name = call["name"]
    args = json.loads(call["arguments"])
    if name==works.FIND:
        return await works.find(root,**args)
    if name=="inspect_work":
        url=args["url"]
        if url not in urls or not fieldwork.clean_url(url):
            return {"error":"仅限已返回的公开作品链接"},[]
        groups=await works.inspect_source(dict(url=url,title=url[:120]))
        return works.assemble(groups,"研究指定作品")
    if name == "inspect_brief":
        return tools.inspect_brief(**args), []
    if name == "load_skill":
        return skills.load_skill(**args), []
    if name in ("search_web", "search_videos"):
        return await fieldwork.web(args["query"], video=name == "search_videos")
    if name in ("read_page", "find_in_page", "browse_page"):
        url = args["url"]
        if url not in urls or not fieldwork.clean_url(url):
            return {"error": "请从实际搜索结果中选择 HTTPS 页面"}, []
        if name == "browse_page":
            return await fieldwork.browse(url, args["scroll"])
        return await fieldwork.read(
            url, args.get("keyword", ""), args.get("offset", ""),purpose=args.get("purpose","")
        )
    if name == "search_images":
        return await fieldwork.images(args["query"])

    def valid(filename):
        try:
            return src(root, filename).is_file()
        except (ValueError, OSError):
            return False

    if name == "view_image":
        file = args["file"]
        if not valid(file):
            return {"error": "图片不存在"}, []
        from react_agent.vision import cache_preview

        return {"file": file}, [[file, cache_preview(preview(src(root, file)))]]
    if name != "render_image":
        return {"error": "未知工具"}, []
    if slot is None:
        return {"error": "本次已无生图额度"}, []
    if args["ratio"] not in SIZES:
        return {"error": "无效比例"}, []
    ref = args["reference"].strip()
    inp = args["prompt"]
    if ref:
        refs = [x.strip() for x in ref.split("|")]
        if len(refs) > official.image_limit():
            return {"error": f"本项目每次生图至多附 {official.image_limit()} 张参考图"}, []
        if not all(valid(x) for x in refs):
            return {"error": "请提供有效的项目图片路径"}, []
        content = [dict(type="input_text", text=inp)]
        for i, file in enumerate(refs, 1):
            content.extend(
                [
                    dict(type="input_text", text=f"参考图 {i}"),
                    pixel(preview(src(root, file))),
                ]
            )
        inp = [dict(role="user", content=content)]
    image_model = official.profile().image
    body = dict(
        tools=[
            dict(
                type="image_generation",
                model=image_model,
                quality="medium",
                size=SIZES[args["ratio"]],
                output_format="png",
            )
        ],
        max_tool_calls=1,
        tool_choice="required",
        parallel_tool_calls=False,
        instructions=("Generate exactly one still with the image tool. Pass the entire first user text "
                      "verbatim as the prompt in its original language. The numbered image labels only "
                      "identify attachments. Do not translate, summarize or add instructions."
                      if authored else
                      "Generate exactly one still using the image tool. Use the provided Chinese prompt verbatim without embellishment."),
        input=inp,
    )
    output = await request(root, f"image-{slot:02}", body,
                           image_settings=dict(model=image_model,ratio=args["ratio"],
                               size=body["tools"][0]["size"],quality=body["tools"][0]["quality"],
                               format=body["tools"][0]["output_format"],prompt=args["prompt"],
                               references=refs if ref else []))
    for entry in output:
        if "file" in entry:
            file = entry["file"]
            result=dict(file=file, reference=ref)
            if authored:
                revised=entry.get("revised_prompt")
                if not revised:
                    result["prompt_check"]="服务未返回改写文本，按实际成图核对。"
                elif args["prompt"].strip() not in revised:
                    result["prompt_check"]="返回的提示词与提交内容有差异。对照成图检查本镜关键要求，不因文本差异自动重试。"
                    result["revised_prompt"]=revised
            return result, [[file, file]]
    return {"error": "未返回图片"}, []
