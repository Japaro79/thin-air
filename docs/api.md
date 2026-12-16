# HTTP API

The server is a [Starlette](https://www.starlette.io/) application in `fcdesigner/server.py`. All endpoints are
relative to the server root (by default `http://localhost:8600`).

The online version on GitHub Pages has no HTTP API: the same functions (`fcdesigner/api.py`) run in the browser.
See [architecture.md](architecture.md#two-ways-to-run-one-code-path).

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/` | The web application (`web/index.html`) |
| GET | `/static/...` | Files under `web/` |
| GET | `/api/catalog` | Families, designs, sliders, print settings and printers |
| POST | `/api/preview` | Binary toolpath preview and statistics |
| POST | `/api/gcode` | G-code file |

## GET /api/catalog

Returns JSON:

```json
{
  "families": [{"id": "bridges", "name": "Puentes", "technique": "..."}],
  "designs": [{
    "id": "strings", "name": "Strings", "family": "bridges",
    "blurb": "...", "note": "...",
    "params": [{"key": "radius", "label": "Radio del aro", "min": 20, "max": 70, "default": 40,
                "step": 1, "unit": "mm", "group": "Forma", "help": "", "choices": [], "integer": true}],
    "draws": false,
    "default_drawing": null
  }],
  "settings": [{"key": "layer_height", "...": "..."}],
  "printers": {"Creality": {"Ender 3": "ender_3"}},
  "heads": {"Bambu Lab|X1": {"nozzle_clear": 4.0, "block_width": 60.0, "nozzle_width": 22.0, "cone_height": 4.0}},
  "default_printer": ["Creality", "Ender 3"]
}
```

## Request body for preview and G-code

```json
{
  "design": "strings",
  "params": {"radius": 40},
  "settings": {"layer_height": 0.2, "extrusion_width": 0.5, "nozzle_temp": 210},
  "printer": ["Creality", "Ender 3"]
}
```

- `design` is required and must be a design id from the catalogue.
- `params` and `settings` are optional. Missing keys take their default; out-of-range values are clamped.
- For designs with `draws: true`, `params.drawing` is a list of strokes, each a list of `[u, v]` points in the unit
  square.
- `printer` is only read by `/api/gcode`. It defaults to `["Generic", "Generic (no start G-code)"]`.

### Print settings

| Key | Default | Range | Unit |
|-----|---------|-------|------|
| `layer_height` | 0.2 | 0.08 – 0.6 | mm |
| `extrusion_width` | 0.5 | 0.2 – 1.2 | mm |
| `center_x`, `center_y` | 100 | 20 – 300 | mm |
| `nozzle_temp` | 210 | 150 – 300 | °C |
| `bed_temp` | 60 | 0 – 120 | °C |
| `fan_percent` | 100 | 0 – 100 | % |
| `print_speed` | 1500 | 300 – 10000 | mm/min |
| `bridge_speed` | 600 | 100 – 5000 | mm/min |
| `pin_speed` | 120 | 30 – 1000 | mm/min |
| `blob_speed` | 300 | 50 – 2000 | mm/min |
| `nozzle_clear` | 4 | 2 – 20 | mm |
| `block_width` | 24 | 8 – 80 | mm |
| `nozzle_width` | 7 | 3 – 40 | mm |
| `cone_height` | 3 | 1 – 10 | mm |

## POST /api/preview

Returns `application/octet-stream` with statistics in the `X-Stats` header.

### Binary layout (little-endian)

| Offset | Type | Content |
|--------|------|---------|
| 0 | `uint32` | `n`, number of moves |
| 4 | `float32[3n]` | `x, y, z` of each move; `x` and `y` relative to the bed centre |
| 4 + 12n | `uint8[n]` | kind of each move |
| 4 + 13n | `uint16[n]` | layer of each move (capped at 65535) |

Kind codes: `0` travel, `1` print, `2` bridge, `3` pin, `4` blob.

### X-Stats header (example values)

```json
{
  "moves": 18234, "air_moves": 960, "blobs": 0, "layers": 120, "height": 24.0,
  "filament_m": 3.41, "air_m": 0.52, "minutes": 47,
  "head": {"hits": 0, "checked": 5210, "worst": 1.2, "part": "...", "z_from": null, "z_to": null}
}
```

`minutes` is an estimate from path length and per-kind speeds; it ignores acceleration and travel moves.

## POST /api/gcode

Returns `text/plain` as an attachment named `thin-air-<design>.gcode`.

## Errors

| Status | Body | Cause |
|--------|------|-------|
| 400 | `{"error": "Diseño desconocido."}` | Missing, malformed or unknown `design` |
| 400 | `{"error": "Impresora desconocida."}` | Unknown brand or model in `printer` |
