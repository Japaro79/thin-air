"""Head clearance: would the nozzle or the heater block run into plastic that is already printed?

The nozzle tip reaches down between things, but the print head around it is much wider:

    block_width
  |<----------->|
  +-------------+  ---
  |    block    |   ^
  +----+   +----+   |  nozzle_clear (tip to the underside of the block or its sock)
       |   |        |
       \\   /  ---   |   the cone: from the flat tip out to nozzle_width
        \\_/   _v_  _v_

The cone widens from the tip to nozzle_width over cone_height.

The check replays the toolpath in print order, keeps a height map of everything
laid down so far and, at each sampled nozzle position, compares that map with the
underside of the head. It is a warning, not a guarantee: the block is treated as
round, and fan ducts, probes and wipers are not modelled.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fcdesigner.toolpath import Move

TIP_RADIUS = 0.5    # flat at the end of the nozzle
OWN_BEAD = 1.5      # closer than this is the line being printed and its direct neighbours
TOLERANCE = 0.3     # slack for the height map's coarseness
FINE, COARSE = 1.0, 3.0   # cell sizes: around the nozzle, under the block
STEP = 1.5          # longer moves are sampled along their length


@dataclass(frozen=True)
class Head:
    nozzle_width: float = 7.0   # widest part of the nozzle (its hex), mm
    nozzle_clear: float = 4.0   # nozzle tip to the underside of the heater block, mm
    block_width: float = 24.0   # heater block with its sock, mm
    cone_height: float = 3.0    # height over which the nozzle widens from its tip to nozzle_width, mm


def _offsets(head: Head):
    """Cells around the nozzle position and how high the plastic in each may stand above the tip."""
    nozzle_r, block_r = head.nozzle_width / 2, head.block_width / 2
    fine = []
    reach = math.ceil(nozzle_r / FINE)
    for i in range(-reach, reach + 1):
        for j in range(-reach, reach + 1):
            d = math.hypot(i, j) * FINE
            if OWN_BEAD <= d <= nozzle_r:
                # lenient by most of a cell, so a coarse map never invents a collision
                share = min(1.0, (d + 0.7 * FINE - TIP_RADIUS) / max(nozzle_r - TIP_RADIUS, 0.1))
                fine.append((i, j, min(head.cone_height, head.nozzle_clear) * share + TOLERANCE))
    coarse = []
    reach = math.ceil(block_r / COARSE)
    for i in range(-reach, reach + 1):
        for j in range(-reach, reach + 1):
            d = math.hypot(i, j) * COARSE
            if nozzle_r + COARSE / 2 <= d <= block_r - COARSE / 2:
                coarse.append((i, j, head.nozzle_clear + TOLERANCE))
    return fine, coarse


def check(moves: list[Move], head: Head | None = None, max_checks: int = 12_000) -> dict:
    """Replay ``moves`` and report where the head would touch what is already printed.

    Returns ``hits`` (sampled positions in collision), ``checked`` (positions sampled),
    ``worst`` (mm the plastic stands above the head's underside at the worst spot),
    ``part`` ("nozzle" or "block" for that worst spot) and the height range ``z_from``..``z_to``.
    """
    head = head or Head()
    fine_offsets, coarse_offsets = _offsets(head)

    samples = 0
    prev = None
    for m in moves:
        if prev is not None:
            samples += max(1, min(60, math.ceil(math.dist((prev.x, prev.y, prev.z), (m.x, m.y, m.z)) / STEP)))
        prev = m
    stride = max(1, math.ceil(samples / max_checks))

    fine: dict[tuple[int, int], float] = {}
    coarse: dict[tuple[int, int], float] = {}
    hits = checked = index = 0
    worst, part = 0.0, None
    z_from, z_to = math.inf, -math.inf
    prev = None
    for m in moves:
        if prev is None:
            prev = m
            continue
        pieces = max(1, min(60, math.ceil(math.dist((prev.x, prev.y, prev.z), (m.x, m.y, m.z)) / STEP)))
        top = 0.0
        if m.kind == "blob":
            top = (6 * (m.volume or 0.0) / math.pi) ** (1 / 3) * 0.6  # a drop stands above the tip
        for step in range(1, pieces + 1):
            t = step / pieces
            x, y, z = prev.x + (m.x - prev.x) * t, prev.y + (m.y - prev.y) * t, prev.z + (m.z - prev.z) * t
            fi, fj = round(x / FINE), round(y / FINE)
            ci, cj = round(x / COARSE), round(y / COARSE)
            index += 1
            if index % stride == 0:
                checked += 1
                over, where = 0.0, None
                for i, j, allowed in fine_offsets:
                    h = fine.get((fi + i, fj + j))
                    if h is not None and h - z - allowed > over:
                        over, where = h - z - allowed, "nozzle"
                for i, j, allowed in coarse_offsets:
                    h = coarse.get((ci + i, cj + j))
                    if h is not None and h - z - allowed > over:
                        over, where = h - z - allowed, "block"
                if where:
                    hits += 1
                    z_from, z_to = min(z_from, z), max(z_to, z)
                    if over > worst:
                        worst, part = over, where
            if m.kind != "travel":
                if fine.get((fi, fj), -1.0) < z + top:
                    fine[(fi, fj)] = z + top
                if coarse.get((ci, cj), -1.0) < z + top:
                    coarse[(ci, cj)] = z + top
        prev = m

    return {
        "hits": hits,
        "checked": checked,
        "worst": round(worst, 1),
        "part": part,
        "z_from": round(z_from, 1) if hits else None,
        "z_to": round(z_to, 1) if hits else None,
    }
