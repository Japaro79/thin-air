import math

import pytest

from fcdesigner.patterns import PatternParams, build_moves
from fcdesigner.toolpath import moves_to_gcode, preview_traces
from fcdesigner.vase import VaseParams

VASE = VaseParams(height=30, bottom_radius=30, top_radius=30, bulge=0, base_layers=0, layer_height=0.2)
CELLS = 6


def angle_in_cell(m, p=VASE):
    """Position of a move inside its cell: 0..1, pillar first."""
    theta = math.atan2(m.y - p.center_y, m.x - p.center_x) % (2 * math.pi)
    return (theta / (2 * math.pi / CELLS)) % 1.0


def layers(moves):
    out = {}
    for m in moves:
        out.setdefault(m.layer, []).append(m)
    return out


def pp(**kw):
    base = dict(cells=CELLS, pillar_fraction=0.3, window_height=6, solid_band=3, bottom_ring=2, top_ring=2,
                arch_height=3, lattice_row_height=6, lattice_passes=3)
    base.update(kw)
    return PatternParams(**base)


# ---- pillars + straight bridges -------------------------------------------------

def test_pillars_window_layers_print_only_on_pillars():
    moves = build_moves("pillars", VASE, pp())
    window_layer = [ms for ms in layers(moves).values()
                    if any(m.kind == "travel" for m in ms[1:])][0]
    printed = [m for m in window_layer if m.kind == "print"]
    assert printed
    assert all(angle_in_cell(m) <= 0.3 + 1e-6 or angle_in_cell(m) > 1 - 1e-6 for m in printed)


def test_pillars_first_solid_layer_bridges_exactly_over_the_windows():
    moves = build_moves("pillars", VASE, pp())
    bridges = [m for m in moves if m.kind == "bridge"]
    assert bridges
    assert all(angle_in_cell(m) > 0.3 - 1e-6 for m in bridges)
    # every bridge layer is flat
    for ms in layers(bridges).values():
        assert max(m.z for m in ms) - min(m.z for m in ms) < 1e-9


# ---- arches ---------------------------------------------------------------------

def test_arch_bridge_rises_over_the_window_by_the_arch_height():
    moves = build_moves("arches", VASE, pp(arch_height=3))
    first_bridge_layer = layers([m for m in moves if m.kind == "bridge"])
    ms = first_bridge_layer[min(first_bridge_layer)]
    assert max(m.z for m in ms) - min(m.z for m in ms) == pytest.approx(3, abs=0.05)


def test_arches_flatten_with_every_gap_at_least_half_a_layer():
    moves = build_moves("arches", VASE, pp(arch_height=3))
    gaps = [m.gap if m.gap is not None else VASE.layer_height for m in moves if m.kind == "print"]
    assert all(g >= 0.5 * VASE.layer_height - 1e-9 for g in gaps)
    assert any(g < VASE.layer_height - 1e-6 for g in gaps)
    # the layer right under the second window band is flat again
    window_layers = sorted(l for l, ms in layers(moves).items() if any(m.kind == "travel" for m in ms[1:]))
    second_band_start = next(l for a, l in zip(window_layers, window_layers[1:]) if l - a > 1)
    before = layers(moves)[second_band_start - 1]
    assert max(m.z for m in before) - min(m.z for m in before) < 1e-9


# ---- lattice --------------------------------------------------------------------

def test_lattice_first_pass_hangs_in_the_air_and_later_passes_stack_on_it():
    moves = build_moves("lattice", VASE, pp(lattice_passes=3))
    by_layer = layers(moves)
    bridge_layers = sorted(l for l, ms in by_layer.items() if all(m.kind in ("bridge", "travel") for m in ms)
                           and any(m.kind == "bridge" for m in ms))
    assert bridge_layers
    first = [m for m in by_layer[bridge_layers[0]] if m.kind == "bridge"]
    second = [m for m in by_layer[bridge_layers[0] + 1] if m.kind == "print"]
    assert len(first) == len(second)
    for a, b in zip(first, second):
        assert b.z - a.z == pytest.approx(VASE.layer_height)
    # the strand zigzags up and down by the row height
    assert max(m.z for m in first) - min(m.z for m in first) == pytest.approx(6, abs=0.01)


def test_lattice_rows_alternate_so_strands_close_into_diamonds():
    moves = build_moves("lattice", VASE, pp(lattice_passes=1))
    by_layer = layers(moves)
    rows = [ms for ms in by_layer.values() if any(m.kind == "bridge" for m in ms)
            and max(m.z for m in ms) - min(m.z for m in ms) > 1]
    low_of = lambda ms: angle_in_cell(min(ms, key=lambda m: m.z))
    assert low_of(rows[0]) != pytest.approx(low_of(rows[1]), abs=0.05)


# ---- shared ---------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["wave", "pillars", "arches", "lattice"])
def test_every_pattern_stays_on_the_bed_and_within_height(kind):
    moves = build_moves(kind, VASE, pp())
    assert min(m.z for m in moves) >= VASE.layer_height - 1e-9
    assert max(m.z for m in moves) <= VASE.height + pp().arch_height + 0.5


def test_gcode_slows_down_on_bridges_and_retracts_before_travel():
    moves = build_moves("pillars", VASE, pp())
    gcode = moves_to_gcode(moves, VASE, printer_name="generic", print_speed=1500, bridge_speed=400)
    assert "F400" in gcode
    assert any(line.startswith("G1") and " E-" in line for line in gcode.splitlines())


def test_preview_separates_bridges_from_supported_material():
    moves = build_moves("pillars", VASE, pp())
    traces = preview_traces(moves, every_n_layers=1)
    assert set(traces) == {"print", "bridge"}
    assert any(z is not None for z in traces["bridge"][2])
