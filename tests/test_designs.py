import math

import pytest

from fcdesigner.designs import DESIGNS, FAMILIES, build, default_settings
from fcdesigner.toolpath import moves_to_gcode

EXTRUDING = ("print", "bridge", "pin", "blob")
CX, CY = 100.0, 100.0


def radius(m):
    return math.hypot(m.x - CX, m.y - CY)


@pytest.mark.parametrize("design_id", list(DESIGNS))
def test_defaults_build_a_finite_path_that_starts_on_the_bed(design_id):
    moves = build(design_id)
    assert len(moves) > 50
    assert all(math.isfinite(v) for m in moves for v in (m.x, m.y, m.z))
    assert all(m.z > 0 for m in moves)
    assert all(m.kind in EXTRUDING + ("travel",) for m in moves)
    first = next(m for m in moves if m.kind in EXTRUDING)
    assert first.z <= 1.3
    assert first.kind in ("print", "blob")


def _extremes():
    for design in DESIGNS.values():
        for p in design.params:
            for value in (p.min, p.max):
                yield pytest.param(design.id, p.key, value, id=f"{design.id}-{p.key}-{value}")


@pytest.mark.parametrize("design_id,key,value", list(_extremes()))
def test_every_slider_extreme_builds(design_id, key, value):
    moves = build(design_id, {key: value})
    assert 0 < len(moves) < 400_000
    assert all(math.isfinite(v) and abs(v) < 1000 for m in moves for v in (m.x, m.y, m.z))
    assert all(m.z > 0 for m in moves)


def test_every_design_belongs_to_a_known_family():
    family_ids = {f.id for f in FAMILIES}
    assert {d.family for d in DESIGNS.values()} == family_ids


def test_clean_clamps_and_falls_back_to_the_default():
    design = DESIGNS["strings"]
    cleaned = design.clean({"radius": 9999, "anchors": "not a number", "tiers": 2.6})
    assert cleaned["radius"] == 70
    assert cleaned["anchors"] == 36
    assert cleaned["tiers"] == 3
    assert set(cleaned) == {p.key for p in design.params}


def test_strings_bridges_one_thread_per_anchor_in_each_tier_and_stays_on_the_ring():
    moves = build("strings", {"anchors": 24, "skip": 9, "tiers": 3, "radius": 40})
    bridges = [m for m in moves if m.kind == "bridge"]
    assert len(bridges) == 24 * 3
    assert all(abs(radius(m) - 40) < 1e-6 for m in bridges)
    assert len({round(m.z, 4) for m in bridges}) == 3


def test_strings_never_prints_a_thread_back_over_itself():
    # skip = anchors / 2 would send the nozzle there and back along one diameter
    moves = build("strings", {"anchors": 24, "skip": 12, "tiers": 1})
    pts = [(round(m.x, 3), round(m.y, 3)) for m in moves if m.kind == "bridge"]
    assert len(set(pts)) == 24


def test_bloom_petals_reach_out_from_the_wall_and_come_back():
    v = {"petals": 12, "bottom_radius": 20, "top_radius": 20, "petal_bottom": 10, "petal_top": 10}
    moves = build("bloom", v)
    bridges = [m for m in moves if m.kind == "bridge"]
    tips = [m for m in bridges if radius(m) > 25]
    assert len(tips) * 2 == len(bridges)
    assert len(tips) % 12 == 0 and tips
    assert all(abs(radius(m) - 30) < 1e-6 for m in tips)


def test_halo_shelf_moves_steadily_away_from_the_tube():
    out = [radius(m) for m in build("halo", {"direction": 0, "radius": 20, "width": 10}) if m.kind == "bridge"]
    assert out == sorted(out) and out[0] > 20 and abs(out[-1] - 30) < 0.6
    inward = [radius(m) for m in build("halo", {"direction": 1, "radius": 20, "width": 45}) if m.kind == "bridge"]
    assert inward == sorted(inward, reverse=True) and inward[-1] > 0


def test_bristle_pins_are_vertical_and_never_taller_than_one_stage_per_move():
    moves = build("bristle", {"stage": 2, "max_height": 20, "min_height": 3})
    pins = [(a, b) for a, b in zip(moves, moves[1:]) if b.kind == "pin"]
    assert pins
    for before, pin in pins:
        assert (before.x, before.y) == (pin.x, pin.y)
        assert 0 < pin.z - before.z <= 2 + 1e-9
    top = max(m.z for m in moves if m.kind == "pin")
    assert 19 < top - 3 * 0.2 <= 20  # the innermost pin sits just off the centre of the dome


def test_bristle_travels_above_everything_printed_so_far():
    moves = build("bristle")
    highest = 0.0
    for prev, m in zip(moves, moves[1:]):
        if m.kind == "travel" and prev.kind == "travel" and (m.x, m.y) != (prev.x, prev.y):
            assert m.z > highest
        if m.kind != "travel":
            highest = max(highest, m.z)


def test_pearls_are_only_blobs_with_a_volume():
    moves = build("pearls")
    assert all(m.kind == "blob" and m.volume > 0 for m in moves)


@pytest.mark.parametrize("design_id", list(DESIGNS))
def test_gcode_is_generated_for_every_design(design_id):
    small = {"height": 12, "wall_height": 4, "turns": 1, "pins": 6, "max_height": 4, "tiers": 1, "rim_height": 1}
    design = DESIGNS[design_id]
    values = {k: v for k, v in small.items() if any(p.key == k for p in design.params)}
    gcode = moves_to_gcode(build(design_id, values), default_settings())
    assert gcode.count("\n") > 50
    assert "G1" in gcode


def test_pin_moves_use_the_pin_speed_and_blobs_extrude_in_place():
    s = default_settings()
    pins = moves_to_gcode(build("bristle", {"pins": 6, "max_height": 4}), s, pin_speed=77)
    assert "F77" in pins
    blobs = moves_to_gcode(build("pearls", {"height": 10}), s, blob_speed=333)
    assert "G1 F333 E" in blobs


def _rows(moves, kind="pin"):
    rows = {}
    for m in moves:
        if m.kind == kind:
            rows.setdefault(m.layer, []).append(m)
    return [rows[k] for k in sorted(rows)]


def test_weave_rows_are_airborne_strands_that_weld_crest_to_trough():
    moves = build("weave", {"waves": 12, "row": 3, "height": 30, "lobes": 0})
    rows = _rows(moves)
    assert len(rows) >= 5
    for lower, upper in zip(rows, rows[1:]):
        crest = max(lower, key=lambda m: m.z)
        trough = min(upper, key=lambda m: m.z)
        assert 0 < crest.z - trough.z <= 0.3  # they overlap a little so they fuse
        nearest = min(upper, key=lambda m: math.dist((m.x, m.y), (crest.x, crest.y)))
        assert abs(nearest.z - trough.z) < 1e-6  # the trough sits right on the crest below
    assert not [m for m in moves if m.kind == "bridge"]


def test_weave_first_row_rests_on_the_printed_rim():
    moves = build("weave", {"rim": 2})
    first = _rows(moves)[0]
    rim_top = max(m.z for m in moves if m.kind == "print" and m.layer < first[0].layer)
    assert 0 < min(m.z for m in first) - rim_top <= 0.2 + 1e-9


def test_dew_puts_one_drop_on_every_crest():
    moves = build("dew", {"waves": 10, "row": 4, "height": 30})
    rows = _rows(moves)
    blobs = _rows(moves, "blob")
    assert len(blobs) == len(rows)
    for strand, drops in zip(rows, blobs):
        assert len(drops) == 10
        top = max(m.z for m in strand)
        assert all(abs(d.z - top) < 1e-6 and d.volume > 0 for d in drops)


def test_meadow_grows_many_springs_whose_height_follows_the_profile():
    moves = build("meadow", {"rings": 3, "max_turns": 6, "min_turns": 2, "profile": 1, "pitch": 3})
    tips = {}
    for m in moves:
        if m.kind == "pin":
            key = (round(m.x - CX, 0) // 4, round(m.y - CY, 0) // 4)
            tips[key] = max(tips.get(key, 0), m.z)
    assert len(tips) > 12
    base = 3 * 0.2
    assert abs(max(tips.values()) - base - 18) < 1e-6
    assert min(tips.values()) < base + 12


def test_meadow_travels_above_everything_printed_so_far():
    moves = build("meadow")
    highest = 0.0
    for prev, m in zip(moves, moves[1:]):
        if m.kind == "travel" and prev.kind == "travel" and (m.x, m.y) != (prev.x, prev.y):
            assert m.z > highest
        if m.kind != "travel":
            highest = max(highest, m.z)


def test_dune_layers_follow_the_surface_and_carry_their_own_thickness():
    moves = build("dune", {"height": 4, "min_height": 1.2, "pattern": 0})
    prints = [m for m in moves if m.kind == "print"]
    assert len(prints) == len([m for m in moves if m.kind != "travel"])
    layers = max(m.layer for m in prints) + 1
    for m in prints:
        assert 0.07 < m.gap <= 0.32 + 1e-9
        assert abs(m.gap * (m.layer + 1) - m.z) < 1e-6  # every layer is the same share of the local height
    top = [m.z for m in prints if m.layer == layers - 1]
    assert abs(max(top) - 4) < 0.05 and abs(min(top) - 1.2) < 0.2


TRIANGLE = [[[0, 0], [0.5, 1], [1, 0]]]
CYLINDER = {"bottom_radius": 30, "top_radius": 30, "bulge": 0, "base": 1}


def _angle(m):
    return math.atan2(m.y - CY, m.x - CX) % (2 * math.pi)


def test_cenefa_closed_wall_moves_z_along_the_drawn_curve_once_per_repeat():
    values = dict(CYLINDER, height=40, mode=0, repeats=8, amplitude=3, lean=0, drawing=TRIANGLE)
    moves = build("cenefa", values)
    assert all(m.kind in ("print", "travel") for m in moves)
    turn = [m for m in moves if m.layer == 120]
    climb = [m.z - 0.2 * _angle(m) / (2 * math.pi) for m in turn]  # take the steady spiral rise out
    assert abs(max(climb) - min(climb) - 6) < 0.1  # from -amplitude to +amplitude
    crests = sum(1 for a, b, c in zip(climb, climb[1:], climb[2:]) if b > a and b >= c and b > max(climb) - 0.3)
    assert crests == 8
    assert all(abs(radius(m) - 30) < 1e-6 for m in turn)  # only Z moves


def test_cenefa_starts_flat_on_the_bed_and_a_flat_drawing_gives_a_plain_spiral():
    wavy = build("cenefa", dict(CYLINDER, mode=0, amplitude=6, drawing=TRIANGLE))
    assert min(m.z for m in wavy) >= 0.2 - 1e-9
    flat = [m.z for m in build("cenefa", dict(CYLINDER, mode=0, drawing=[[[0, 0.5], [1, 0.5]]]))]
    assert all(b >= a - 1e-9 for a, b in zip(flat, flat[1:]))


def test_cenefa_open_mesh_rows_follow_the_drawing_and_weld_where_they_meet():
    lopsided = [[[0, 0], [0.2, 1], [1, 0]]]
    moves = build("cenefa", dict(CYLINDER, height=30, mode=1, repeats=10, amplitude=3, drawing=lopsided))
    rows = _rows(moves)
    assert len(rows) >= 4
    for lower, upper in zip(rows, rows[1:]):
        below = {round(_angle(m), 4): m.z for m in lower}
        gaps = [m.z - below[round(_angle(m), 4)] for m in upper if round(_angle(m), 4) in below]
        assert len(gaps) > 100
        assert -0.25 < min(gaps) <= -0.15  # they sink into each other a little so they fuse
        assert max(gaps) > 2               # and open up between the welds


def test_a_drawing_is_cleaned_and_a_missing_one_falls_back_to_the_default():
    design = DESIGNS["cenefa"]
    assert design.clean({})["drawing"] == design.clean(None)["drawing"] != []
    assert design.clean({"drawing": []})["drawing"] == []
    dirty = [[[-3, 0.5], ["x", 1], [0.5, float("nan")], [2, 9]], "nope", [[0.1]], [[0.2, 0.3]] * 5000] + [[[0, 0], [1, 1]]] * 100
    cleaned = design.clean({"drawing": dirty})["drawing"]
    assert cleaned[0] == [[0.0, 0.5], [1.0, 1.0]]
    assert len(cleaned) <= 40 and all(len(s) <= 400 for s in cleaned)
    assert "drawing" not in DESIGNS["strings"].clean({"drawing": dirty})


def test_basket_weaves_in_and_out_and_flips_every_few_layers():
    values = {"bottom_radius": 30, "top_radius": 30, "bulge": 0, "strands": 10, "depth": 1.5, "stack": 3, "base": 1}
    moves = build("basket", values)
    assert all(m.kind in ("print", "travel") for m in moves)
    offsets = [radius(m) - 30 for m in moves]
    assert abs(max(offsets) - 1.5) < 0.02 and abs(min(offsets) + 1.5) < 0.02
    quarter = 2 * math.pi / 10 / 4  # crest of the first strand

    def at(layer):
        m = min((m for m in moves if m.layer == layer),
                key=lambda m: abs(math.atan2(m.y - CY, m.x - CX) % (2 * math.pi) - quarter))
        return radius(m) - 30

    assert at(4) * at(7) < 0 and abs(at(4)) > 1.2
    assert at(4) * at(5) > 0


@pytest.mark.parametrize("wave", [1, 2])
def test_weave_still_welds_with_the_other_wave_shapes(wave):
    rows = _rows(build("weave", {"waves": 12, "row": 3, "height": 20, "wave": wave}))
    for lower, upper in zip(rows, rows[1:]):
        assert 0 < max(m.z for m in lower) - min(m.z for m in upper) <= 0.3


LAMPS = [d.id for d in DESIGNS.values() if any(p.key == "lamp" for p in d.params)]


def test_the_vases_can_become_lamps():
    assert set(LAMPS) >= {"cenefa", "weave", "dew", "basket", "bloom", "ripple", "lattice", "arcade", "colonnade"}


RING_TOP = 7.4  # the kit ring, rounded up to whole 0.2 mm layers


@pytest.mark.parametrize("design_id", LAMPS)
def test_a_narrow_lamp_stands_on_top_of_the_kit_ring(design_id):
    moves = build(design_id, {"lamp": 1, "bottom_radius": 20, "base": 0, "height": 30})
    ring = [m for m in moves if m.kind != "travel" and m.z <= RING_TOP + 1e-9]
    assert len({round(m.z, 2) for m in ring}) == 37
    assert all(31.5 < radius(m) < 34.3 for m in ring)  # nothing but the ring down there: open for the light
    wall = [m for m in moves if m.kind != "travel" and m.z > RING_TOP + 1e-9]
    first = min(wall, key=lambda m: m.z)
    assert first.z <= RING_TOP + 0.5 and 31.5 < radius(first) < 34.5  # the wall starts on the ring's top face
    assert moves.index(ring[-1]) < moves.index(wall[0])


@pytest.mark.parametrize("design_id", LAMPS)
def test_a_wide_lamp_gets_the_ring_embedded_in_a_floor_that_reaches_the_wall(design_id):
    moves = build(design_id, {"lamp": 1, "bottom_radius": 50, "top_radius": 50, "bulge": 0, "base": 0, "height": 30})
    printed = [m for m in moves if m.kind != "travel"]
    floor = [m for m in printed if m.z <= 0.6 + 1e-9 and 34.3 < radius(m) < 48.5]
    assert len({round(radius(m), 1) for m in floor}) > 20  # ring after ring from the kit out to the wall
    assert {round(m.z, 2) for m in floor} == {0.2, 0.4, 0.6}
    assert not [m for m in printed if radius(m) < 31.5]    # still open in the middle
    assert not [m for m in printed if m.z > 0.6 + 1e-9 and 34.4 < radius(m) < 44]  # only floor between ring and wall
    # ring and wall climb together: the ring is never more than 1 mm ahead (the head clears 4)
    ring_top = wall_top = 0.0
    for m in printed:
        if radius(m) < 34.3:
            ring_top = max(ring_top, m.z)
            assert ring_top <= wall_top + 1.0 or wall_top == 0.0
        else:
            wall_top = max(wall_top, m.z)
    assert abs(ring_top - RING_TOP) < 1e-6


def test_lamp_mode_is_off_by_default():
    moves = build("basket")
    assert min(radius(m) for m in moves if m.kind == "print") < 2  # the usual solid floor


def test_cenefa_closed_wall_extrudes_for_the_real_gap_under_each_line():
    moves = build("cenefa", dict(CYLINDER, mode=0, amplitude=3, repeats=8, lean=0, drawing=TRIANGLE))
    wall = [m for m in moves if m.kind == "print" and m.gap is not None]
    per_turn = sum(1 for m in wall if m.layer == 50)
    checked = 0
    for i in range(per_turn, len(wall)):
        below = wall[i - per_turn]
        if abs(_angle(wall[i]) - _angle(below)) < 1e-6 and wall[i].layer >= 2:
            assert abs(wall[i].gap - (wall[i].z - below.z)) < 0.011
            checked += 1
    assert checked > 5000
    growing = [m.gap for m in wall if 2 <= m.layer <= 20]
    assert max(growing) > 0.27 and min(growing) < 0.13   # stretched on the crests, squeezed in the troughs
    assert {round(m.gap, 3) for m in wall if m.layer > 40} == {0.2}  # once the wave is full size, plain layers
