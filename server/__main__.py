"""Serve the local Bounce API with an isolated agent workspace."""
from pathlib import Path

from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
import uvicorn

from . import tvc_web as web


def create_app():
    app = Starlette(routes=web.tvc_routes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(web.ORIGINS),
        allow_methods=["GET", "HEAD", "POST"],
        allow_headers=["Content-Type", "Range"],
    )
    return app


if __name__ == "__main__":
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False, interpolate=False)
    uvicorn.run(create_app(), host="127.0.0.1", port=web.PORT, access_log=False, log_level="warning")
