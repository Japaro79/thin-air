# Architecture

Thin Air has two parts: a Python package (`fcdesigner`) that turns slider values into a toolpath, and a static
front end (`web/`) that shows the catalogue, sends slider values to the server and renders the result.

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
| `server.py` | Starlette app. Validates the request, builds the moves, computes statistics and encodes the preview. Also defines the shared print settings (`SETTINGS`). |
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
