import math

import pytest

from fcdesigner.limits import HeadGeometry, max_wave_amplitude, wave_rise
from fcdesigner.vase import VaseParams, vase_path, wall_min_radius

HEAD = HeadGeometry(clearance_mm=2.0, obstruction_radius_mm=10.0)


def test_rise_next_to_the_nozzle_follows_the_sine_and_caps_at_peak_to_trough():
    # k*w/(2r) = 6*10/(2*30) = 1 rad -> rise = 2A*sin(1)
    assert wave_rise(amplitude=1.0, waves_per_turn=6, radius=30, distance=10) == pytest.approx(2 * math.sin(1))
    # a very wide head always sees the full peak-to-trough height
    assert wave_rise(amplitude=1.0, waves_per_turn=6, radius=30, distance=100) == pytest.approx(2.0)


def test_max_amplitude_keeps_the_rise_under_the_clearance_with_safety_margin():
    a = max_wave_amplitude(HEAD, waves_per_turn=6, radius=30, safety=0.8)
    assert wave_rise(a, 6, 30, HEAD.obstruction_radius_mm) == pytest.approx(0.8 * HEAD.clearance_mm)


def test_more_waves_or_a_smaller_radius_lower_the_limit():
    base = max_wave_amplitude(HEAD, 4, 40)
    assert max_wave_amplitude(HEAD, 8, 40) < base
    assert max_wave_amplitude(HEAD, 4, 20) < base


def test_no_wave_means_no_limit():
    assert max_wave_amplitude(HEAD, 0, 30) == math.inf


def test_wall_min_radius_ignores_the_base():
    p = VaseParams(height=10, bottom_radius=30, top_radius=30, bulge=0, base_layers=2)
    assert wall_min_radius(vase_path(p), p) == pytest.approx(30, abs=0.01)
