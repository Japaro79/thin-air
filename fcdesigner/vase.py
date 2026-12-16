"""Parametric vase / lampshade toolpath with a non-planar Z wave.

The wall is one continuous spiral (vase mode). On top of the spiral rise,
every point gets a Z offset ``A * sin(k * theta)``: the same wave on every
turn, so consecutive turns stay exactly one layer height apart while the
whole wall ripples up and down.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Point3 = tuple[float, float, float]


@dataclass
class VaseParams:
    height: float = 80.0
    bottom_radius: float = 30.0
    top_radius: float = 40.0
    bulge: float = 8.0
    star_tips: int = 0
    star_tip_length: float = 0.0
    twist_deg: float = 0.0
    z_wave_amplitude: float = 0.0
    z_wave_count: int = 6
    z_wave_ramp: float = 5.0
    base_layers: int = 3
    layer_height: float = 0.2
    extrusion_width: float = 0.5
    segments_per_turn: int = 120
    center_x: float = 100.0
    center_y: float = 100.0


def _radius(p: VaseParams, theta: float, z_frac: float) -> float:
    r = p.bottom_radius + (p.top_radius - p.bottom_radius) * z_frac
    r += p.bulge * math.sin(math.pi * z_frac)
    if p.star_tips > 0:
        twist = math.radians(p.twist_deg) * z_frac
        r += p.star_tip_length * math.cos(p.star_tips * (theta - twist))
    return max(r, p.extrusion_width)


def _base(p: VaseParams) -> list[Point3]:
    """Flat spiral discs from the centre outwards, one per base layer."""
    pts: list[Point3] = []
    n = p.segments_per_turn
    outer = _radius(p, 0.0, 0.0)
    turns = max(1, math.ceil(outer / p.extrusion_width))
    for layer in range(p.base_layers):
        z = p.layer_height * (layer + 1)
        for i in range(turns * n + 1):
            theta = 2 * math.pi * i / n
            r = min(p.extrusion_width / 2 + p.extrusion_width * i / n, _radius(p, theta, 0.0))
            pts.append((p.center_x + r * math.cos(theta), p.center_y + r * math.sin(theta), z))
    return pts


def vase_path(p: VaseParams) -> list[Point3]:
    """Return the full toolpath (base, if any, then the spiral wall)."""
    n = p.segments_per_turn
    eh = p.layer_height
    z0 = eh * (p.base_layers + 1)
    wall_height = p.height - z0
    turns = max(1.0, wall_height / eh + 1)
    # a ramp at least 2*A long keeps the gap between turns within 0.5..1.5 layer heights
    ramp_len = max(p.z_wave_ramp, 2 * p.z_wave_amplitude, 1e-9)

    pts = _base(p)
    for i in range(int(turns * n) + 1):
        t = i / n
        theta = 2 * math.pi * t
        z_spiral = z0 + max(0.0, t - 1) * eh  # first turn flat on the bed / base
        z_frac = min(1.0, (z_spiral - eh) / max(p.height - eh, eh))
        ramp = min(1.0, (z_spiral - z0) / ramp_len)
        z = z_spiral + ramp * p.z_wave_amplitude * math.sin(p.z_wave_count * theta)
        r = _radius(p, theta, z_frac)
        pts.append((p.center_x + r * math.cos(theta), p.center_y + r * math.sin(theta), z))
    return pts


def wall_min_radius(points: list[Point3], p: VaseParams) -> float:
    """Smallest distance from the axis along the wall (the base is skipped)."""
    wall = points[len(_base(p)):]
    return min(math.hypot(x - p.center_x, y - p.center_y) for x, y, _ in wall)


def to_gcode(points: list[Point3], p: VaseParams, **kwargs) -> str:
    """G-code for the continuous wavy wall (kept for callers that work with points)."""
    from fcdesigner.toolpath import moves_from_points, moves_to_gcode

    return moves_to_gcode(moves_from_points(points, p), p, **kwargs)
