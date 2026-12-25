"""Official OpenAI profile for the standalone prototype. Never load the web app's .env."""

import os
import re

import httpx

BASE = "https://api.openai.com/v1"
CHAT = "gpt-6.3-astra"
IMAGE = "gpt-image-2"
EFFORT = "high"


def activate(key):
    # These are process-local. Do not mutate the parent environment or shared configuration.
    os.environ.update(
        MODEL="openai/" + CHAT,
        OPENAI_BASE_URL=BASE,
        IMAGE_BASE_URL=BASE,
        IMAGE_MODEL=IMAGE,
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
    for name in ("OPENAI_API_KEY", "IMAGE_API_KEY"):
        if key:
            os.environ[name] = key
        else:
            os.environ.pop(name, None)


def configure():
    activate(os.getenv("OPENAI_OFFICIAL_API_KEY", "").strip())


def enabled():
    return (
        os.getenv("OPENAI_BASE_URL") == BASE
        and os.getenv("IMAGE_BASE_URL") == BASE
        and bool(os.getenv("OPENAI_API_KEY"))
        and os.getenv("IMAGE_API_KEY") == os.getenv("OPENAI_API_KEY")
    )


def check_key(key):
    """Only check model metadata. No user material, inference, or image submission."""
    if not re.fullmatch(r"sk-[!-~]{16,1000}", key):
        raise ValueError("请填写完整的 OpenAI API 密钥。")
    try:
        with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
            result = client.get(BASE + "/models", headers={"Authorization": "Bearer " + key})
            if result.status_code != 200:
                reason = {
                    401: "密钥无效或已撤销。",
                    403: "请检查项目权限及读取模型列表的权限。",
                    429: "请求受限，请检查额度与速率限制。",
                }.get(result.status_code, "请稍后重试。")
                raise ValueError(f"OpenAI 返回 HTTP {result.status_code}。" + reason)
            try:
                ids = {m["id"] for m in result.json()["data"]}
            except (KeyError, TypeError, ValueError):
                raise ValueError("未收到有效的官方模型列表。") from None
    except httpx.HTTPError:
        raise ValueError("连接 api.openai.com 失败。请检查网络后重试。") from None
    if CHAT not in ids:
        raise ValueError(f"该项目的模型列表中未找到 {CHAT}。请核对模型访问权限。")
    return IMAGE in ids
