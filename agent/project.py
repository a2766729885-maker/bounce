"""Shared project boundary. Tools see only explicitly imported assets and work products."""

import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from PIL import Image, ImageOps

PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO = {".mp4", ".mov", ".webm", ".m4v"}
# Local timeline input only. Do not include these in visual search or generation.
AUDIO = {".wav", ".mp3", ".m4a"}
TEXT = {".md", ".txt", ".json", ".csv", ".srt"}
DOCS = TEXT | {".pdf", ".pptx", ".docx"}
Image.MAX_IMAGE_PIXELS = 36_000_000


def check_name(name):
    if (
        not re.fullmatch(r"[\w ()（）一-鿿.-]{1,116}", name)
        or name.startswith(".")
        or name.strip(" .") != name
        or os.path.isreserved(name)
    ):
        raise ValueError("请使用普通文件名，不含路径或特殊字符")
    return name


def folder(root, name):
    path = root / name
    if (
        path.is_symlink()
        or path.is_junction()
        or path.resolve().parent != root.resolve()
    ):
        raise ValueError("目录不在项目内")
    path.mkdir(exist_ok=True)
    return path


def src(root, name, types=PICTURES):
    if re.fullmatch(r"image-\d{2,}\.png", name):
        p = root / name
    else:
        parent, _, base = name.partition("/")
        if parent not in ("assets", "output"):
            raise ValueError("仅支持 assets/、output/ 或本项目的 image-0N.png")
        p = folder(root, parent) / check_name(base)
    if (
        p.suffix.lower() not in types
        or p.is_symlink()
        or not p.is_file()
        or p.resolve().parent != p.parent.resolve()
        or p.stat().st_nlink > 1
    ):
        raise ValueError("未找到可读取的项目文件或不支持该类型")
    return p


def dest(root, name, types):
    name = check_name(name.removeprefix("output/"))
    p = folder(root, "output") / name
    if p.suffix.lower() not in types:
        raise ValueError("不支持此输出类型")
    if p.exists() or p.is_symlink():
        raise ValueError("保留已有文件，请使用另一文件名")
    return p


def add_asset(root, path):
    p = Path(path)
    name = check_name(p.name)
    if (
        p.suffix.lower() not in PICTURES | VIDEO | DOCS | AUDIO
        or p.is_symlink()
        or not p.is_file()
    ):
        raise ValueError("素材格式不支持")
    if p.stat().st_size > (512 if p.suffix.lower() in VIDEO else 32) * 1024**2:
        raise ValueError("素材过大")
    target = folder(root, "assets") / name
    with p.open("rb") as source, target.open("xb") as copy:
        shutil.copyfileobj(source, copy)
    return "assets/" + name


def picture(path):
    with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as im:
        if im.width * im.height > Image.MAX_IMAGE_PIXELS:
            raise ValueError("图片超过3600万像素")
        return ImageOps.exif_transpose(im).convert("RGBA")


def preview(path):
    from io import BytesIO

    im = picture(path)
    im.thumbnail((1600, 1600))
    buf = BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
