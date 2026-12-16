import math

import pytest

from fcdesigner.clearance import Head, check
from fcdesigner.designs import DESIGNS, build
from fcdesigner.toolpath import Move

HEAD = Head(nozzle_width=8, nozzle_clear=4, block_width=24)


def pin(x, y, top):
    """A strand drawn straight up from the bed."""
    return [Move(x, y, 0.2, "travel"), Move(x, y, top, "pin")]


def line_at(x, z=0.2):
    """Lift clear, come down beside whatever stands at the origin and print a short line."""
    return [Move(x, -3, 12, "travel"), Move(x, -3, z, "travel"), Move(x, 3, z, "print")]


def test_a_plain_stack_of_rings_never_touches_the_head():
    moves = []
    for layer in range(50):
        z = 0.2 * (layer + 1)
        for i in range(73):
            a = 2 * math.pi * i / 72
            moves.append(Move(100 + 20 * math.cos(a), 100 + 20 * math.sin(a), z, "print" if i else "travel", layer))
    result = check(moves, HEAD)
    assert result["hits"] == 0 and result["checked"] > 100


def test_printing_right_next_to_something_tall_hits_the_nozzle_cone():
    result = check(pin(0, 0, 10) + line_at(2.5), HEAD)
    assert result["hits"] > 0 and result["part"] == "nozzle"
    assert result["worst"] > 5  # the strand stands far above the cone at that distance


def test_something_taller_than_the_nozzle_is_long_hits_the_heater_block():
    result = check(pin(0, 0, 10) + line_at(8), HEAD)
    assert result["hits"] > 0 and result["part"] == "block"
    assert abs(result["worst"] - (10 - 0.2 - 4)) < 0.5


def test_what_fits_under_the_block_or_lies_beyond_it_is_fine():
    assert check(pin(0, 0, 3.5) + line_at(8), HEAD)["hits"] == 0
    assert check(pin(0, 0, 10) + line_at(20), HEAD)["hits"] == 0


def test_a_longer_nozzle_clears_what_a_short_one_hits():
    moves = pin(0, 0, 6) + line_at(8)
    assert check(moves, Head(8, 4, 24))["hits"] > 0
    assert check(moves, Head(8, 7, 24))["hits"] == 0


def test_a_travel_that_crosses_something_tall_counts_too():
    low = pin(0, 0, 10) + [Move(-30, 0, 0.2, "travel"), Move(30, 0, 0.2, "travel")]
    assert check(low, HEAD)["hits"] > 0
    high = pin(0, 0, 10) + [Move(0, 0, 12, "travel"), Move(30, 0, 12, "travel")]
    assert check(high, HEAD)["hits"] == 0


def test_the_report_says_where_it_happens():
    result = check(pin(0, 0, 4.8) + line_at(8), HEAD)  # only the lowest pass is too close
    assert result["hits"] > 0 and result["z_from"] == result["z_to"] == 0.2


@pytest.mark.parametrize("design_id", list(DESIGNS))
def test_every_design_clears_a_standard_head_with_its_default_values(design_id):
    result = check(build(design_id))
    assert result["hits"] == 0, result
