"""Serves the built agent workspace, so one host is enough for it and the API.

Build it with `npm run build:workspace` in store/ (the Dockerfile does). Without a
build, for example in development, this adds nothing.
"""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

WEB_DIR = Path(os.getenv("WEB_DIR", Path(__file__).parent.parent.parent / "web"))


def serve(app: FastAPI, web_dir: Path = WEB_DIR) -> None:
    if not web_dir.is_dir():
        return

    @app.get("/", include_in_schema=False)
    @app.get("/dashboard", include_in_schema=False)
    @app.get("/workspace", include_in_schema=False)
    @app.get("/workspace/{ticket_id}", include_in_schema=False)
    def page() -> FileResponse:
        """The same file for every page; the React app reads the address."""
        # The assets it names change with each release, so always check for a new one.
        return FileResponse(web_dir / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/assets", StaticFiles(directory=web_dir / "assets"))
