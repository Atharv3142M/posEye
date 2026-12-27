"""A project saved by v1.0.0 must still open, list and show its model in this version."""
import json
from pathlib import Path

import pytest
import trimesh
from fastapi.testclient import TestClient

import orchestrator.main as main_mod
from orchestrator.jobs import JobStore

JOB_ID = "job_v100_done"


def _v100_job_json(work_dir: Path) -> dict:
    """The fields v1.0.0 wrote in JobStore.persist for a finished project."""
    return {
        "id": JOB_ID,
        "name": "Castle flight",
        "description": "",
        "videoPath": str(work_dir / "flight.mp4"),
        "srtPath": None,
        "preset": "medium",
        "generateMasks": False,
        "stage": "ready",
        "percent": 100.0,
        "message": "Model ready",
        "error": None,
        "errorCode": None,
        "geotagged": True,
        "frameCount": 120,
        "isGeoreferenced": False,
        "georeferencing": None,
        "modelStats": {"vertices": 8, "triangles": 12},
        "captureStart": None,
        "captureEnd": None,
        "accuracy": None,
        "provenance": None,
        "pauseForGcp": False,
        "gcp": None,
        "nodeodmUuid": "task-1",
        "nodeodmUrl": "http://localhost:3000",
        "createdAt": "2026-12-20T10:00:00+00:00",
        "updatedAt": "2026-12-20T10:30:00+00:00",
        "extract": None,
        "fps": 3,
        "blurThreshold": None,
        "durationS": 60.0,
        "durationSeconds": 60.0,
        "startedAt": "2026-12-20T10:01:00+00:00",
        "completedAt": "2026-12-20T10:30:00+00:00",
        "failedAt": None,
        "cancelledAt": None,
        "hasModel": True,
        "assets": {"glb": True, "laz": False, "orthophoto": False, "dsm": False, "dtm": False, "report": False},
    }


@pytest.fixture()
def v100_root(tmp_path: Path) -> Path:
    root = tmp_path / "jobs"
    work = root / JOB_ID
    work.mkdir(parents=True)
    trimesh.creation.box().export(work / "model.glb")
    (work / "job.json").write_text(json.dumps(_v100_job_json(work), indent=2), encoding="utf-8")
    return root


def test_a_v100_finished_project_loads_as_done_with_its_model(v100_root: Path):
    store = JobStore(v100_root, app_version="1.1.0-beta.1")
    job = store.get(JOB_ID)
    assert job is not None
    assert job.stage == "ready"
    assert job.name == "Castle flight"
    assert job.percent == 100.0
    assert job.glb_path is not None and job.glb_path.is_file()


def test_a_v100_project_is_listed_and_served_by_the_api(v100_root: Path, monkeypatch):
    store = JobStore(v100_root, app_version="1.1.0-beta.1")
    monkeypatch.setattr(main_mod, "store", store)
    client = TestClient(main_mod.app)

    listed = client.get("/jobs")
    assert listed.status_code == 200
    assert JOB_ID in [j["id"] for j in listed.json()]

    one = client.get(f"/jobs/{JOB_ID}")
    assert one.status_code == 200
    body = one.json()
    assert body["stage"] == "ready"
    assert body["name"] == "Castle flight"

    glb = client.get(f"/jobs/{JOB_ID}/assets/model.glb")
    assert glb.status_code == 200
    assert glb.content[:4] == b"glTF"


def test_a_v100_project_manifest_says_it_was_recorded_by_an_earlier_version(v100_root: Path):
    store = JobStore(v100_root, app_version="1.1.0-beta.1")
    job = store.get(JOB_ID)
    manifest = store.save_manifest(job)
    assert manifest["recordedBy"] == "earlier version"
    assert manifest["status"]["stage"] == "ready"
