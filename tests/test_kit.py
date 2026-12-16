import math

from fcdesigner import kit


def radii(layer):
    return [math.hypot(x, y) for line in layer[1] for x, y in line]


def closed(line):
    return math.dist(line[0], line[-1]) < 1e-6


def test_the_ring_is_sliced_into_one_set_of_lines_per_layer_up_to_its_full_height():
    layers = kit.layers(0.2, 0.5)
    assert len(layers) == math.ceil(kit.HEIGHT / 0.2)
    assert [round(z, 2) for z, _ in layers[:3]] == [0.2, 0.4, 0.6]
    assert all(lines for _, lines in layers)


def test_every_line_stays_inside_the_ring_half_a_line_from_its_surfaces():
    for layer in kit.layers(0.2, 0.5):
        rs = radii(layer)
        assert min(rs) >= 31.5 + 0.25 - 0.05 and max(rs) <= kit.OUTER - 0.25 + 0.05


def test_the_top_face_is_plain_rings_and_the_bayonet_below_breaks_the_lines_up():
    layers = kit.layers(0.2, 0.5)
    top = layers[-1][1]
    assert len(top) == 5 and all(closed(line) for line in top)  # five closed rings to stand a wall on
    middle = layers[len(layers) // 2][1]
    assert len(middle) > 2 * len(top)                       # slots and lugs interrupt the lines
    assert any(not closed(line) for line in middle)


def test_thinner_lines_give_more_of_them():
    assert len(kit.layers(0.2, 0.4)[0][1]) > len(kit.layers(0.2, 0.8)[0][1])


def test_the_seat_is_the_middle_of_the_top_face():
    assert abs(kit.SEAT - 33.0) < 0.1 and abs(kit.OUTER - 34.2) < 0.05 and abs(kit.HEIGHT - 7.27) < 0.02
