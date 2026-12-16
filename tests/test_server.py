import asyncio
import json
import math
import struct

from fcdesigner.designs import build
from fcdesigner.server import app, clean_settings, encode_preview, stats


def call(method, path, body=None):
    """Drive the ASGI app directly (no HTTP client dependency)."""
    payload = json.dumps(body).encode() if body is not None else b""
    sent = []

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": method, "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"content-type", b"application/json")], "scheme": "http", "server": ("test", 80),
             "client": ("test", 1), "root_path": "", "http_version": "1.1", "asgi": {"version": "3.0"}}
    asyncio.run(app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    data = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], {k.decode(): v.decode() for k, v in start["headers"]}, data


def test_catalog_lists_every_design_with_its_sliders_and_the_printers():
    status, _, data = call("GET", "/api/catalog")
    cat = json.loads(data)
    assert status == 200
    assert len(cat["designs"]) == 16 and len(cat["families"]) == 7
    strings = next(d for d in cat["designs"] if d["id"] == "strings")
    assert {"key", "label", "min", "max", "default", "step", "unit", "group", "choices", "integer"} <= set(strings["params"][0])
    assert "Prusa" in cat["printers"] and cat["settings"]


def test_preview_is_a_binary_block_with_one_record_per_move_and_stats_in_a_header():
    status, headers, data = call("POST", "/api/preview", {"design": "strings", "params": {"tiers": 1}})
    moves = build("strings", {"tiers": 1})
    (count,) = struct.unpack_from("<I", data)
    assert status == 200
    assert count == len(moves)
    assert len(data) == 4 + count * (12 + 1 + 2)
    x, y, z = struct.unpack_from("<3f", data, 4)
    assert abs(x - (moves[0].x - 100)) < 1e-4 and abs(z - moves[0].z) < 1e-4
    kinds = data[4 + 12 * count: 4 + 13 * count]
    assert kinds.count(2) == 36
    info = json.loads(headers["x-stats"])
    assert info["moves"] == count and info["air_moves"] == 36 and info["filament_m"] > 0


def test_preview_and_gcode_reject_an_unknown_design_or_printer():
    assert call("POST", "/api/preview", {"design": "nope"})[0] == 400
    assert call("POST", "/api/gcode", {"design": "nope"})[0] == 400
    assert call("POST", "/api/gcode", {"design": "pearls", "printer": ["Nobody", "X"]})[0] == 400


def test_gcode_downloads_as_a_named_file_and_follows_the_settings():
    body = {"design": "pearls", "params": {"height": 10}, "printer": ["Prusa", "MK4"],
            "settings": {"nozzle_temp": 233, "blob_speed": 350}}
    status, headers, data = call("POST", "/api/gcode", body)
    text = data.decode()
    assert status == 200
    assert headers["content-disposition"] == 'attachment; filename="thin-air-pearls.gcode"'
    assert "S233" in text and "G1 F350 E" in text


def test_stats_count_air_moves_and_blobs_separately():
    clean = clean_settings({})
    assert stats(build("pearls"), clean)["air_moves"] == 0
    assert stats(build("pearls"), clean)["blobs"] == len(build("pearls"))
    halo = stats(build("halo"), clean)
    assert halo["air_moves"] > 0 and halo["air_m"] > 0 and halo["minutes"] > 0


def test_settings_are_clamped():
    assert clean_settings({"layer_height": 5, "fan_percent": -3})["layer_height"] == 0.6
    assert clean_settings({"fan_percent": -3})["fan_percent"] == 0
    assert len(encode_preview([], 0, 0)) == 4


def test_catalog_marks_the_design_that_takes_a_drawing():
    _, _, data = call("GET", "/api/catalog")
    designs = {d["id"]: d for d in json.loads(data)["designs"]}
    assert designs["cenefa"]["draws"] and designs["cenefa"]["default_drawing"]
    assert not designs["strings"]["draws"]


def test_preview_accepts_a_drawing():
    body = {"design": "cenefa", "params": {"height": 20, "drawing": [[[0, 0.5], [1, 0.5]]]}}
    status, headers, data = call("POST", "/api/preview", body)
    assert status == 200 and json.loads(headers["x-stats"])["moves"] > 100


def test_stats_report_whether_the_head_fits_and_follow_the_head_settings():
    moves = build("bristle", {"stage": 5, "max_height": 20})
    tight = stats(moves, clean_settings({"nozzle_clear": 2}))["head"]
    roomy = stats(moves, clean_settings({"nozzle_clear": 12}))["head"]
    assert tight["hits"] > 0 and tight["part"] == "block"
    assert roomy["hits"] == 0 and roomy["checked"] > 0


def test_catalog_offers_a_cautious_head_for_the_bambu_enclosed_printers():
    _, _, data = call("GET", "/api/catalog")
    cat = json.loads(data)
    head = cat["heads"]["Bambu Lab|P1S (arranque del X1)"]
    limits = {p["key"]: p for p in cat["settings"]}
    assert all(limits[k]["min"] <= head[k] <= limits[k]["max"] for k in ("nozzle_clear", "block_width", "nozzle_width", "cone_height"))
    slope = math.degrees(math.atan(head["cone_height"] / (head["nozzle_width"] / 2 - 0.5)))
    assert 15 < slope < 25  # the shroud, not the nozzle, sets the limit on these machines
    assert "Creality|Ender 3" not in cat["heads"]
