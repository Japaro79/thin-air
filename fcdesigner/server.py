"""Thin Air: web studio for the design catalogue.

Run with:  python -m uvicorn fcdesigner.server:app --port 8600

The 3D preview travels as a compact binary block (see ``encode_preview``) so
dragging a slider stays fluid even for paths with tens of thousands of moves.
"""

from __future__ import annotations

import json
import math
import struct
from array import array
from dataclasses import asdict
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from fcdesigner.clearance import Head, check
from fcdesigner.designs import DEFAULT_DRAWING, DESIGNS, FAMILIES, Param, default_settings
from fcdesigner.printers import HEADS, PRINTERS, printer_id
from fcdesigner.toolpath import Move, moves_to_gcode

WEB = Path(__file__).resolve().parent.parent / "web"
KIND_CODES = {"travel": 0, "print": 1, "bridge": 2, "pin": 3, "blob": 4}
FILAMENT_AREA = math.pi * (1.75 / 2) ** 2

SETTINGS: tuple[Param, ...] = (
    Param("layer_height", "Altura de capa", 0.08, 0.6, 0.2, 0.02, "mm", "Extrusión"),
    Param("extrusion_width", "Ancho de extrusión", 0.2, 1.2, 0.5, 0.05, "mm", "Extrusión"),
    Param("center_x", "Centro X en la cama", 20, 300, 100, 1, "mm", "Extrusión"),
    Param("center_y", "Centro Y en la cama", 20, 300, 100, 1, "mm", "Extrusión"),
    Param("nozzle_temp", "Boquilla", 150, 300, 210, 1, "C", "Temperatura"),
    Param("bed_temp", "Cama", 0, 120, 60, 1, "C", "Temperatura"),
    Param("fan_percent", "Ventilador", 0, 100, 100, 1, "%", "Temperatura"),
    Param("print_speed", "Líneas apoyadas", 300, 10000, 1500, 100, "mm/min", "Velocidad"),
    Param("bridge_speed", "Líneas en el aire", 100, 5000, 600, 50, "mm/min", "Velocidad"),
    Param("pin_speed", "Hebras libres", 30, 1000, 120, 10, "mm/min", "Velocidad"),
    Param("blob_speed", "Extrusión de gotas", 50, 2000, 300, 50, "mm/min", "Velocidad"),
    Param("nozzle_clear", "Punta a bloque", 2, 20, 4, 0.5, "mm", "Cabezal"),
    Param("block_width", "Ancho del bloque", 8, 80, 24, 1, "mm", "Cabezal"),
    Param("nozzle_width", "Ancho junto a la punta", 3, 40, 7, 0.5, "mm", "Cabezal"),
    Param("cone_height", "Alto del cono", 1, 10, 3, 0.5, "mm", "Cabezal"),
)


def clean_settings(values: dict | None) -> dict:
    values = values or {}
    return {p.key: p.clean(values.get(p.key, p.default)) for p in SETTINGS}


def geometry_settings(clean: dict):
    return default_settings(**{k: clean[k] for k in ("layer_height", "extrusion_width", "center_x", "center_y")})


def stats(moves: list[Move], clean: dict) -> dict:
    eh, w = clean["layer_height"], clean["extrusion_width"]
    speeds = {"print": clean["print_speed"], "bridge": clean["bridge_speed"], "pin": clean["pin_speed"]}
    volume = minutes = air_length = 0.0
    counts = dict.fromkeys(KIND_CODES, 0)
    prev = None
    for m in moves:
        counts[m.kind] += 1
        if m.kind == "blob":
            volume += m.volume or 0.0
            minutes += (m.volume or 0.0) / FILAMENT_AREA / clean["blob_speed"]
        elif prev is not None and m.kind != "travel":
            length = math.dist((prev.x, prev.y, prev.z), (m.x, m.y, m.z))
            area = math.pi * ((m.dia or w) / 2) ** 2 if m.kind == "pin" else w * (m.gap if m.gap is not None else eh)
            volume += length * area
            minutes += length / speeds[m.kind]
            if m.kind in ("bridge", "pin"):
                air_length += length
        prev = m
    return {
        "moves": len(moves),
        "air_moves": counts["bridge"] + counts["pin"],
        "blobs": counts["blob"],
        "layers": moves[-1].layer + 1 if moves else 0,
        "height": round(max((m.z for m in moves), default=0.0), 1),
        "filament_m": round(volume / FILAMENT_AREA / 1000, 2),
        "air_m": round(air_length / 1000, 2),
        "minutes": round(minutes),
        "head": check(moves, Head(clean["nozzle_width"], clean["nozzle_clear"], clean["block_width"],
                                  clean["cone_height"])),
    }


def encode_preview(moves: list[Move], cx: float, cy: float) -> bytes:
    """uint32 count, then float32 xyz per move (relative to the centre), uint8 kind, uint16 layer."""
    coords = array("f")
    for m in moves:
        coords.extend((m.x - cx, m.y - cy, m.z))
    kinds = bytes(KIND_CODES[m.kind] for m in moves)
    layers = array("H", (min(m.layer, 65535) for m in moves))
    return struct.pack("<I", len(moves)) + coords.tobytes() + kinds + layers.tobytes()


def _spec(p: Param) -> dict:
    d = asdict(p)
    d["integer"] = p.integer
    return d


async def catalog(request: Request) -> JSONResponse:
    return JSONResponse({
        "families": [asdict(f) for f in FAMILIES],
        "designs": [
            {"id": d.id, "name": d.name, "family": d.family, "blurb": d.blurb, "note": d.note,
             "params": [_spec(p) for p in d.params], "draws": d.draws,
             "default_drawing": DEFAULT_DRAWING if d.draws else None}
            for d in DESIGNS.values()
        ],
        "settings": [_spec(p) for p in SETTINGS],
        "printers": PRINTERS,
        "heads": HEADS,
        "default_printer": ["Creality", "Ender 3"],
    })


async def _job(request: Request):
    try:
        body = await request.json()
    except json.JSONDecodeError:
        body = None
    if not isinstance(body, dict) or body.get("design") not in DESIGNS:
        return None
    design = DESIGNS[body["design"]]
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    settings = body.get("settings") if isinstance(body.get("settings"), dict) else {}
    clean = clean_settings(settings)
    moves = design.build(design.clean(params), geometry_settings(clean))
    return design, moves, clean, body


async def preview(request: Request) -> Response:
    job = await _job(request)
    if job is None:
        return JSONResponse({"error": "Diseño desconocido."}, status_code=400)
    _, moves, clean, _ = job
    return Response(
        encode_preview(moves, clean["center_x"], clean["center_y"]),
        media_type="application/octet-stream",
        headers={"X-Stats": json.dumps(stats(moves, clean))},
    )


async def gcode(request: Request) -> Response:
    job = await _job(request)
    if job is None:
        return JSONResponse({"error": "Diseño desconocido."}, status_code=400)
    design, moves, clean, body = job
    brand, model = (body.get("printer") or ["Generic", "Generic (no start G-code)"])[:2]
    try:
        printer = printer_id(brand, model)
    except (KeyError, TypeError):
        return JSONResponse({"error": "Impresora desconocida."}, status_code=400)
    text = moves_to_gcode(
        moves, geometry_settings(clean), printer_name=printer,
        nozzle_temp=clean["nozzle_temp"], bed_temp=clean["bed_temp"], fan_percent=clean["fan_percent"],
        print_speed=clean["print_speed"], bridge_speed=clean["bridge_speed"],
        pin_speed=clean["pin_speed"], blob_speed=clean["blob_speed"],
    )
    return Response(text, media_type="text/plain", headers={
        "Content-Disposition": f'attachment; filename="thin-air-{design.id}.gcode"',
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
