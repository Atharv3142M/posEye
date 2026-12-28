"""Frame overrides: a kept frame can be left out of the next run, with a reason. The frame record never changes."""
from __future__ import annotations

import copy
import shutil
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import orchestrator.main as main_mod
from orchestrator.jobs import JobStore
from orchestrator.overrides import (MAX_REASON, OverrideError, clear_override, engine_frames, set_override, stale_outputs)

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)


def _manifest() -> dict:
    samples = [
        {"index": 1, "timeS": 0.0, "outcome": "kept", "file": "image_000001.jpg", "sharpness": 900.0},
        {"index": 2, "timeS": 1.0, "outcome": "kept", "file": "image_000002.jpg", "sharpness": 800.0},
        {"index": 3, "timeS": 2.0, "outcome": "blurred", "sharpness": 10.0},
        {"index": 4, "timeS": 3.0, "outcome": "kept", "file": "image_000003.jpg", "sharpness": 700.0},
    ]
    return {"frames": {"counts": {}, "samples": samples}, "outputs": [{"name": "model.glb", "sha256": "ab"}]}


def test_leaving_a_kept_frame_out_takes_it_from_the_engine_input_and_not_from_the_record():
    manifest = _manifest()
    before = copy.deepcopy(manifest["frames"])
    manifest["overrides"] = set_override(manifest, 2, "motion blur at the turn", now=NOW)
    assert [s["index"] for s in engine_frames(manifest)] == [1, 4]
    assert manifest["frames"] == before, "the frame record is never changed"
    assert manifest["overrides"] == [{"index": 2, "action": "exclude", "reason": "motion blur at the turn", "at": "2026-12-28T12:00:00+00:00"}]


def test_the_same_frame_is_replaced_not_repeated_and_clearing_brings_it_back():
    manifest = _manifest()
    manifest["overrides"] = set_override(manifest, 2, "first reason", now=NOW)
    manifest["overrides"] = set_override(manifest, 2, "second reason", now=NOW)
    assert [o["reason"] for o in manifest["overrides"]] == ["second reason"]
    manifest["overrides"] = clear_override(manifest, 2)
    assert [s["index"] for s in engine_frames(manifest)] == [1, 2, 4]
    with pytest.raises(OverrideError):
        clear_override(manifest, 2)


@pytest.mark.parametrize("index, reason, message", [
    (3, "dropped by the filter", "was dropped by the frame filter"),
    (99, "no such frame", "no frame 99"),
    (1, "   ", "Say why"),
    (1, "x" * (MAX_REASON + 1), "longer than"),
])
def test_a_frame_that_cannot_be_left_out_is_refused_with_the_reason(index, reason, message):
    with pytest.raises(OverrideError, match=message):
        set_override(_manifest(), index, reason)


def test_a_dropped_frame_cannot_be_put_back_because_its_picture_is_gone():
    manifest = _manifest()
    with pytest.raises(OverrideError):
        set_override(manifest, 3, "it was sharp", now=NOW)
    assert "include" not in {o.get("action") for o in (manifest.get("overrides") or [])}


def test_outputs_are_out_of_date_until_they_are_made_with_the_same_overrides():
    manifest = _manifest()
    assert stale_outputs(manifest) is None, "a run with no overrides is current"
    manifest["overrides"] = set_override(manifest, 2, "blur", now=NOW)
    stale = stale_outputs(manifest)
    assert stale and stale["added"] == [2] and stale["removed"] == []
    manifest["overridesAtRun"] = copy.deepcopy(manifest["overrides"])
    assert stale_outputs(manifest) is None, "processed again with the override: current"
    manifest["overrides"] = clear_override(manifest, 2)
    assert stale_outputs(manifest)["removed"] == [2]


def test_the_service_records_overrides_only_while_a_project_is_not_running(tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    saved = _manifest()

    def save(job, **sections):  # keeps what the run wrote, and takes the sections the service passes
        saved.update(sections)
        return saved

    monkeypatch.setattr(store, "save_manifest", save)
    client = TestClient(main_mod.app)
    job = store.create(tmp_path_factory.mktemp("footage") / "flight.mp4")
    url = f"/jobs/{job.id}/overrides"
    monkeypatch.setattr(store, "is_worker_running", lambda job_id: True)
    assert client.get(url).status_code == 409
    assert client.post(url, json={"index": 2, "reason": "blur"}).status_code == 409
    monkeypatch.setattr(store, "is_worker_running", lambda job_id: False)
    job.stage = "cancelled"  # a stopped project can take overrides for its next run
    assert client.post(url, json={"index": 2, "reason": "blur"}).status_code == 200
    body = client.post(url, json={"index": 2, "reason": "blur"}).json()
    assert body["overrides"][0]["index"] == 2 and body["staleOutputs"]["added"] == [2]
    assert body["minFrames"] == 8 and "pendingChanges" in body
    refused = client.post(url, json={"index": 3, "reason": "sharp"})
    assert refused.status_code == 409 and "frame filter" in refused.json()["detail"]
    assert client.delete(f"{url}/2").status_code == 200
    assert client.delete(f"{url}/2").status_code == 409


def test_pending_changes_count_frames_that_differ_from_the_last_run():
    from orchestrator.overrides import pending_changes

    manifest = _manifest()
    manifest["overrides"] = [{"index": 2, "action": "include", "reason": "a"}, {"index": 5, "action": "exclude", "reason": "b"}]
    manifest["overridesAtRun"] = [{"index": 5, "action": "exclude", "reason": "b"}, {"index": 7, "action": "exclude", "reason": "c"}]
    # 2 is new, 7 was cleared since the run, 5 is the same as the run
    assert pending_changes(manifest) == 2
    manifest["overridesAtRun"] = manifest["overrides"]
    assert pending_changes(manifest) == 0
