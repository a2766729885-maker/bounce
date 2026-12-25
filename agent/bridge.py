"""One background task per trusted stdio MCP, never import the desktop's credentials."""

import asyncio
import base64
import io
import json
import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from project import HERE, Image, preview, src


def config():
    return json.loads((HERE / "mcp.json").read_text("utf8"))["mcpServers"]


def spec(root, cfg):
    values = dict(
        home=str(Path.home()),
        here=str(HERE),
        project=str(root),
        python=sys.executable,
    )
    return StdioServerParameters(
        command=cfg["command"].format_map(values),
        args=[x.format_map(values) for x in cfg.get("args", [])],
        cwd=str(root),
        env={
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            **{k: os.environ[k] for k in cfg.get("pass_env", []) if k in os.environ},
        },
    )


class Server:
    def __init__(self, root, name, cfg):
        self.root, self.name, self.cfg = root, name, cfg
        self.ready = asyncio.Event()
        self.queue = asyncio.Queue()
        self.tools = {}
        self.error = None
        self.task = asyncio.create_task(self.run())

    async def run(self):
        try:
            with (self.root / f"{self.name}.log").open("a", encoding="utf8") as err:
                async with stdio_client(spec(self.root, self.cfg), errlog=err) as (
                    r,
                    w,
                ):
                    async with ClientSession(r, w, read_timeout_seconds=90) as s:
                        await s.initialize()
                        page = await s.list_tools()
                        items = list(page.tools)
                        for _ in range(9):
                            if not page.next_cursor:
                                break
                            page = await s.list_tools(
                                params=types.PaginatedRequestParams(
                                    cursor=page.next_cursor
                                )
                            )
                            items.extend(page.tools)
                        for t in items:
                            if (
                                "*" not in self.cfg["allow"]
                                and t.name not in self.cfg["allow"]
                            ):
                                continue
                            fn = f"mcp__{self.name}__{t.name}"
                            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", fn):
                                continue
                            self.tools[fn] = dict(
                                type="function",
                                name=fn,
                                description=(t.description or t.name)[:480],
                                parameters=t.input_schema,
                                strict=False,
                            )
                        self.ready.set()
                        while (job := await self.queue.get()) is not None:
                            name, args, reply = job
                            try:
                                res = await s.call_tool(
                                    name, args, read_timeout_seconds=80
                                )
                                result = self.convert(name, res)
                            except Exception as e:
                                result = (
                                    {
                                        "error": type(e).__name__
                                        + "，工具结果未知，请检查已有文件"
                                    },
                                    [],
                                )
                            if not reply.done():
                                reply.set_result(result)
        except Exception as e:
            while isinstance(e, BaseExceptionGroup):
                e = e.exceptions[0]
            self.error = type(e).__name__
        finally:
            self.ready.set()

    def convert(self, name, res):
        from react_agent.vision import cache_preview

        if res.is_error:
            text = " ".join(c.text for c in res.content if c.type == "text")
            msg = (
                "Illustrator 当前不可访问，请确认软件是否已打开"
                if self.name == "illustrator"
                else text[:500]
            )
            return {"error": msg}, []
        data = res.structured_content
        images = []
        if data is None:
            text = "\n".join(c.text for c in res.content if c.type == "text")
            try:
                data = json.loads(text)
            except ValueError:
                data = {"text": text[:12000]}
        if self.name == "studio":
            for file in data.get("show", [])[:4]:
                images.append([file, cache_preview(preview(src(self.root, file)))])
        for c in res.content:
            if c.type == "image" and len(images) < 4 and len(c.data) < 12_000_000:
                raw = base64.b64decode(c.data, validate=True)
                with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as im:
                    im.verify()
                images.append([name, cache_preview(raw)])
        return data, images

    async def call(self, fn, args):
        if fn not in self.tools or self.task.done():
            return {"error": "MCP 工具未连接"}, []
        if self.name == "illustrator" and args.get("app"):
            return {"error": "仅允许读取默认实例"}, []
        reply = asyncio.get_running_loop().create_future()
        await self.queue.put((fn.split("__", 2)[2], args, reply))
        done, _ = await asyncio.wait(
            [reply, self.task], return_when=asyncio.FIRST_COMPLETED
        )
        if reply in done:
            return reply.result()
        return {"error": "MCP 断开，检查已产生的文件，未自动重试"}, []


class Registry:
    def __init__(self, servers):
        self.servers = servers
        self.routes = {k: s for s in servers if not s.task.done() for k in s.tools}
        self.tools = [s.tools[k] for k, s in self.routes.items()]

    async def call(self, fn, args):
        if fn not in self.routes:
            return {"error": "工具未连接或未授权"}, []
        return await self.routes[fn].call(fn, args)


@asynccontextmanager
async def connect(root, settings=None):
    records = config() if settings is None else settings
    servers = [
        Server(root, k, v)
        for k, v in records.items()
        if v.get("enabled") and re.fullmatch("[a-z0-9_]{1,24}", k) and "__" not in k
    ]
    try:

        async def wait(s):
            try:
                await asyncio.wait_for(s.ready.wait(), 18)
            except TimeoutError:
                s.task.cancel()
                s.error = "连接超时"
            print(
                f"MCP {s.name}   {s.error or str(len(s.tools)) + ' 个工具'}", flush=True
            )

        await asyncio.gather(*(wait(s) for s in servers))
        yield Registry(servers)
    finally:
        for s in servers:
            if asyncio.current_task().cancelling():
                s.task.cancel()
            else:
                s.queue.put_nowait(None)
        await asyncio.gather(*(s.task for s in servers), return_exceptions=True)
