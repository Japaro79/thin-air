"""Build the static site published on GitHub Pages.

Usage:  python -m scripts.build_site [output_dir]      (default: _site)

The site needs no server:
  index.html                       the page (web/index.html)
  static/*                         the front end (web/)
  static/data/catalog.json         the design catalogue
  static/data/previews/<id>.bin    every design's preview with default values
  static/data/previews/stats.json  the statistics of those previews
  static/py/fcdesigner.zip         the Python package, run in the browser by Pyodide
"""

from __future__ import annotations

import json
import shutil
import sys
import zipfile
from pathlib import Path

from fcdesigner import api

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
PACKAGE = ROOT / "fcdesigner"
SERVER_ONLY = {"server.py"}  # needs Starlette; the browser talks to fcdesigner.api directly


def _pack(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.name in SERVER_ONLY:
                continue
            if path.suffix not in (".py", ".json"):
                continue
            archive.write(path, path.relative_to(ROOT).as_posix())


def build_site(out: Path) -> Path:
    out = Path(out)
    static = out / "static"
    if static.exists():
        shutil.rmtree(static)
    static.mkdir(parents=True)
    page = (WEB / "index.html").read_text(encoding="utf-8")
    marker = '<meta charset="utf-8">'
    if page.count(marker) != 1:
        raise RuntimeError(f"web/index.html must contain {marker!r} exactly once")
    page = page.replace(marker, marker + '\n  <meta name="thin-air-mode" content="static">')
    (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
    for path in WEB.iterdir():
        if path.is_file() and path.name != "index.html":
            shutil.copy2(path, static / path.name)
    (out / ".nojekyll").write_text("", encoding="utf-8")

    data = static / "data"
    previews = data / "previews"
    previews.mkdir(parents=True)
    catalog = api.catalog()
    (data / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    stats = {}
    for design in catalog["designs"]:
        binary, info = api.preview({"design": design["id"]})
        (previews / f"{design['id']}.bin").write_bytes(binary)
        stats[design["id"]] = info
    (previews / "stats.json").write_text(json.dumps(stats), encoding="utf-8")

    _pack(static / "py" / "fcdesigner.zip")
    return out


if __name__ == "__main__":
    target = build_site(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
    print(f"Site built in {target}")
