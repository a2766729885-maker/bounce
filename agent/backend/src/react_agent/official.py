"""Official OpenAI profile for the standalone prototype. Never load the web app's .env."""

import os
import re
from contextvars import ContextVar
from dataclasses import asdict, dataclass

import httpx

BASE = "https://api.openai.com/v1"


@dataclass(frozen=True)
class ModelProfile:
    """Only non-secret Responses options are persisted alongside a project's tools."""

    model: str
    effort: str | None
    image: str
    search_model: str
    image_host_model: str
    background: bool
    image_limit: int

    def __post_init__(self):
        names = (self.model, self.search_model, self.image_host_model, self.image)
        for value in names + (() if self.effort is None else (self.effort,)):
            if (not isinstance(value, str) or value.startswith("sk-")
                    or not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,200}", value)):
                raise ValueError("请检查 V5.4W 模型名称和推理深度配置。")
        if not isinstance(self.background, bool):
            raise ValueError("请检查 V5.4W 后台运行配置。")
        if type(self.image_limit) is not int or not 1 <= self.image_limit <= 16:
            raise ValueError("TVC54W_IMAGE_LIMIT 请填写 1 至 16 的整数。")

    @classmethod
    def environment(cls):
        def setting(name, default):
            return os.getenv("TVC54W_" + name, "").strip() or default

        model = setting("CHAT_MODEL", "gpt-6.3-astra")
        effort = setting("REASONING_EFFORT", "high").lower()
        bg = setting("BACKGROUND", "1").lower()
        if bg not in {"0", "1", "false", "true", "on", "off"}:
            raise ValueError("TVC54W_BACKGROUND 请填写 1 或 0。")
        limit = setting("IMAGE_LIMIT", "8")
        if not re.fullmatch(r"[0-9]{1,2}", limit):
            raise ValueError("TVC54W_IMAGE_LIMIT 请填写 1 至 16 的整数。")
        return cls(model, None if effort == "off" else effort,
                   setting("IMAGE_MODEL", "gpt-image-2"), setting("SEARCH_MODEL", model),
                   setting("IMAGE_HOST_MODEL", model), bg in {"1", "true", "on"}, int(limit))

    def snapshot(self):
        return asdict(self)

    def options(self, purpose):
        host = {"chat": self.model, "search": self.search_model, "image": self.image_host_model}
        options = {"model": host[purpose]}
        if self.effort:
            options["reasoning"] = {"effort": self.effort}
        if self.background and purpose != "search":
            options["background"] = True
        return options


_default = ModelProfile.environment()
# Legacy consumers (reading.hosted_enabled, check_key) verify the process configuration.
CHAT, IMAGE, EFFORT = _default.model, _default.image, _default.effort
_project = ContextVar("project_models", default=_default)


def profile():
    return _project.get()


def image_limit():
    """Project policy for still image attachments, independent of provider capabilities."""
    return profile().image_limit


def use_project(saved):
    """On resume, even manifests from before host separation retain their original model."""
    if saved is None:
        return _project.set(ModelProfile.environment())
    model = saved["model"]
    return _project.set(ModelProfile(
        model, saved["effort"], saved["image"], saved.get("search_model", model),
        saved.get("image_host_model", model), saved.get("background", True),
        saved.get("image_limit", 8),
    ))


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
