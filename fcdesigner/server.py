"""Thin Air: web studio for the design catalogue.

Run with:  python -m uvicorn fcdesigner.server:app --port 8600

This is a thin HTTP layer over ``fcdesigner.api``. The 3D preview travels as a
compact binary block (see ``encode_preview``) so dragging a slider stays fluid
even for paths with tens of thousands of moves.
"""

from __future__ import annotations

import json
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from fcdesigner import api
from fcdesigner.api import SETTINGS, ApiError, clean_settings, encode_preview, stats  # noqa: F401  (public names)

WEB = Path(__file__).resolve().parent.parent / "web"


async def _body(request: Request):
    try:
        return await request.json()
    except json.JSONDecodeError:
        return None


def _error(error: ApiError) -> JSONResponse:
    return JSONResponse({"error": str(error)}, status_code=400)


async def catalog(request: Request) -> JSONResponse:
    return JSONResponse(api.catalog())


async def preview(request: Request) -> Response:
    try:
        data, info = api.preview(await _body(request))
    except ApiError as error:
        return _error(error)
    return Response(data, media_type="application/octet-stream", headers={"X-Stats": json.dumps(info)})


async def gcode(request: Request) -> Response:
    try:
        text, filename = api.gcode(await _body(request))
    except ApiError as error:
        return _error(error)
    return Response(text, media_type="text/plain", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
    })


async def index(request: Request) -> FileResponse:
    return FileResponse(WEB / "index.html")


app = Starlette(routes=[
    Route("/", index),
    Route("/api/catalog", catalog),
    Route("/api/preview", preview, methods=["POST"]),
    Route("/api/gcode", gcode, methods=["POST"]),
    Mount("/static", StaticFiles(directory=WEB), name="static"),
])
