"""88API video transport. Receipts contain no credentials, upload tokens or playback URLs."""
import asyncio
import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import aiohttp
import httpx
import imageio_ffmpeg

from api import log, read, write
from project import dest, folder, src, PICTURES, VIDEO
from react_agent import reading, vision

BASE = "https://api.88api.net/v1"
MAX_MOVIE = 256 * 1024 * 1024
INLINE = {"doubao-seedance-2.0-mini", "doubao-seedance-2.0-fast"}
TASK = re.compile(r"[A-Za-z0-9_-]{1,180}")


def token():
    return os.getenv("TVC_88_VIDEO_KEY", "").strip()


def client():
    return httpx.AsyncClient(proxy=urllib.request.getproxies().get("https"), trust_env=False,
                             timeout=httpx.Timeout(90, connect=12), follow_redirects=False)


def headers():
    key = token()
    if not key:
        raise ValueError("请在根目录 .env 中填写 TVC_88_VIDEO_KEY 并重启后端")
    return {"Authorization": "Bearer " + key}


async def models():
    async with client() as c:
        r = await c.get(BASE+"/models", headers=headers(), timeout=12)
        r.raise_for_status()
        return [x["id"] for x in r.json()["data"]]


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def media_host(url):
    return reading.eligible(url) and urlsplit(url).hostname in {"assets.88api.net","assets.88api.ai"}


async def material(c, root, item, inline):
    raw = src(root, item["file"], PICTURES | VIDEO).read_bytes()
    digest = hashlib.sha256(raw)
    if digest.hexdigest() != item["digest"]:
        raise ValueError("素材已变化，原授权失效，请重新核对")
    mime = item["mime"]
    if inline and mime.startswith("image/"):
        return "data:"+mime+";base64,"+base64.b64encode(raw).decode()
    r = await c.post(BASE+"/media/uploads", headers=headers(), json={
        "size":len(raw),"mime_type":mime,
        "sha256":base64.urlsafe_b64encode(digest.digest()).decode().rstrip("=")})
    r.raise_for_status()
    up = r.json()
    if not media_host(up["url"]) or not media_host(up["upload_url"]) or up.get("method","PUT")!="PUT":
        raise ValueError("不识别的素材上传地址")
    grant = httpx.Headers(up["headers"])
    # Never forward API credentials to a storage endpoint.
    uploaded = await c.put(up["upload_url"], content=raw, headers={
        "Content-Type":mime, "X-Media-Upload-Token":grant["X-Media-Upload-Token"]})
    uploaded.raise_for_status()
    return up["url"]


async def download(url, target):
    # Result links are usually temporary vendor CDN URLs, not API endpoints.
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(resolver=reading.PublicResolver(),family=2),
        timeout=aiohttp.ClientTimeout(total=150,connect=15), trust_env=False,
        cookie_jar=aiohttp.DummyCookieJar()) as c:
        for _ in range(5):
            if not reading.eligible(url):
                raise ValueError("视频下载地址无效")
            async with c.get(url,allow_redirects=False) as r:
                if r.status in (301,302,303,307,308) and r.headers.get("Location"):
                    url=urljoin(url,r.headers["Location"])
                    continue
                if r.status!=200 or (r.content_length or 0)>MAX_MOVIE:
                    raise ValueError("视频下载失败或文件过大")
                with target.open("xb") as out:
                    async for block in r.content.iter_chunked(262144):
                        if out.tell()+len(block)>MAX_MOVIE:
                            raise ValueError("视频过大")
                        out.write(block)
                with target.open("rb") as f:
                    if b"ftyp" not in f.read(64):
                        raise ValueError("未收到有效 MP4")
                return
    raise ValueError("视频下载重定向过多")


def review(path):
    """Read actual metadata and uniformly spaced samples, separate from the prompt."""
    with tempfile.TemporaryDirectory() as work:
        cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-hide_banner","-nostats",
             "-protocol_whitelist","file","-format_whitelist","mov,matroska,webm","-threads","2","-i",str(path)]
        def run(args):
            proc=subprocess.run(cmd+args,stdin=subprocess.DEVNULL,capture_output=True,
                timeout=55,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if proc.returncode:
                raise ValueError("无法解码视频")
            return proc.stderr.decode("utf8","replace")
        info=run(["-map","0:v:0","-frames:v","1","-f","null","-"])
        duration=re.search(r"Duration: (\d+):(\d+):([\d.]+)",info)
        size=re.search(r"Video: [^\n]*?\b(\d{2,5})x(\d{2,5})\b",info)
        if not duration or not size:
            raise ValueError("未读到视频时长或画幅")
        seconds=round(sum(float(x)*y for x,y in zip(duration.groups(),(3600,60,1))),3)
        if not 0<seconds<=65 or int(size[1])*int(size[2])>36000000:
            raise ValueError("视频规格异常")
        count=min(60,max(4,round(seconds*2) if seconds<8 else int(seconds+.95)))
        run(["-an","-vf",f"fps={count}/{seconds:g},scale=640:640:force_original_aspect_ratio=decrease",
             "-frames:v",str(count),"-q:v","3",str(Path(work)/"frame-%02d.jpg")])
        pics=[[f"视频抽样 · 约 {(i+.5)*seconds/count:.2f} 秒",vision.cache_preview(x.read_bytes())]
              for i,x in enumerate(sorted(Path(work).glob("frame-*.jpg")))]
        if len(pics)<2:
            raise ValueError("视频可读样本不足")
        return dict(seconds=seconds,size=list(map(int,size.groups())),audio="Audio:" in info,
                    samples=len(pics),different_samples=len({x[1] for x in pics})),pics


def receipt(root, slot):
    if not re.fullmatch(r"v\d{2,4}-\d{2,4}",slot):
        raise ValueError("无效视频记录")
    return root/(slot+".json")


def public_error(value):
    """Short error fields only. Keep signed URLs, input data and secrets off the timeline."""
    if isinstance(value,dict):
        value=value.get("code") or value.get("message")
    if not isinstance(value,str) or re.search(r"(?i)https?:|token|bearer|sk-|base64|data:|[A-Za-z0-9+/]{36}",value):
        return "平台未返回可公开的原因"
    return value[:160]


async def generate(root,slot,plan=None,*,timeout=2100):
    """A missing plan is always read-only recovery. Never repeat a POST on ambiguity."""
    from video_models import payload
    path=receipt(root,slot)
    try:
        info=read(path) if path.exists() else {}
    except (ValueError,OSError):
        return {"error":"视频提交记录无法读取，请核对平台记录，不会自动提交。","receipt":slot,"unknown":True},[]
    if plan is not None and info and info.get("hash")!=fingerprint(plan):
        return {"error":"视频请求已变化，停止提交，请核对原记录。"},[]
    if not info and plan is None:
        return {"error":"没有找到已提交的视频任务，不会新建。"},[]
    if info.get("status")=="failed":
        return {"error":info["error"],"receipt":slot},[]
    if info and not info.get("task"):
        return {"error":"上次提交状态未知，请核对 88API 记录，不自动重发。","receipt":slot},[]
    try:
        async with client() as c:
            if not info:
                dest(root,slot+".mp4",VIDEO)
                sends=[await material(c,root,x,plan["model"] in INLINE) for x in plan["inputs"]]
                body=payload(plan,sends)
                auth=headers()
                signal=os.getenv("TVC_INTERRUPT")
                if signal and Path(signal).exists():
                    raise asyncio.CancelledError
                info=dict(hash=fingerprint(plan),started=time.time(),model=plan["model"],
                          seconds=plan["seconds"],status="submitting")
                with path.open("x",encoding="utf8") as f:
                    json.dump(info,f)
                r=await c.post(BASE+"/videos",headers=auth,json=body)
                if r.status_code in (400,401,402,403,404,413,422,429):
                    reason=public_error(r.json().get("error")) if r.headers.get("content-type","").startswith("application/json") else ""
                    info.update(status="failed",finished=time.time(),error=f"88API 拒绝视频请求（{r.status_code}）{reason}")
                    write(path,info)
                    return {"error":info["error"],"receipt":slot},[]
                r.raise_for_status()
                data=r.json()
                task=data.get("id","")
                if not TASK.fullmatch(task):
                    raise ValueError("没有收到任务编号")
                info.update(task=task,status="queued")
                write(path,info)
                log("视频进度",slot,plan["model"],"平台已接收，正在排队")
                if data.get("status") not in ("completed","failed"):
                    await asyncio.sleep(5)
            else:
                data={}
            if not TASK.fullmatch(info["task"]):
                raise ValueError("无效任务编号")
            deadline=time.monotonic()+timeout
            while not info.get("file"):
                if data.get("status") not in ("completed","failed"):
                    if time.monotonic()>=deadline:
                        raise TimeoutError
                    try:
                        r=await c.get(BASE+"/videos/"+info["task"],headers=headers(),timeout=25)
                        r.raise_for_status()
                        data=r.json()
                    except (httpx.TransportError,httpx.HTTPStatusError):
                        if time.monotonic()+12>=deadline:
                            raise
                        await asyncio.sleep(12)
                        continue
                if data.get("id",info["task"])!=info["task"]:
                    raise ValueError("返回任务与请求不符")
                status=data.get("status")
                if status in ("failed","cancelled","canceled"):
                    info.update(status="failed",finished=time.time(),error="生成失败 · "+public_error(data.get("error")))
                    write(path,info)
                    return {"error":info["error"],"receipt":slot},[]
                if status=="completed":
                    url=data.get("url") or data.get("video_url") or data.get("result_url")
                    target=folder(root,"output")/(slot+".mp4")
                    info.update(status="downloading")
                    write(path,info)
                    log("视频进度",slot,"正在保存和检查视频")
                    if not target.exists():
                        with tempfile.TemporaryDirectory(dir=root) as scratch:
                            temp=Path(scratch)/"clip.mp4"
                            await download(url,temp)
                            temp.rename(target)
                    info.update(file="output/"+target.name)
                    break
                percent=data.get("progress")
                info.update(status="queued" if status=="queued" else "in_progress",
                    progress=percent if type(percent) in (int,float) and 0<=percent<=100 else None)
                write(path,info)
                log("视频进度",slot,"排队中" if status=="queued" else "生成中",
                    "" if not info["progress"] else f"{info['progress']}%")
                await asyncio.sleep(12)
        details,frames=await asyncio.to_thread(review,src(root,info["file"],VIDEO))
        info.update(status="completed",finished=time.time(),verified=details)
        write(path,info)
        return dict(file=info["file"],receipt=slot,model=info["model"],**details,
                    note="以下为成片实帧。核对动作、产品和转场，必要时用 video_view 密看。音轨存在不代表已听审。"),frames
    except (httpx.HTTPError,aiohttp.ClientError,OSError,ValueError,TypeError,KeyError,
            AttributeError,subprocess.SubprocessError) as exc:
        log("视频进度",slot,"等待核对",type(exc).__name__)
        if info.get("task"):
            return dict(error="已取得视频任务编号，仅可继续查询原任务，切勿重复付费。",resume=True,receipt=slot),[]
        if path.exists():
            return dict(error="视频提交结果未知。请核对 88API 记录，禁止自动重发。",receipt=slot,unknown=True),[]
        return dict(error="未提交视频。请检查素材上传、格式或本机视频凭据。",not_sent=True),[]
