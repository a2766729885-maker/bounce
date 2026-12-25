"""Render a bounded, declarative Three.js scene locally. No user scripts or file inputs."""

import asyncio
import base64
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from project import HERE, dest
import imageio_ffmpeg


def number(value, low, high, field):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{field} 须在 {low} 到 {high} 之间")
    return value


def color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("颜色请用 #RRGGBB")
    return value


def fields(item, allowed):
    if type(item) is not dict or item.keys() - allowed:
        raise ValueError("只接受以下场景参数 " + "、".join(sorted(allowed)))


def validate_track(item, animated, fixed, seconds):
    fields(item, animated | fixed | {"keys"})
    keys = item.get("keys", [])
    if not isinstance(keys, list) or len(keys) > 48:
        raise ValueError("keys 须为不超过 48 项的关键帧列表")
    previous = -1
    for i, key in enumerate([item, *keys]):
        if i:
            fields(key, animated | {"t"})
            t = number(key.get("t"), 0, seconds, "t")
            if t <= previous or not key.keys() & animated:
                raise ValueError("关键帧须按秒递增，每帧指定至少一个动画属性")
            previous = t
        for name in key.keys() & animated:
            value = key[name]
            if name in {"intensity", "fov"}:
                number(value, 0 if name == "intensity" else 10, 120, name)
            else:
                if not isinstance(value, list) or len(value) != 3:
                    raise ValueError(f"{name} 请用 [x,y,z]")
                low, high = {"scale": (0.001, 100), "rotation": (-7200, 7200)}.get(name, (-100, 100))
                for n in value:
                    number(n, low, high, name)


def validate(seconds, objects, camera, lights, background, width, height, fps):
    number(seconds, 0.1, 15, "seconds")
    for n in (width, height, fps):
        if type(n) is not int:
            raise ValueError("宽、高、帧率须为整数")
    number(fps, 1, 30, "fps")
    count = round(seconds * fps)
    if count < 2 or min(width, height) < 64 or max(width, height) > 1920 or width % 2 or height % 2:
        raise ValueError("至少两帧，宽高为 64 到 1920 间的偶数")
    if width * height * count > 200_000_000:
        raise ValueError("请缩短片段或降低分辨率，例如 960×540 25fps 15 秒以内")
    color(background)
    if not isinstance(objects, list) or not 1 <= len(objects) <= 32:
        raise ValueError("objects 须包含 1 到 32 个几何体")
    for obj in objects:
        validate_track(obj, {"position", "rotation", "scale"}, {"shape", "color", "metalness", "roughness"}, seconds)
        if obj.get("shape") not in ("sphere", "box", "torus", "cylinder", "cone", "plane"):
            raise ValueError("shape 支持 sphere、box、torus、cylinder、cone、plane")
        color(obj.get("color", "#ffffff"))
        for key in ("metalness", "roughness"):
            number(obj.get(key, 0), 0, 1, key)
    if camera is not None:
        validate_track(camera, {"position", "target", "fov"}, set(), seconds)
    if lights is not None:
        if not isinstance(lights, list) or not 1 <= len(lights) <= 6:
            raise ValueError("lights 须包含 1 到 6 盏灯")
        for lamp in lights:
            validate_track(lamp, {"position", "intensity"}, {"type", "color"}, seconds)
            if lamp.get("type", "directional") not in ("directional", "point"):
                raise ValueError("灯光类型支持 directional 或 point")
            color(lamp.get("color", "#ffffff"))
    return count


async def draw(directory, scene, count):
    from playwright.async_api import async_playwright

    env = {k: os.environ[k] for k in ("SystemRoot", "TEMP", "TMP", "USERPROFILE", "PATH", "LOCALAPPDATA") if k in os.environ}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="msedge", headless=True, chromium_sandbox=True, env=env, timeout=8000,
            args=["--disable-background-networking", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
        )
        try:
            page = await browser.new_page(offline=True, service_workers="block")
            await page.route("**/*", lambda route: route.abort())
            await page.add_script_tag(path=HERE / "vendor/three/three.min.js")
            revision = await page.evaluate((HERE / "three_scene.js").read_text("utf8"), scene)
            for i in range(count):
                t = i * scene["seconds"] / (count - 1)
                jpeg = await page.evaluate("t => window.renderFrame(t)", t)
                (directory / f"{i:04d}.jpg").write_bytes(base64.b64decode(jpeg, validate=True))
            return revision
        finally:
            await browser.close()


async def render(root, out, seconds, objects, camera=None, lights=None, background="#f5f5f5", width=960, height=540, fps=25):
    count = validate(seconds, objects, camera, lights, background, width, height, fps)
    target = dest(root, out, {".mp4"})
    scene = dict(seconds=seconds, width=width, height=height, objects=objects, camera=camera,
                 lights=lights, background=background)
    with TemporaryDirectory(dir=root) as tmp:
        directory = Path(tmp)
        try:
            revision = await asyncio.wait_for(draw(directory, scene, count), timeout=55)
        except TimeoutError as exc:
            raise ValueError("本地 3D 渲染超时，请降低分辨率或简化场景") from exc
        result = directory / "video.mp4"
        await asyncio.to_thread(
            subprocess.run,
            [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-framerate", str(fps),
             "-i", "%04d.jpg", "-an", "-c:v", "libx264", "-preset", "veryfast", "-threads", "4",
             "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "video.mp4"],
            cwd=tmp, check=True, timeout=12, capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        # Publish only the finished clip. Exclusive creation also handles concurrent jobs.
        with target.open("xb") as stream:
            stream.write(result.read_bytes())
    return {"file": target.relative_to(root).as_posix(), "frames": count, "renderer": f"Three.js r{revision}"}


def register_three(tool, root, inspect_video):
    @tool()
    async def render_three(out: str, seconds: float, objects: list[dict], camera: dict | None = None,
                           lights: list[dict] | None = None, background: str = "#f5f5f5",
                           width: int = 960, height: int = 540, fps: int = 25) -> dict:
        """用本地 Three.js 渲染几何动画，输出无声 MP4 供 edit_timeline 使用。适合抽象 3D 动效，不还原商品。objects 每项含 shape (sphere/box/torus/cylinder/cone/plane，基准尺寸 1)，可设 color (#RRGGBB)、metalness、roughness (0–1)、position、rotation (度)、scale，向量均为 [x,y,z]。camera 可设 position (默认 [0,0,5])、target (默认原点)、fov。lights 每项可设 type (point/directional)、color、position、intensity。几何体变换、相机、灯位及强度可加 keys，如 [{"t":1,"rotation":[0,180,0]}]，t 按秒递增。至少两帧，最长 15 秒，宽高为 64–1920 偶数，1–30fps，总像素不超过 2 亿。仅接受参数，不接收脚本、文件或网址。"""
        clip = await render(root, out, seconds, objects, camera, lights, background, width, height, fps)
        return {**clip, **inspect_video(clip["file"])}
