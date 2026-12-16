# Thin Air

**A browser studio for designing 3D-printed objects that a slicer would never produce.**

Thin Air generates G-code directly from parametric toolpaths built on [FullControl](https://fullcontrol.xyz).
Instead of slicing a mesh into flat layers, every design describes *how the nozzle moves*: bridges strung between
anchors, loops left to droop under gravity, strands drawn through open air, non-planar layers that ripple in Z, and
blobs deposited one by one. You tune each design with sliders, inspect the toolpath in a live 3D preview, check the
print head for collisions and download printer-ready G-code.

> The user interface is in Spanish. Code, comments and documentation are in English.

---

## Table of contents

- [Features](#features)
- [Design catalogue](#design-catalogue)
- [Quick start](#quick-start)
- [Usage](#usage)
- [Supported printers](#supported-printers)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Documentation](#documentation)
- [Safety notice](#safety-notice)
- [Acknowledgements](#acknowledgements)

## Features

- **16 parametric designs** across 7 printing techniques, each with validated sliders.
- **Live 3D preview** in the browser (three.js), with moves colour-coded by kind: supported, bridge, free strand,
  blob and travel. The preview is streamed as a compact binary block, so sliders stay fluid even for paths with tens
  of thousands of moves.
- **Freehand Z profile**: the *Cenefa* design lets you draw the nozzle's vertical motion and repeats it around the
  vase.
- **Print statistics**: move count, layers, height, filament used, length printed in the air and estimated time.
- **Head clearance check**: replays the toolpath and warns when the nozzle cone or heater block would hit plastic
  that is already printed.
- **Per-move speeds**: separate feed rates for supported lines, bridges, free strands and blob extrusion.
- **Printer profiles** from FullControl, including start and end G-code.
- **LED lamp kit support**: lamp designs can print the kit's neck ring as their own first millimetres, sliced from
  its mesh, so no gluing is needed.

## Design catalogue

| Family | Technique | Designs |
|--------|-----------|---------|
| Bridges | Straight spans between two supports | Strings, Colonnade, Arcade, Lattice |
| Drooloops | Loops left in the air on purpose, shaped by gravity | Bloom |
| Free strands | Filament drawn in empty space, strand by strand | Bristle, Coil, Meadow |
| Flat overhangs | 90-degree shelves, each line held by its neighbour | Halo |
| Non-planar layers | Layers that leave the horizontal plane and move in Z | Ripple, Weave, Dune, Cenefa |
| Blobs | Droplets placed one by one instead of lines | Pearls, Dew |
| Relief | The wall moves in and out of its outline | Basket |

See [docs/designs.md](docs/designs.md) for a description of every design.

## Quick start

### Requirements

- Python 3.12 (3.10 or newer should work; 3.12 is what the project is tested on)
- A modern browser with WebGL. three.js and the icon font load from a CDN, so the preview needs internet access.

### Install

```bash
git clone https://github.com/Japaro79/thin-air.git
cd thin-air
python -m venv .venv
```

Activate the virtual environment:

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install the dependencies:

```bash
pip install -r requirements.txt
```

### Run

```bash
python -m uvicorn fcdesigner.server:app --port 8600
```

Open <http://localhost:8600> in your browser.

## Usage

1. **Set up your machine** once under *Mi máquina*: brand, model, nozzle diameter and print head size. It is saved
   in your browser and used for the G-code and the clearance check.
2. **Pick a design** from the catalogue. Designs are grouped by technique family.
3. **Shape it** with the sliders. Every change rebuilds the toolpath and refreshes the 3D preview and statistics.
4. **Tune the print settings**: layer height, extrusion width, bed position, temperatures, fan and the speed of each
   kind of move.
5. **Read the clearance warning**, then download the G-code.

Read *Antes de imprimir* in the app before your first print: these parts barely touch the bed, so bed preparation
matters.

### Legacy prototype

`app.py` is the original Streamlit prototype (vase or lampshade with a non-planar wave or openwork walls). It is
kept for reference and is not the main application:

```bash
streamlit run app.py
```

## Supported printers

| Brand | Models |
|-------|--------|
| Bambu Lab | X1, P1S\*, P1P\* |
| Creality | Ender 3, Ender 5 Plus, CR-10 |
| Prusa | i3 (MK3), MINI, MK4 |
| Raise3D | Pro2 (nozzle 1) |
| Ultimaker | 2+ |
| Voron | Zero |
| Generic | No start G-code |

\* FullControl only ships a start sequence for the X1; the P1S and P1P entries reuse it and have not been verified on
those machines. The Bambu Lab head size used by the clearance check is a community-based estimate, not a
measurement.

## Project structure

```text
thin-air/
├── fcdesigner/          # Python package: toolpath generation and web server
│   ├── server.py        # Starlette app: catalogue, preview and G-code endpoints
│   ├── designs.py       # Design catalogue: sliders and toolpath builders
│   ├── toolpath.py      # Move model and G-code export through FullControl
│   ├── clearance.py     # Print head collision check
│   ├── limits.py        # Collision limit for the non-planar Z wave
│   ├── patterns.py      # Openwork walls: pillars, arches, lattice
│   ├── vase.py          # Spiral vase with a non-planar Z wave
│   ├── kit.py           # LED lamp kit neck ring, sliced from its mesh
│   ├── kits/            # Kit meshes (JSON)
│   └── printers.py      # Printer profiles and known head sizes
├── web/                 # Front end (vanilla JavaScript, no build step)
│   ├── index.html
│   ├── app.js           # UI: catalogue, sliders, drawing pad, downloads
│   ├── viewer.js        # WebGL toolpath viewer
│   └── styles.css
├── tests/               # pytest suite
├── app.py               # Legacy Streamlit prototype
├── sample_*.gcode       # Example outputs
└── requirements.txt
```

## Testing

```bash
python -m pytest
```

The suite covers every design builder, the toolpath model, the clearance and collision checks, the kit slicer, the
printer profiles and the HTTP API.

## Documentation

| Document | Contents |
|----------|----------|
| [docs/architecture.md](docs/architecture.md) | How a slider change becomes a preview and G-code; the move model |
| [docs/api.md](docs/api.md) | HTTP endpoints and the binary preview format |
| [docs/designs.md](docs/designs.md) | Every design and the technique behind it |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup, conventions and how to add a design |

## Safety notice

Thin Air produces G-code that deliberately does things a slicer avoids: printing in mid-air, moving the nozzle in Z
within a layer and extruding in place. Always watch the first print of a new design, start with conservative speeds
and temperatures, and check the clearance warning for your own print head. The clearance check is a warning, not a
guarantee: fan ducts, probes and wipers are not modelled.

## Acknowledgements

Built on [FullControl](https://fullcontrol.xyz) by Andrew Gleadall, which turns a list of points into G-code for
real printers.
