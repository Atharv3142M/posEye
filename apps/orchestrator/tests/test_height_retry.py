"""Retry with gps-accuracy 1 when the camera heights warn: the option, the endpoint and the manifest record."""
from pathlib import Path

from fastapi.testclient import TestClient

import orchestrator.cameras as cameras
import orchestrator.main as main_module
from orchestrator.jobs import JobStore
from orchestrator.main import app, store


def _video(tmp_path: Path) -> Path:
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x" * 16)
    return video


def test_gps_accuracy_option_only_when_retrying(tmp_path: Path):
    job = store.create(_video(tmp_path))
    assert not any(o["name"] == "gps-accuracy" for o in JobStore._engine_options(job))
    job.gps_accuracy = 1.0
    options = JobStore._engine_options(job)
    assert {"name": "gps-accuracy", "value": "1"} in options


def test_retry_refused_until_finished_and_only_when_heights_warn(tmp_path: Path, monkeypatch):
    client = TestClient(app)
    job = store.create(_video(tmp_path))
    job.stage = "reconstructing"
    assert client.post(f"/jobs/{job.id}/retry-heights").status_code == 409

    job.stage = "ready"
    monkeypatch.setattr(main_module, "height_agreement", lambda work_dir: {"status": "ok", "count": 30})
    res = client.post(f"/jobs/{job.id}/retry-heights")
    assert res.status_code == 409
    assert "nothing to retry" in res.json()["detail"]


def test_retry_starts_linked_job_with_gps_accuracy(tmp_path: Path, monkeypatch):
    client = TestClient(app)
    parent = store.create(_video(tmp_path))
    parent.stage = "ready"
    monkeypatch.setattr(main_module, "height_agreement", lambda work_dir: {"status": "warn", "count": 30, "spreadM": 1.8})
    monkeypatch.setattr(store, "run_job", lambda job: None)  # no engine in this test
    res = client.post(f"/jobs/{parent.id}/retry-heights")
    assert res.status_code == 200, res.text
    child = store.get(res.json()["id"])
    assert child is not None and child.id != parent.id
    assert child.gps_accuracy == 1.0
    assert child.height_retry_of == parent.id
    assert parent.gps_accuracy is None  # the original project is not changed
    # a retry cannot itself be retried
    child.stage = "ready"
    assert client.post(f"/jobs/{child.id}/retry-heights").status_code == 409


def test_retry_record_compares_both_height_checks(tmp_path: Path, monkeypatch):
    parent = store.create(_video(tmp_path))
    child = store.create(_video(tmp_path), gps_accuracy=1.0, height_retry_of=parent.id)
    parent.stage = child.stage = "ready"

    def fake(work_dir):
        if work_dir == parent.work_dir:
            return {"status": "warn", "count": 28, "medianM": -0.1, "spreadM": 1.87, "thresholdM": 0.5}
        return {"status": "ok", "count": 28, "medianM": 0.0, "spreadM": 0.13, "thresholdM": 0.5}

    monkeypatch.setattr(cameras, "height_agreement", fake)
    record = store._height_retry_record(child)
    assert record["retryOf"] == parent.id
    assert record["setting"] == "gps-accuracy 1"
    assert record["firstRun"]["status"] == "warn" and record["firstRun"]["spreadM"] == 1.87
    assert record["retry"]["status"] == "ok" and record["retry"]["spreadM"] == 0.13
    assert record["outcome"] == "passed"
    assert "does not prove" in record["guidance"]
    assert store._height_retry_record(parent) is None


def test_retry_still_warning_is_reported(tmp_path: Path, monkeypatch):
    parent = store.create(_video(tmp_path))
    child = store.create(_video(tmp_path), gps_accuracy=1.0, height_retry_of=parent.id)
    monkeypatch.setattr(cameras, "height_agreement", lambda work_dir: {"status": "warn", "spreadM": 1.2})
    assert store._height_retry_record(child)["outcome"] == "still-warns"


def test_job_offers_retry_only_when_heights_warn(tmp_path: Path, monkeypatch):
    client = TestClient(app)
    job = store.create(_video(tmp_path))
    job.stage = "ready"
    monkeypatch.setattr(main_module, "height_agreement", lambda work_dir: {"status": "warn", "spreadM": 1.8})
    assert client.get(f"/jobs/{job.id}").json()["heightRetryAvailable"] is True
    monkeypatch.setattr(main_module, "height_agreement", lambda work_dir: {"status": "ok", "spreadM": 0.1})
    assert client.get(f"/jobs/{job.id}").json()["heightRetryAvailable"] is False
    job.stage = "reconstructing"
    monkeypatch.setattr(main_module, "height_agreement", lambda work_dir: {"status": "warn", "spreadM": 1.8})
    assert client.get(f"/jobs/{job.id}").json()["heightRetryAvailable"] is False


def test_second_retry_refused_while_one_is_active(tmp_path: Path, monkeypatch):
    client = TestClient(app)
    parent = store.create(_video(tmp_path))
    parent.stage = "ready"
    monkeypatch.setattr(main_module, "height_agreement", lambda work_dir: {"status": "warn", "spreadM": 1.8})
    monkeypatch.setattr(store, "run_job", lambda job: None)
    first = client.post(f"/jobs/{parent.id}/retry-heights")
    assert first.status_code == 200
    second = client.post(f"/jobs/{parent.id}/retry-heights")
    assert second.status_code == 409
    assert "already exists" in second.json()["detail"]
    child = store.get(first.json()["id"])
    child.stage = "cancelled"
    third = client.post(f"/jobs/{parent.id}/retry-heights")
    assert third.status_code == 200  # a cancelled retry does not block a new one
