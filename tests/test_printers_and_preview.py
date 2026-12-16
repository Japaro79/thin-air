import pytest

from fcdesigner.printers import PRINTERS, printer_id
from fcdesigner.toolpath import moves_from_points, preview_traces
from fcdesigner.vase import VaseParams, to_gcode, vase_path


def test_printers_are_grouped_by_brand_then_model():
    assert "Creality" in PRINTERS
    assert "Ender 3" in PRINTERS["Creality"]
    assert printer_id("Creality", "Ender 3") == "ender_3"
    assert printer_id("Prusa", "MK4") == "prusa_mk4"


@pytest.mark.parametrize("brand,model", [(b, m) for b, ms in PRINTERS.items() for m in ms])
def test_every_listed_printer_generates_gcode(brand, model):
    p = VaseParams(height=1, base_layers=0, segments_per_turn=12)
    gcode = to_gcode(vase_path(p), p, printer_name=printer_id(brand, model))
    assert "G1" in gcode


def test_preview_breaks_the_line_between_layers_and_can_skip_layers():
    p = VaseParams(height=2, layer_height=0.2, base_layers=0, segments_per_turn=10)
    moves = moves_from_points(vase_path(p), p)
    xs, ys, zs = preview_traces(moves, every_n_layers=1)["print"]
    assert None in zs  # a break between layers, so they don't merge into a surface
    assert len([z for z in zs if z is not None]) >= len(moves)

    _, _, half = preview_traces(moves, every_n_layers=2)["print"]
    assert len([z for z in half if z is not None]) < len(moves) * 0.6
