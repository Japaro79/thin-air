# Contributing

Thanks for your interest in Thin Air. This guide covers the development setup, the conventions the code follows and
how to add a new design.

## Development setup

```bash
git clone https://github.com/Japaro79/thin-air.git
cd thin-air
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1   macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn fcdesigner.server:app --port 8600 --reload
```

Run the tests before every commit:

```bash
python -m pytest
```

To check the static site that GitHub Pages serves (Python running in the browser):

```bash
python -m scripts.build_site
python -m http.server 8700 --directory _site
```

Keep toolpath logic in `fcdesigner/api.py` and the modules it calls, never in `server.py`: the browser version only
ships the package without the server. Front-end code must use relative URLs so the site also works under
`/thin-air/` on GitHub Pages.

## Conventions

- **Language**: code, comments, docstrings, tests and commit messages are in English. User-facing text (slider
  labels, blurbs, error messages) is in Spanish, as the UI is.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`,
  `test:`, `refactor:`, `chore:`.
- **Tests first** for behaviour changes: write a failing test, make it pass, then refactor.
- **No build step** in the front end: plain ES modules only.
- **Units**: millimetres, degrees and mm/min, as FullControl uses them.

## Adding a design

1. **Write a builder** in `fcdesigner/designs.py`. It takes the cleaned slider values and the shared settings and
   returns the ordered list of moves:

   ```python
   def _mydesign(v: dict, s: SimpleNamespace) -> list[Move]:
       moves: list[Move] = []
       # s.layer_height, s.extrusion_width, s.center_x, s.center_y ...
       # tag every move with the right kind: print, bridge, travel, pin or blob
       return moves
   ```

2. **Declare the design** with its sliders. Each `Param` is `key, label, min, max, default, step, unit, group`:

   ```python
   MYDESIGN = Design(
       "mydesign", "My Design", "bridges",
       "One-sentence description shown in the catalogue.",
       "Printing note shown next to the sliders.",
       (
           Param("height", "Altura", 20, 150, 70, 1, "mm"),
           Param("radius", "Radio", 15, 60, 30, 1, "mm"),
       ),
       _mydesign,
   )
   ```

   The family must be one of the ids in `FAMILIES`.

3. **Register it** in the `DESIGNS` tuple at the end of `designs.py`. The catalogue, preview, statistics and G-code
   export pick it up automatically.

4. **Test it** in `tests/test_designs.py`: it builds with the defaults and with the slider extremes, its moves stay
   on the bed, it uses the move kinds you expect and it passes the clearance check with a typical head.

5. **Document it** in [docs/designs.md](docs/designs.md) and in the catalogue table of the README.

## Adding a printer

Add the brand and model to `PRINTERS` in `fcdesigner/printers.py`, using a `printer_name` id that FullControl ships.
If you know the head geometry, add it to `HEADS` so the clearance check uses it, and say where the numbers come from.

## Reporting a problem

Open an issue with the design, its slider values, your printer and, if possible, a photo of the print. For a bad
toolpath, attach the G-code.
