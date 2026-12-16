"""Collision limit for the non-planar Z wave.

Every turn carries the same wave, so the previous turn is always exactly one
layer height under the nozzle. The risk is the material printed just behind
the nozzle in the *same* turn: on a downhill stretch it sits higher than the
nozzle tip. Within the head's footprint (horizontal radius ``w``) the highest
it can be is::

    rise = 2 * A * sin(min(k * w / (2 * r), pi / 2))

(A = wave amplitude, k = waves per turn, r = wall radius). If that rise is
larger than the head clearance (how far the nozzle tip sticks out below the
heater block, sock or fan duct), the head hits the part.

Star tips make the path longer, which only lowers the slope, so using the
plain radius is on the safe side.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class HeadGeometry:
    clearance_mm: float
    obstruction_radius_mm: float
    lowest_part: str = ""
    confidence: str = "low"
    source: str = ""


def wave_rise(amplitude: float, waves_per_turn: int, radius: float, distance: float) -> float:
    """Highest the same-turn wave gets above the nozzle within ``distance`` mm."""
    half_angle = min(waves_per_turn * distance / (2 * radius), math.pi / 2)
    return 2 * amplitude * math.sin(half_angle)


def max_wave_amplitude(head: HeadGeometry, waves_per_turn: int, radius: float, safety: float = 0.8) -> float:
    """Largest amplitude whose rise stays under ``safety * clearance``."""
    if waves_per_turn <= 0:
        return math.inf
    unit_rise = wave_rise(1.0, waves_per_turn, radius, head.obstruction_radius_mm)
    return safety * head.clearance_mm / unit_rise
