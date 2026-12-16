"""The static site for GitHub Pages: front end, pre-built data and the Python package for Pyodide."""

import json
import zipfile

from fcdesigner import api
from scripts.build_site import build_site


def test_site_has_the_page_its_assets_and_no_jekyll(tmp_path):
    build_site(tmp_path)
    assert (tmp_path / "index.html").is_file()
    assert (tmp_path / ".nojekyll").is_file()
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert page.count('<meta name="thin-air-mode" content="static">') == 1  # no /api probe on the static site
    for name in ("app.js", "engine.js", "engine-worker.js", "viewer.js", "styles.css"):
        assert (tmp_path / "static" / name).is_file()


def test_site_ships_the_catalogue_and_every_default_preview(tmp_path):
    build_site(tmp_path)
    data = tmp_path / "static" / "data"
    catalog = json.loads((data / "catalog.json").read_text(encoding="utf-8"))
    assert [d["id"] for d in catalog["designs"]] == [d["id"] for d in api.catalog()["designs"]]
    stats = json.loads((data / "previews" / "stats.json").read_text(encoding="utf-8"))
    for design in catalog["designs"]:
        binary, info = api.preview({"design": design["id"]})
        assert (data / "previews" / f"{design['id']}.bin").read_bytes() == binary
        assert stats[design["id"]] == json.loads(json.dumps(info))


def test_site_packs_the_python_package_without_the_server(tmp_path):
    build_site(tmp_path)
    with zipfile.ZipFile(tmp_path / "static" / "py" / "fcdesigner.zip") as archive:
        names = set(archive.namelist())
    assert {"fcdesigner/__init__.py", "fcdesigner/api.py", "fcdesigner/kits/led_kit_001_neck.json"} <= names
    assert "fcdesigner/server.py" not in names
    assert not any("__pycache__" in name for name in names)
