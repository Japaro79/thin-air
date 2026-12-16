# Architecture

Thin Air has two parts: a Python package (`fcdesigner`) that turns slider values into a toolpath, and a static
front end (`web/`) that shows the catalogue, asks for toolpaths and renders the result.

## Two ways to run, one code path

The toolpath logic lives in `fcdesigner/api.py`, which has no web framework dependency. Two hosts call it:

| Mode | Where it runs | How the front end reaches it |
|------|---------------|------------------------------|
| **Server** (local development) | `fcdesigner/server.py`, a thin Starlette layer | `fetch('api/...')` |
| **Static** (GitHub Pages) | The visitor's browser, under Pyodide in a Web Worker | `postMessage` to `web/engine-worker.js` |

`web/engine.js` hides the difference from the rest of the UI. It picks the mode from a marker that
`scripts/build_site.py` adds to the published page (`<meta name="thin-air-mode" content="static">`).

In static mode:

- `static/data/catalog.json` and `static/data/previews/<design>.bin` are generated at build time, so the home page and
  any design at its default values need no Python at all.
- Any other request goes to the worker. On first use it loads Pyodide from jsDelivr, installs `fullcontrol` with
  micropip and unpacks `static/py/fcdesigner.zip` (the package without `server.py`).
- Only the newest preview matters while a slider is dragged: one job runs, one waits, and a waiting job is replaced
  when a newer one arrives.

The request flow below shows the server mode; in static mode the same calls go through the worker.

## Request flow

```text
 Browser (web/app.js)                         Server (fcdesigner/server.py)
 ────────────────────                         ─────────────────────────────
 GET /api/catalog  ─────────────────────────▶ families, designs, sliders, printers, heads
 slider change
 POST /api/preview {design, params, settings} ─▶ Design.clean(params)
                                                Design.build(clean, settings) → list[Move]
                   ◀──────────────────────────── binary preview + X-Stats header
 viewer.js draws the moves (three.js)
 "Download"
 POST /api/gcode   {..., printer}  ───────────▶ moves_to_gcode(...) via FullControl
                   ◀──────────────────────────── thin-air-<design>.gcode
```

Every request rebuilds the toolpath from scratch. The server keeps no state between requests.

## The move model

`fcdesigner/toolpath.py` defines the one data structure every design produces: an ordered list of `Move` objects.
Each move is a target point (`x`, `y`, `z`), the layer it belongs to and a `kind` that tells the G-code writer how
to reach it:

| Kind | Meaning | Printed with |
|------|---------|--------------|
| `print` | Extrude on top of material below (normal wall) | `print_speed` |
| `bridge` | Extrude with nothing directly below | `bridge_speed` |
| `travel` | Move without extruding (retract before, unretract after) | travel speed |
| `pin` | Free strand drawn through open air; round cross-section `dia` | `pin_speed` |
| `blob` | Stop, then extrude `volume` mm³ in place | `blob_speed` |

Two optional fields refine the extrusion:

- `gap`: local layer thickness under the move when it differs from the nominal layer height (non-planar layers that
  converge). Extrusion is scaled to it.
- `dia` / `volume`: strand diameter for `pin` moves and blob volume for `blob` moves.

Because designs only produce moves, the preview, the statistics, the clearance check and the G-code export all work
the same way for every design.

## Modules

| Module | Responsibility |
|--------|----------------|
| `designs.py` | The catalogue. `Param` describes and validates a slider, `Family` a technique, `Design` binds sliders to a builder function. `DESIGNS` is the registry the server reads. |
| `toolpath.py` | `Move`, G-code export through FullControl and preview traces for the Streamlit prototype. |
| `api.py` | Framework-free API core: validates the request, builds the moves, computes statistics, encodes the preview and writes the G-code. Defines the shared print settings (`SETTINGS`) and `ApiError`. |
| `server.py` | Starlette app: maps HTTP requests to `api.py` and `ApiError` to HTTP 400. |
| `clearance.py` | Replays the toolpath with a height map of what is already printed and compares it with the underside of the print head (nozzle cone plus heater block). |
| `limits.py` | Closed-form collision limit for a Z wave: the highest rise of same-turn material inside the head's footprint. |
| `patterns.py` | Openwork walls (pillars, arches, lattice) built from cells around the circumference. |
| `vase.py` | Continuous spiral vase with a non-planar Z wave. |
| `kit.py` | Slices the LED lamp kit's neck ring mesh in polar form so a lamp can print it as its own base. |
| `printers.py` | FullControl printer ids by brand and model, and known head sizes for the clearance check. |

## Validation

All input is untrusted and clamped, never rejected:

- `Param.clean` converts a value to a number, replaces non-numbers and NaN with the default, clamps it to
  `[min, max]` and rounds integer sliders.
- `clean_drawing` keeps only well-formed strokes of `[u, v]` points inside the unit tile, with limits on the number
  of strokes and points.
- An unknown design or printer returns HTTP 400.

## Front end

`web/` is plain HTML, CSS and ES modules with no build step. `index.html` loads three.js and its addons through an
import map from jsDelivr, and an icon font from unpkg. `viewer.js` is loaded on demand, so the catalogue still works
when three.js cannot be fetched.
