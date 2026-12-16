"""The framework-free API core: the same calls serve the local server and the browser (Pyodide)."""

import json
import struct

import pytest

from fcdesigner import api
from fcdesigner.designs import build


def test_catalog_is_plain_json_data():
    cat = api.catalog()
    assert json.loads(json.dumps(cat))["designs"][0]["id"] == cat["designs"][0]["id"]
    assert len(cat["designs"]) == 16 and len(cat["families"]) == 7
    assert cat["default_printer"] == ["Creality", "Ender 3"]


def test_preview_returns_the_binary_block_and_the_stats():
    data, info = api.preview({"design": "strings", "params": {"tiers": 1}})
    (count,) = struct.unpack_from("<I", data)
    assert count == len(build("strings", {"tiers": 1})) == info["moves"]
    assert len(data) == 4 + count * 15
    assert info["air_moves"] == 36


def test_gcode_returns_the_text_and_the_file_name():
    text, filename = api.gcode({"design": "pearls", "params": {"height": 10}, "printer": ["Prusa", "MK4"],
                                "settings": {"nozzle_temp": 233}})
    assert filename == "thin-air-pearls.gcode"
    assert "S233" in text


@pytest.mark.parametrize("call, body, message", [
    (api.preview, {"design": "nope"}, "Diseño desconocido."),
    (api.preview, "not a dict", "Diseño desconocido."),
    (api.gcode, {"design": "nope"}, "Diseño desconocido."),
    (api.gcode, {"design": "pearls", "printer": ["Nobody", "X"]}, "Impresora desconocida."),
])
def test_bad_requests_raise_an_api_error_with_the_user_message(call, body, message):
    with pytest.raises(api.ApiError) as error:
        call(body)
    assert str(error.value) == message
