"""The shared record from the API: the person chooses what to keep, and anything not chosen is removed."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from orchestrator import main as main_mod
from orchestrator.main import app
from orchestrator.manifest import MANIFEST_FILE, SCHEMA


def _job(tmp_path: Path, stage: str = "ready"):
    from types import SimpleNamespace

    work = tmp_path / "job"
    work.mkdir()
    (work / MANIFEST_FILE).write_text(json.dumps({"schema": SCHEMA, "schemaVersion": 1, "name": "Field 9",
                                                  "result": {"horizontalCrs": "EPSG:32652"}, "outputs": []}), encoding="utf-8")
    job = SimpleNamespace(id="j1", name="Field 9", stage=stage, work_dir=work)
    return job


def _manifest_of(job) -> dict:
    return json.loads((job.work_dir / MANIFEST_FILE).read_text(encoding="utf-8"))


def test_the_preview_removes_everything_unless_kept(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(main_mod.store, "get", lambda _id: job)
    monkeypatch.setattr(main_mod, "_manifest", lambda j: _manifest_of(j))
    client = TestClient(app)
    everything = client.get("/jobs/j1/record/preview").json()
    assert everything["kept"] == [] and "result.horizontalCrs" in everything["removedPaths"]
    kept = client.get("/jobs/j1/record/preview", params={"keep": "place"}).json()
    assert kept["kept"] == ["place"] and "result.horizontalCrs" not in kept["removedPaths"]


def test_an_unknown_detail_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod.store, "get", lambda _id: _job(tmp_path))
    assert TestClient(app).get("/jobs/j1/record/preview", params={"keep": "coordinates"}).status_code == 400


def test_the_zip_is_written_with_the_chosen_details_kept(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(main_mod.store, "get", lambda _id: job)
    res = TestClient(app).get("/jobs/j1/assets/record-keep-place.zip")
    assert res.status_code == 200 and res.headers["content-type"] == "application/zip"
    import io
    with zipfile.ZipFile(io.BytesIO(res.content)) as z:
        manifest = json.loads(z.read("manifest.json"))
    assert manifest["result"]["horizontalCrs"] == "EPSG:32652"
    assert "Field 9" not in json.dumps(manifest)  # names were not chosen, so they are gone


def test_the_default_zip_keeps_nothing(tmp_path, monkeypatch):
    job = _job(tmp_path)
    monkeypatch.setattr(main_mod.store, "get", lambda _id: job)
    res = TestClient(app).get("/jobs/j1/assets/record.zip")
    import io
    with zipfile.ZipFile(io.BytesIO(res.content)) as z:
        manifest = json.loads(z.read("manifest.json"))
    assert "horizontalCrs" not in json.dumps(manifest["result"])


def test_a_project_still_running_does_not_share_its_record(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod.store, "get", lambda _id: _job(tmp_path, stage="engine"))
    assert TestClient(app).get("/jobs/j1/assets/record.zip").status_code == 409
