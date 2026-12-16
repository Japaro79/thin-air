"""The lamp kit's neck ring, sliced into toolpath lines.

A lamp shade needs the ring that locks onto the LED holder. Instead of printing
that ring apart and gluing it on, its mesh is sliced here, layer by layer, so a
design can print it as its own first few millimetres.

The ring is roughly a body of revolution with bayonet slots cut into it, so it is
sliced in polar form: at each layer a fan of rays from the axis finds where the
material starts and ends, and each stretch of material is filled with lines that
follow its inner and outer surface.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

MESH = Path(__file__).resolve().parent / "kits" / "led_kit_001_neck.json"
RAYS = 720  # one every half degree: about 0.3 mm apart on the ring


def _load():
    data = json.loads(MESH.read_text(encoding="utf-8"))
    vertices = [tuple(v) for v in data["vertices"]]
    triangles = [tuple(vertices[i] for i in t) for t in data["triangles"]]
    return vertices, triangles


_VERTICES, _TRIANGLES = _load()
HEIGHT = max(v[2] for v in _VERTICES)
OUTER = max(math.hypot(v[0], v[1]) for v in _VERTICES)
_TOP = [math.hypot(v[0], v[1]) for v in _VERTICES if v[2] > HEIGHT - 0.05]
SEAT = (min(_TOP) + max(_TOP)) / 2  # middle of the flat top face: where a wall stands on the ring


def _section(z: float) -> list[tuple[float, float, float, float]]:
    """Segments where the mesh crosses the plane at height z."""
    segments = []
    for a, b, c in _TRIANGLES:
        if min(a[2], b[2], c[2]) > z or max(a[2], b[2], c[2]) < z:
            continue
        cut = []
        for p, q in ((a, b), (b, c), (c, a)):
            if (p[2] - z) * (q[2] - z) < 0:
                t = (z - p[2]) / (q[2] - p[2])
                cut.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
        if len(cut) == 2:
            segments.append((*cut[0], *cut[1]))
    return segments


def _spans(z: float) -> list[list[tuple[float, float]]]:
    """For each ray, the radial stretches (from, to) that are inside the ring at height z."""
    hits: list[list[float]] = [[] for _ in range(RAYS)]
    step = 2 * math.pi / RAYS
    for px, py, qx, qy in _section(z):
        a0 = math.atan2(py, px)
        da = (math.atan2(qy, qx) - a0 + math.pi) % (2 * math.pi) - math.pi
        lo, hi = sorted((a0 / step, (a0 + da) / step))
        ex, ey = qx - px, qy - py
        for i in range(math.ceil(lo), math.ceil(hi)):  # half open: a shared corner is counted once
            dx, dy = math.cos(i * step), math.sin(i * step)
            denom = dx * ey - dy * ex
            if abs(denom) > 1e-12:
                r = (px * ey - py * ex) / denom
                if r > 0:
                    hits[i % RAYS].append(r)
    spans = []
    for ray in hits:
        ray.sort()
        spans.append([(ray[k], ray[k + 1]) for k in range(0, len(ray) - 1, 2)])
    return spans


def _thin(run: list[tuple[int, float]]) -> list[tuple[int, float]]:
    """Drop points along a plain arc; keep every point where the radius is changing."""
    kept = [run[0]]
    for k in range(1, len(run) - 1):
        index, r = run[k]
        changing = abs(r - run[k - 1][1]) > 0.02 or abs(run[k + 1][1] - r) > 0.02
        if changing or index - kept[-1][0] >= 4:
            kept.append(run[k])
    if len(run) > 1:
        kept.append(run[-1])
    return kept


@lru_cache(maxsize=8)
def layers(layer_height: float, width: float) -> tuple[tuple[float, tuple[tuple[tuple[float, float], ...], ...]], ...]:
    """The ring as ``(z, lines)`` per layer; each line is a run of (x, y) points around the axis."""
    count = max(1, math.ceil(HEIGHT / layer_height - 1e-6))
    step = 2 * math.pi / RAYS
    result = []
    for j in range(count):
        middle = min((j + 0.5) * layer_height, HEIGHT - 0.02) + 1e-4  # never exactly on a mesh vertex
        tracks: dict[tuple[int, int], list[float | None]] = {}
        for i, ray in enumerate(_spans(middle)):
            for s, (lo, hi) in enumerate(ray):
                if hi - lo < 0.5 * width:
                    continue
                n = max(1, round((hi - lo) / width))
                for k in range(n):
                    # evenly spread, so the first and last line hug the two surfaces
                    tracks.setdefault((s, k), [None] * RAYS)[i] = lo + (hi - lo) * (k + 0.5) / n
        lines = []
        for radii in tracks.values():
            runs: list[list[tuple[int, float]]] = []
            for i, r in enumerate(radii):
                if r is None:
                    continue
                if runs and runs[-1][-1][0] == i - 1 and abs(runs[-1][-1][1] - r) < 0.6 * width:
                    runs[-1].append((i, r))
                else:
                    runs.append([(i, r)])
            wraps = len(runs) > 1 and runs[0][0][0] == 0 and runs[-1][-1][0] == RAYS - 1
            if wraps and abs(runs[0][0][1] - runs[-1][-1][1]) < 0.6 * width:
                first = runs.pop(0)  # the same line, split only by where the fan of rays starts
                runs[-1].extend((i + RAYS, r) for i, r in first)
            for run in runs:
                closed = len(run) == RAYS
                run = _thin(run)
                if closed:
                    run.append((run[0][0] + RAYS, run[0][1]))
                if len(run) > 1:
                    lines.append(tuple((r * math.cos(i * step), r * math.sin(i * step)) for i, r in run))
        lines.sort(key=lambda line: math.hypot(*line[0]))
        result.append(((j + 1) * layer_height, tuple(lines)))
    return tuple(result)
