import math

import pytest

from fcdesigner.vase import VaseParams, vase_path, to_gcode


def test_wall_starts_flat_on_the_bed_and_reaches_the_requested_height():
    p = VaseParams(height=40, layer_height=0.2, z_wave_amplitude=2, z_wave_count=6, base_layers=0)
    pts = vase_path(p)
    first_turn = pts[: p.segments_per_turn]
    assert all(z == pytest.approx(p.layer_height) for _, _, z in first_turn)
    assert max(z for _, _, z in pts) == pytest.approx(p.height, abs=p.z_wave_amplitude + p.layer_height)


def test_z_wave_moves_z_within_one_turn_once_the_ramp_is_done():
    p = VaseParams(height=40, layer_height=0.2, z_wave_amplitude=2, z_wave_count=6, base_layers=0)
    pts = vase_path(p)
    n = p.segments_per_turn
    last_turn = pts[-n:]
    zs = [z for _, _, z in last_turn]
    # spiral rise over one turn is one layer height; the rest is the wave
    assert max(zs) - min(zs) == pytest.approx(2 * p.z_wave_amplitude + p.layer_height, rel=0.05)


def test_gap_between_consecutive_turns_is_one_layer_height_at_every_angle():
    p = VaseParams(height=30, layer_height=0.25, z_wave_amplitude=1.5, z_wave_count=4, base_layers=0)
    pts = vase_path(p)
    n = p.segments_per_turn
    for i in range(len(pts) - 2 * n, len(pts) - n):
        assert pts[i + n][2] - pts[i][2] == pytest.approx(p.layer_height, abs=1e-6)


def test_vase_has_a_solid_base_and_lampshade_does_not():
    vase = vase_path(VaseParams(height=10, base_layers=2))
    shade = vase_path(VaseParams(height=10, base_layers=0))
    min_r = lambda pts: min(math.hypot(x - 100, y - 100) for x, y, _ in pts)
    assert min_r(vase) < 2
    assert min_r(shade) > 5


def test_star_tips_and_bulge_change_the_radius():
    plain = vase_path(VaseParams(height=20, base_layers=0))
    star = vase_path(VaseParams(height=20, base_layers=0, star_tips=5, star_tip_length=4))
    r = lambda pts: [math.hypot(x - 100, y - 100) for x, y, _ in pts]
    assert max(r(star)) - min(r(star)) > max(r(plain)) - min(r(plain)) + 6


def test_gcode_contains_nonplanar_moves_for_the_chosen_printer():
    p = VaseParams(height=5, layer_height=0.2, z_wave_amplitude=1, z_wave_count=3, z_wave_ramp=1, base_layers=0)
    gcode = to_gcode(vase_path(p), p, printer_name="ender_3", nozzle_temp=215, bed_temp=60)
    assert "M104 S215" in gcode or "M109 S215" in gcode
    z_values = {round(float(tok[1:]), 3) for line in gcode.splitlines() if line.startswith("G1")
                for tok in line.split() if tok.startswith("Z")}
    assert len(z_values) > 50
