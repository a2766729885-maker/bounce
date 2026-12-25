"""Read trusted project skills only. No shell, arbitrary paths or file execution."""
import re
from functools import lru_cache
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2] / "skills"


@lru_cache(maxsize=1)
def catalog():
    skills = {}
    for f in sorted(ROOT.glob("*/SKILL.md")):
        try:
            if f.is_symlink() or f.parent.is_symlink() or f.resolve().parent.parent != ROOT.resolve():
                continue
            if f.stat().st_size > 48000:
                continue
            text = f.read_text(encoding="utf-8-sig")
            if not text.startswith("---\n"):
                continue
            header, body = text[4:].split("\n---\n", 1)
            metadata = yaml.safe_load(header)
            name = f.parent.name
            if not isinstance(metadata, dict) or metadata.get("name") != name:
                continue
            if not re.fullmatch("[a-z0-9][a-z0-9-]{0,62}", name):
                continue
            desc = metadata.get("description")
            if isinstance(desc, str) and desc.strip() and body.strip():
                # Director chapters use their own headings, with no second copy in code.
                parts = re.split(r"^## (.+)$", body, flags=re.M) if name == "tvc-direction" else []
                sections = {title.strip(): f"## {title.strip()}\n\n{text.strip()}"
                            for title, text in zip(parts[1::2], parts[2::2]) if text.strip()}
                skills[name] = dict(description=desc.strip()[:500], body=body.strip(), sections=sections)
        except (OSError, ValueError, yaml.YAMLError):
            continue
    return skills


def load_skill(name: str, chapter: str = "") -> dict:
    """Resolve a registered name and optional chapter. No path supplied by the caller."""
    skill = catalog().get(name) if isinstance(name, str) else None
    if not skill:
        return {"error": "无此项目技能", "available": list(catalog())}
    if not isinstance(chapter, str) or chapter and chapter not in skill["sections"]:
        return {"error": "此技能没有该章节，读取全篇请留空", "available": list(skill["sections"])}
    return dict(name=name, chapter=chapter,
                instructions=skill["sections"][chapter] if chapter else skill["body"])
