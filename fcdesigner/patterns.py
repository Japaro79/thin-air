"""Openwork wall patterns with Z bridges.

The wall is "unrolled" into cells around the circumference. Each cell is a
pillar (fraction ``pillar_fraction`` of the cell) followed by a window.

- pillars: window layers print only the pillars; the first layer above a
  window bridges straight across it.
- arches:  same, but the bridge rises in an arch over the window; the next
  layers flatten the arch gradually (each layer at least half a layer
  height thick, extrusion scaled to the real thickness).
- lattice: zigzag strands between nodes. The first pass of each row hangs
  in the air between nodes; the next passes stack on it. Rows alternate
  by half a cell so the strands close into diamonds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fcdesigner.toolpath import Move, distance, moves_from_points
from fcdesigner.vase import VaseParams, _base, _radius, vase_path

KINDS = ("wave", "pillars", "arches", "lattice")


@dataclass
class PatternParams:
    cells: int = 8
    pillar_fraction: float = 0.3
    window_height: float = 10.0
    solid_band: float = 4.0
    bottom_ring: float = 3.0
    top_ring: float = 3.0
    arch_height: float = 4.0
    lattice_row_height: float = 8.0
    lattice_passes: int = 3


class _Builder:
    def __init__(self, p: VaseParams):
        self.p = p
        self.moves: list[Move] = []
        self.layer = 0
        if p.base_layers:
            base = _base(p)
            per = len(base) // p.base_layers
            for i, (x, y, z) in enumerate(base):
                self.moves.append(Move(x, y, z, "print", i // per))
            self.layer = p.base_layers

    def xy(self, theta: float, z: float) -> tuple[float, float]:
        p = self.p
        z_frac = min(1.0, max(0.0, (z - p.layer_height) / max(p.height - p.layer_height, p.layer_height)))
        r = _radius(p, theta, z_frac)
        return p.center_x + r * math.cos(theta), p.center_y + r * math.sin(theta)

    def add(self, theta: float, z: float, kind: str, gap: float | None = None, start: bool = False):
        x, y = self.xy(theta, z)
        m = Move(x, y, z, kind, self.layer, gap)
        if start and kind != "travel":
            # first move of a run: travel to it unless the nozzle is already there
            if not self.moves or distance(self.moves[-1], m) > 1.0:
                self.moves.append(Move(x, y, z, "travel", self.layer))
                return
        self.moves.append(m)

    def next_layer(self):
        self.layer += 1


def _cell_samples(p: VaseParams, cells: int, f: float):
    """(theta, s, in_window) samples around one turn; s = 0..1 inside the cell."""
    per_cell = max(8, p.segments_per_turn // cells)
    k_pillar = max(2, round(per_cell * f))
    k_window = max(2, per_cell - k_pillar)
    w = 2 * math.pi / cells
    samples = []
    for c in range(cells):
        for i in range(k_pillar):
            s = f * i / k_pillar
            samples.append((c * w + s * w, s, False))
        for i in range(k_window):
            s = f + (1 - f) * i / k_window
            samples.append((c * w + s * w, s, True))
    samples.append((2 * math.pi, 0.0, False))
    return samples


def _windowed(p: VaseParams, pp: PatternParams, arches: bool) -> list[Move]:
    b = _Builder(p)
    eh = p.layer_height
    f = pp.pillar_fraction
    z0 = eh * (p.base_layers + 1)
    wall_h = p.height - z0
    k_flat = math.ceil(pp.arch_height / (0.5 * eh)) if arches and pp.arch_height > 0 else 0
    solid = max(pp.solid_band, (k_flat + 1) * eh) if arches else pp.solid_band
    period = pp.window_height + solid
    n_windows = max(0, math.floor((wall_h - pp.bottom_ring - pp.top_ring + solid) / period))
    samples = _cell_samples(p, pp.cells, f)

    def arch(s: float, j: int) -> float:
        if not arches or s <= f or j >= k_flat:
            return 0.0
        return pp.arch_height * math.sin(math.pi * (s - f) / (1 - f)) * (1 - j / k_flat)

    layers_since_window = None  # j: 0 = bridge layer right above a window
    n_layers = int(round(wall_h / eh)) + 1
    for li in range(n_layers):
        z = z0 + li * eh
        h = z - z0
        rel = h - pp.bottom_ring
        idx = math.floor(rel / period) if rel >= 0 else -1
        in_window = 0 <= idx < n_windows and (rel - idx * period) < pp.window_height - 1e-9
        if in_window:
            for c in range(pp.cells):
                first = True
                for theta, s, win in samples:
                    if win or int(theta / (2 * math.pi / pp.cells) + 1e-9) != c:
                        continue
                    b.add(theta, z, "print", start=first)
                    first = False
                # close the pillar at its end edge
                b.add((c + f) * 2 * math.pi / pp.cells, z, "print")
            layers_since_window = 0
        else:
            j = layers_since_window
            first = True
            for theta, s, win in samples:
                off = arch(s, j) if j is not None else 0.0
                if j == 0 and win:
                    kind, gap = "bridge", None
                else:
                    kind = "print"
                    gap = eh + off - arch(s, j - 1) if j else None
                    if gap is not None and abs(gap - eh) < 1e-9:
                        gap = None
                b.add(theta, z + off, kind, gap, start=first)
                first = False
            if layers_since_window is not None:
                layers_since_window += 1
        b.next_layer()
    return b.moves


def _lattice(p: VaseParams, pp: PatternParams) -> list[Move]:
    b = _Builder(p)
    eh = p.layer_height
    z0 = eh * (p.base_layers + 1)
    n = p.segments_per_turn
    w = 2 * math.pi / pp.cells
    per_half = max(4, n // (2 * pp.cells))

    def ring(z, kind_at=lambda theta: "print"):
        for i in range(n + 1):
            theta = 2 * math.pi * i / n
            b.add(theta, z, kind_at(theta), start=(i == 0))
        b.next_layer()

    z = z0
    while z - z0 < pp.bottom_ring - 1e-9:
        ring(z)
        z += eh
    z_ring_top = z - eh

    row_pitch = pp.lattice_row_height + pp.lattice_passes * eh
    top_limit = p.height - pp.top_ring
    row = 0
    z_row = z_ring_top + eh
    last_top = z_ring_top
    while z_row + pp.lattice_row_height + (pp.lattice_passes - 1) * eh <= top_limit + 1e-9:
        shift = 0.0 if row % 2 == 0 else w / 2
        for q in range(pp.lattice_passes):
            kind = "bridge" if q == 0 else "print"
            zb = z_row + q * eh
            first = True
            for c in range(pp.cells):
                for half in range(2):
                    for i in range(per_half):
                        t = i / per_half
                        theta = shift + c * w + (half + t) * w / 2
                        zz = zb + pp.lattice_row_height * (t if half == 0 else 1 - t)
                        b.add(theta, zz, kind, start=first)
                        first = False
            b.add(shift + 2 * math.pi, zb, kind)
            b.next_layer()
        last_top = z_row + pp.lattice_row_height + (pp.lattice_passes - 1) * eh
        z_row += row_pitch
        row += 1

    # top ring: the first layer rests only on the last row's top nodes
    last_shift = 0.0 if (row - 1) % 2 == 0 else w / 2
    node_tol = math.radians(2)

    def on_node(theta: float) -> bool:
        d = (theta - last_shift - w / 2) % w
        return min(d, w - d) <= node_tol

    z = last_top + eh
    first_top = True
    while z <= p.height + 1e-9:
        if first_top and row > 0:
            ring(z, lambda theta: "print" if on_node(theta) else "bridge")
        else:
            ring(z)
        first_top = False
        z += eh
    return b.moves


def build_moves(kind: str, p: VaseParams, pp: PatternParams) -> list[Move]:
    if kind == "wave":
        return moves_from_points(vase_path(p), p)
    if kind == "pillars":
        return _windowed(p, pp, arches=False)
    if kind == "arches":
        return _windowed(p, pp, arches=True)
    if kind == "lattice":
        return _lattice(p, pp)
    raise ValueError(f"unknown pattern: {kind}")
