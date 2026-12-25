"""Tools available to the ReAct graph."""
import re

from react_agent.research import search_images, search_web
from react_agent.skills import load_skill


def inspect_brief(brief: str) -> dict[str, str]:
    """检查中文广告需求里的时长、画幅和受众线索。只识别显式信息。"""
    patterns = {
        "时长": r"\d+(?:\.\d+)?\s*(?:秒|[sS](?![A-Za-z])|分钟)",
        "画幅": r"(?:9[:：]16|16[:：]9|1[:：]1|4[:：]5|竖[版屏]|横[版屏]|方形)",
        "受众": r"(?:受众|面向|针对|聚焦|目标人群)[是为：:\s]*([^，。\n！？,;；]{1,32})",
    }
    result = {}
    for key, pattern in patterns.items():
        matches = list(re.finditer(pattern, brief))
        result[key] = matches[-1][1 if key == "受众" else 0].strip() if matches else "未识别"
    if result["受众"] == "未识别":
        words = re.findall(r"年轻人|大学生|上班族|新手父母|跑者|独居青年|户外爱好者", brief)
        if words:
            result["受众"] = words[-1]
    return result


TOOLS = [inspect_brief, search_web, search_images, load_skill]
