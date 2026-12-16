"""Shared toolpath model: a list of moves, each tagged with what it is.

kind:
  - "print":  extrude on top of material below (normal wall)
  - "bridge": extrude with nothing directly below (printed slower)
  - "travel": move without extruding (retract before, unretract after)
  - "pin":    freeform strand drawn through open air with nothing around it
              (vertical pins, helices); round cross-section ``dia``, very slow
  - "blob":   move without extruding, then extrude ``volume`` mm3 in place

``gap`` is the local layer thickness under the move when it differs from the
nominal layer height (non-planar layers that converge); G-code generation
scales the extrusion to it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import fullcontrol as fc


@dataclass
class Move:
    x: float
    y: float
    z: float
    kind: str = "print"
    layer: int = 0
    gap: float | None = None
    dia: float | None = None
    volume: float | None = None


def moves_from_points(points, p, kind: str = "print") -> list[Move]:
    """Wrap the continuous wavy-wall path (vase.vase_path) as moves, one layer per turn."""
    from fcdesigner.vase import _base

    base_len = len(_base(p))
    per_disc = base_len // p.base_layers if p.base_layers else 0
    moves = []
    for i, (x, y, z) in enumerate(points):
        if i < base_len:
            layer = i // per_disc
        else:
            layer = p.base_layers + (i - base_len) // p.segments_per_turn
        moves.append(Move(x, y, z, kind, layer))
    return moves


def preview_traces(moves: list[Move], every_n_layers: int = 1) -> dict:
    """Line coordinates per kind ("print", "bridge") with ``None`` breaks, keeping one
    of every ``every_n_layers`` layers. Travel moves are not drawn."""
    traces = {"print": ([], [], []), "bridge": ([], [], [])}
    last_end = {"print": None, "bridge": None}
    every = max(1, every_n_layers)
    prev = None
    for m in moves:
        if m.layer % every or m.kind == "travel":
            prev = m if m.kind == "travel" else None
            continue
        xs, ys, zs = traces[m.kind]
        if prev is not None and prev.layer != m.layer:
            prev = None  # each layer is drawn as its own line
        if prev is not None and last_end[m.kind] is not prev:
            if xs:
                xs.append(None); ys.append(None); zs.append(None)
            xs.append(prev.x); ys.append(prev.y); zs.append(prev.z)
        elif prev is None and xs:
            xs.append(None); ys.append(None); zs.append(None)
        xs.append(m.x); ys.append(m.y); zs.append(m.z)
        last_end[m.kind] = m
        prev = m
    return traces


def moves_to_gcode(
    moves: list[Move],
    p,
    printer_name: str = "generic",
    nozzle_temp: int = 210,
    bed_temp: int = 60,
    print_speed: int = 1500,
    bridge_speed: int = 600,
    fan_percent: int = 100,
    retract_volume: float = 1.5,
    pin_speed: int = 120,
    blob_speed: int = 300,
) -> str:
    """Turn moves into G-code with the official FullControl library.

    ``p`` only needs ``layer_height`` and ``extrusion_width``.
    """
    eh = p.layer_height
    steps: list = []
    speed = print_speed
    geometry: tuple = ("rectangle", eh)
    extruding = True
    retracted = False
    for m in moves:
        if m.kind == "travel":
            if not retracted and steps:
                steps.append(fc.StationaryExtrusion(volume=-retract_volume, speed=2400))
                retracted = True
            if extruding and steps:
                steps.append(fc.Extruder(on=False))
                extruding = False
            steps.append(fc.Point(x=m.x, y=m.y, z=m.z))
            continue
        if m.kind == "blob":
            if extruding:
                steps.append(fc.Extruder(on=False))
                extruding = False
            steps.append(fc.Point(x=m.x, y=m.y, z=m.z))
            if retracted:
                steps.append(fc.StationaryExtrusion(volume=retract_volume, speed=2400))
                retracted = False
            steps.append(fc.StationaryExtrusion(volume=round(m.volume or 0.0, 4), speed=blob_speed))
            continue
        if not extruding:
            steps.append(fc.Extruder(on=True))
            extruding = True
        if retracted:
            steps.append(fc.StationaryExtrusion(volume=retract_volume, speed=2400))
            retracted = False
        want_speed = {"bridge": bridge_speed, "pin": pin_speed}.get(m.kind, print_speed)
        if want_speed != speed:
            steps.append(fc.Printer(print_speed=want_speed))
            speed = want_speed
        if m.kind == "pin":
            want = ("circle", round(m.dia or p.extrusion_width, 3))
            if want != geometry:
                steps.append(fc.ExtrusionGeometry(area_model="circle", diameter=want[1]))
                geometry = want
        else:
            want_h = round(m.gap if m.gap is not None else eh, 3)
            if geometry[0] != "rectangle":
                steps.append(fc.ExtrusionGeometry(area_model="rectangle", width=p.extrusion_width, height=want_h))
                geometry = ("rectangle", want_h)
            elif abs(want_h - geometry[1]) > 0.01:
                steps.append(fc.ExtrusionGeometry(height=want_h))
                geometry = ("rectangle", want_h)
        steps.append(fc.Point(x=m.x, y=m.y, z=m.z))

    controls = fc.GcodeControls(
        printer_name=printer_name,
        initialization_data={
            "primer": "front_lines_then_y",
            "print_speed": print_speed,
            "nozzle_temp": nozzle_temp,
            "bed_temp": bed_temp,
            "fan_percent": fan_percent,
            "extrusion_width": p.extrusion_width,
            "extrusion_height": eh,
        },
    )
    return fc.transform(steps, "gcode", controls, show_tips=False)


def distance(a: Move, b: Move) -> float:
    return math.dist((a.x, a.y, a.z), (b.x, b.y, b.z))
