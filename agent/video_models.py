"""Common TVC inputs mapped to 88API's per-family contracts."""
from dataclasses import dataclass
import hashlib

from project import src, PICTURES, VIDEO, Image
from video88 import INLINE

BASE_RATIOS = ("16:9","9:16")
SQUARE = BASE_RATIOS + ("1:1",)
WIDE = SQUARE + ("21:9",)
RATIOS = WIDE + ("4:3","3:4")


@dataclass(frozen=True)
class Model:
    low: int
    high: int
    resolutions: str
    images: int
    endpoints: int = 2
    ratios: tuple = RATIOS
    videos: int = 0


MODELS = {
    "doubao-seedance-2.0-mini":Model(4,15,"480p 720p",9,videos=3),
    "doubao-seedance-2.0-fast":Model(4,15,"480p 720p",9,videos=3),
    "doubao-seedance-2.0":Model(4,15,"480p 720p 1080p 4k",9,videos=3),
    "doubao-seedance-2.5":Model(4,30,"480p 720p 1080p 4k",30,videos=10),
    "doubao-seedance-2.5-flash":Model(4,30,"480p 720p",10,videos=5),
    "doubao-seedance-2.6":Model(4,30,"720p 1080p 4k",30,videos=10),
    "doubao-seedance-2.6-flash":Model(4,30,"720p 1080p",10,videos=5),
    "gemini-omni-flash-1.1":Model(3,10,"720p 1080p 4k",5,0,BASE_RATIOS,2),
    "gemini-omni-flash-1.2":Model(3,15,"720p 1080p 4k",10,2,BASE_RATIOS,3),
    "kling-3.0":Model(3,15,"720p 1080p",0,2,SQUARE),
    "kling-3.0-omni":Model(3,15,"1080p",2,2,SQUARE),
    "kling-4.0":Model(3,30,"720p 1080p",10,2,WIDE,5),
    "kling-4.0-flash":Model(3,20,"720p",10,1,WIDE,5),
    "kling-4.5":Model(3,45,"480p 1080p",0),
    "grok-imagine-video":Model(1,15,"480p 720p",14,1,SQUARE+("4:3","3:4","3:2","2:3")),
    "grok-imagine-video-1.5":Model(1,15,"480p 720p 1080p",14,2,SQUARE+("4:3","3:4","3:2","2:3")),
    "magi-2":Model(4,30,"1080p",10,0,videos=5),
    "minimax-h3":Model(4,15,"768p 1080p 2k",9),
    "minimax-h3-evo":Model(3,30,"480p 768p 1080p 2k",9,2,BASE_RATIOS),
    **{name:Model(2,30,"480p 720p 1080p",10,videos=5) for name in ["wan3.0-video","wan3.0-video-prime"]},
    **{name:Model(2,45,"480p 720p 1080p",50,videos=10) for name in ["happywan","happywan-prime"]},
}


def guide(names):
    return "\n".join(f"{key} {m.low}–{m.high}s {m.resolutions} 端点{m.endpoints} 参考图{m.images} 参考视频{m.videos}"
                     for key,m in MODELS.items() if key in names)


def check(a, names):
    name = a["model"]
    if name not in MODELS or name not in names:
        raise ValueError("请选本项目实际可用的视频模型")
    m = MODELS[name]
    if a.get("generate_audio") is not None and (
            type(a["generate_audio"]) is not bool or not name.startswith("doubao-")):
        raise ValueError("该模型的声音由平台控制")
    seconds, res, ratio = a["seconds"], a["resolution"], a["ratio"]
    if type(seconds) is not int or not m.low<=seconds<=m.high or res not in m.resolutions.split() or ratio not in m.ratios:
        raise ValueError(f"{name} 支持 {m.low}–{m.high} 整秒，{m.resolutions}，{' '.join(m.ratios)}")
    files,videos = a["images"],a["videos"]
    if not isinstance(files,list) or not isinstance(videos,list) or len(videos)>m.videos:
        raise ValueError(f"请检查素材列表。这个模型支持参考视频 {m.videos} 段")
    mode=a["mode"]
    if mode in ("first","pair"):
        n=1 if mode=="first" else 2
        if m.endpoints<n or len(files)!=n or videos:
            raise ValueError(f"当前模型允许端点图 {m.endpoints} 张，首帧传一张，首尾帧两张。不混用参考视频")
    elif mode=="reference":
        if not (files or videos) or len(files)>m.images:
            raise ValueError(f"缺少参考或超出上限，参考图最多 {m.images} 张")
    elif mode!="text" or files or videos:
        raise ValueError("text 只接受文字。有素材请改为 first、pair 或 reference")
    if name=="grok-imagine-video" and mode=="reference" and seconds>10:
        raise ValueError("Grok 参考图模式最多 10 秒")
    if name=="grok-imagine-video-1.5" and mode in ("reference","pair") and res=="1080p":
        raise ValueError("Grok 1.5 参考图或尾帧模式最高 720p")
    if name=="minimax-h3" and res!="768p" and (mode in ("first","pair") or len(files)>6 or ratio not in BASE_RATIOS):
        raise ValueError("MiniMax H3 高分辨率仅支持横竖屏、文生或最多 6 张参考图")
    if name.startswith("kling-3") and len(a["prompt"])>2500:
        raise ValueError("请将可灵 3 的提示词精简到 2500 字以内")
    if not a["prompt"].strip() or not a["reason"].strip():
        raise ValueError("请写视频用途和实际生成提示")


def input_file(root, file, image):
    p=src(root,file,PICTURES if image else VIDEO)
    if not 0<p.stat().st_size<=(20 if image else 50)*1024**2:
        raise ValueError("视频输入图片限 20 MB，视频限 50 MB")
    if image:
        with Image.open(p,formats=["JPEG","PNG","WEBP"]) as im:
            mime=Image.MIME[im.format]
            im.verify()
    else:
        mime={".webm":"video/webm",".mov":"video/quicktime"}.get(p.suffix.lower(),"video/mp4")
    return dict(file=file,mime=mime,digest=hashlib.sha256(p.read_bytes()).hexdigest())


def plan(root, a, names):
    check(a,names)
    items=[input_file(root,file,True) for file in a["images"]]
    items.extend(input_file(root,file,False) for file in a["videos"])
    return dict(**{k:a[k] for k in ("prompt","reason","mode","seconds","model","resolution","ratio")},
                inputs=items,upload=bool(a["videos"] or (items and a["model"] not in INLINE)),
                generate_audio=a.get("generate_audio",True) if a["model"].startswith("doubao-") else None)


def payload(plan,urls):
    """Reference pictures and video endpoints deliberately use different fields."""
    body={k:plan[k] for k in ("model","prompt","resolution","ratio")}
    body["duration"]=plan["seconds"]
    name,mode=plan["model"],plan["mode"]
    videos=[u for u,i in zip(urls,plan["inputs"]) if i["mime"].startswith("video/")]
    images=urls[:len(urls)-len(videos)]
    if plan.get("generate_audio") is not None:
        body["generate_audio"]=plan["generate_audio"]
    if mode=="text":
        return body
    if name.startswith(("wan3.","happywan")):
        types=(["reference_image"]*len(images)+["reference_video"]*len(videos)
               if mode=="reference" else ["first_frame","last_frame"])
        body["media"]=[dict(type=t,url=url) for t,url in zip(types,urls)]
    elif mode in ("first","pair"):
        body["metadata"]=dict(zip(("firstFrame","lastFrame"),images))
    else:
        if images:
            if name.startswith(("minimax-","grok-")):
                body["metadata"]={"referenceImages":images}
            else:
                body["images"]=images
        if videos:
            if name.startswith("kling-"):
                body.setdefault("metadata",{})["referenceVideos"]=videos
            else:
                body["videos"]=videos
        if name.startswith("gemini-"):
            body["task"]="reference_to_video"
    return body
