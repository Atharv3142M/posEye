"""Project manifest: what a run used and made, kept with the project and safe to share."""
from __future__ import annotations

import copy
import hashlib
import json
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import orchestrator.jobs as jobs_mod
import orchestrator.main as main_mod
from orchestrator.jobs import JobStore
from orchestrator.manifest import MANIFEST_FILE, SCHEMA, ManifestError, compare, read_project_manifest
from orchestrator.nodeodm import NodeODMError
from pipeline.errors import NotEnoughFrames

ACCEPTED = [{"name": "feature-quality", "value": "lowest"}]


class _Engine:
    fail: str | None = None

    def __call__(self, url=None):
        return self

    def info(self):
        return {"version": "3.6.2", "engine": "odm", "engineVersion": "3.6.2", "totalMemory": 1}

    def create_task(self, images_dir, options, zip_path=None, name="", extra_files=None):
        return "task-1"

    def task_info(self, uuid):
        return SimpleNamespace(raw={"options": ACCEPTED})

    def wait(self, uuid, progress=None, should_stop=None):
        if self.fail:
            raise NodeODMError(self.fail)
        return SimpleNamespace(gpu_sift_detected=False)

    def cancel_task(self, uuid):
        return True

    def download_asset(self, uuid, asset, dest):
        with zipfile.ZipFile(dest, "w") as zf:
            zf.writestr("odm_texturing/odm_textured_model_geo.obj", "v 0 0 0\n")
            zf.writestr("odm_georeferencing/odm_georeferenced_model.laz", "cloud")
            zf.writestr("entwine_pointcloud/ept-data/0-0-0-0.laz", "tile")
            zf.writestr("odm_georeferencing/proj.txt", "+proj=utm +zone=15 +datum=WGS84 +units=m +no_defs")
        return dest


@pytest.fixture
def rig(tmp_path, monkeypatch):
    engine = _Engine()

    def extract(config, progress=None, should_stop=None, record=None):
        frames = config.output_dir / "frames"
        frames.mkdir(parents=True)
        (frames / "image_000001.jpg").write_bytes(b"one")
        record["ffmpeg"] = "ffmpeg version test"
        record["video"] = {"width": 320, "height": 180, "timeBase": "1/30000"}
        record["samples"] = [
            {"index": 1, "timeS": 0.0, "outcome": "kept", "file": "image_000001.jpg"},
            {"index": 2, "timeS": 0.33, "outcome": "blurred"},
        ]
        return SimpleNamespace(frames=[1], geotagged=1, as_dict=lambda: {}, capture_start=None, capture_end=None)

    def convert(src, dest, transform_out=None):
        transform_out["offset"] = [544256.7, 5320919.9, 5]
        dest.write_bytes(b"glTF")
        return dest

    monkeypatch.setattr(jobs_mod, "NodeODMClient", engine)
    monkeypatch.setattr(jobs_mod, "extract_frames", extract)
    monkeypatch.setattr(jobs_mod, "convert_textured_model", convert)
    monkeypatch.setattr(jobs_mod, "validate_glb", lambda p: {"vertexCount": 3, "triangleCount": 1})
    monkeypatch.setattr(jobs_mod, "running_engine_image", lambda url: {"reference": "nodeodm", "digests": ["nodeodm@sha256:abc"]})
    video = tmp_path / "secret-folder" / "flight.mp4"
    video.parent.mkdir()
    video.write_bytes(b"video")
    srt = video.with_suffix(".srt")
    srt.write_bytes(b"telemetry")
    store = JobStore(tmp_path / "jobs", app_version="9.9.9")
    return SimpleNamespace(engine=engine, video=video, srt=srt, store=store, root=tmp_path / "jobs")


def _run(rig, **kw):
    job = rig.store.create(rig.video, rig.srt, "low", **kw)
    rig.store.run_job(job)
    return job


def _saved(job) -> dict:
    return json.loads((job.work_dir / MANIFEST_FILE).read_text(encoding="utf-8"))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_a_finished_run_records_inputs_settings_engine_frames_and_outputs(rig):
    job = _run(rig)
    m = _saved(job)
    assert (m["schema"], m["schemaVersion"], m["recordedBy"]) == (SCHEMA, 1, "run")
    assert m["inputs"]["video"] == {"fileName": "flight.mp4", "bytes": 5, "sha256": _sha(b"video"), "width": 320, "height": 180, "timeBase": "1/30000"}
    assert m["inputs"]["telemetry"]["sha256"] == _sha(b"telemetry")
    assert (job.work_dir / "telemetry.srt").read_bytes() == b"telemetry", "kept for the map"
    assert m["settings"]["preset"] == "low" and m["settings"]["fps"] == 3.0 and m["settings"]["minMovement"] == 0.02
    assert m["software"]["poseye"] == "9.9.9" and m["software"]["ffmpeg"] == "ffmpeg version test"
    assert m["engine"]["engineVersion"] == "3.6.2"
    assert m["engine"]["image"]["digests"] == ["nodeodm@sha256:abc"]
    assert m["engine"]["acceptedOptions"] == ACCEPTED
    assert {"name": "feature-quality", "value": "lowest"} in m["engine"]["requestedOptions"]
    assert m["frames"]["counts"] == {"kept": 1, "blurred": 1}
    assert m["frames"]["samples"][0]["sha256"] == _sha(b"one")
    outputs = {o["name"]: o for o in m["outputs"]}
    assert set(outputs) == {"all.zip", "model.glb", "model.laz"}
    assert outputs["model.laz"]["sha256"] == _sha(b"cloud")
    assert m["result"]["horizontalCrs"].startswith("+proj=utm")
    assert (m["result"]["vertices"], m["result"]["triangles"]) == (3, 1)
    assert m["status"]["stage"] == "ready" and m["status"]["error"] is None
    stages = [s["stage"] for s in m["status"]["stages"]]
    assert stages[0] == "queued" and stages[-1] == "ready" and "reconstructing" in stages


def test_the_manifest_holds_no_folders_and_no_coordinates(rig):
    rig.engine.fail = f"cannot read {rig.video} or {rig.root}"
    failed, _ = _run(rig), setattr(rig.engine, "fail", None)
    for job in (failed, _run(rig)):
        text = (job.work_dir / MANIFEST_FILE).read_text(encoding="utf-8")
        assert "secret-folder" not in text and str(rig.root) not in text
        assert "544256" not in text
    assert "flight.mp4" in _saved(failed)["status"]["error"]


def test_a_failed_selection_keeps_the_reasons(rig, monkeypatch):
    def extract(config, progress=None, should_stop=None, record=None):
        record["samples"] = [{"index": 1, "timeS": 0.0, "outcome": "blurred"}]
        raise NotEnoughFrames("Only 0 sharp, unique frames remain")

    monkeypatch.setattr(jobs_mod, "extract_frames", extract)
    m = _saved(_run(rig))
    assert m["status"]["errorCode"] == "NOT_ENOUGH_FRAMES"
    assert m["frames"]["counts"] == {"blurred": 1}
    assert m["inputs"]["video"]["sha256"] == _sha(b"video")
    assert m["outputs"] == []


def test_a_manifest_that_cannot_be_written_does_not_stop_the_run(rig, monkeypatch):
    def full(*_):
        raise OSError("disk full")

    monkeypatch.setattr(jobs_mod, "write_project_manifest", full)
    assert _run(rig).stage == "ready"


def test_an_engine_that_will_not_describe_itself_does_not_stop_the_run(rig, monkeypatch):
    def broken(*_):
        raise RuntimeError("no answer")

    monkeypatch.setattr(rig.engine, "info", broken)
    monkeypatch.setattr(rig.engine, "task_info", broken)
    job = _run(rig)
    assert job.stage == "ready"
    engine = _saved(job)["engine"]
    assert engine["engineVersion"] is None and engine["acceptedOptions"] is None
    assert engine["requestedOptions"]


def test_a_project_from_an_older_version_says_what_was_never_recorded(rig):
    job = _run(rig)
    (job.work_dir / MANIFEST_FILE).unlink()
    data = json.loads((job.work_dir / "job.json").read_text(encoding="utf-8"))
    del data["stageHistory"]
    before = json.dumps(data)
    (job.work_dir / "job.json").write_text(before, encoding="utf-8")
    store = JobStore(rig.root, app_version="10.0.0")
    m = store.save_manifest(store.get(job.id))
    assert m["recordedBy"] == "earlier version"
    assert m["software"]["poseye"] is None
    assert m["inputs"]["video"] == {"fileName": "flight.mp4", "bytes": None, "sha256": None}
    assert m["settings"]["preset"] == "low" and m["settings"]["minMovement"] is None
    assert m["status"]["stage"] == "ready"
    assert (job.work_dir / "job.json").read_text(encoding="utf-8") == before


def test_a_manifest_from_a_newer_version_is_never_overwritten(rig):
    job = _run(rig)
    path = job.work_dir / MANIFEST_FILE
    newer = json.dumps({**_saved(job), "schemaVersion": 2, "future": True})
    path.write_text(newer, encoding="utf-8")
    with pytest.raises(ManifestError, match="newer"):
        rig.store.save_manifest(job)
    assert path.read_text(encoding="utf-8") == newer


@pytest.mark.parametrize("content", ["{", "[]", '{"schema": "other"}', '{"schema": "poseye.project-manifest", "schemaVersion": "x"}'])
def test_a_damaged_manifest_is_reported_and_left_alone(rig, content):
    job = _run(rig)
    path = job.work_dir / MANIFEST_FILE
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ManifestError):
        rig.store.save_manifest(job)
    assert path.read_text(encoding="utf-8") == content


def test_unknown_fields_survive_an_update(rig):
    job = _run(rig)
    (job.work_dir / MANIFEST_FILE).write_text(json.dumps({**_saved(job), "note": "kept"}), encoding="utf-8")
    assert rig.store.save_manifest(job)["note"] == "kept"


def test_stage_history_survives_a_restart(rig):
    job = _run(rig)
    reloaded = JobStore(rig.root).get(job.id)
    assert reloaded.stage_history == job.stage_history and len(job.stage_history) > 5


def test_a_run_cut_off_by_a_crash_is_shown_as_interrupted(rig):
    job = _run(rig)
    data = json.loads((job.work_dir / "job.json").read_text(encoding="utf-8")) | {"stage": "reconstructing"}
    (job.work_dir / "job.json").write_text(json.dumps(data), encoding="utf-8")
    (job.work_dir / "model.glb").unlink()
    store = JobStore(rig.root)
    m = store.save_manifest(store.get(job.id))
    assert m["status"]["stage"] == "interrupted" and m["status"]["stages"][-1]["stage"] == "interrupted"
    assert m["inputs"]["video"]["sha256"] == _sha(b"video")


# --- compare -----------------------------------------------------------------

def test_compare_ignores_names_and_times_but_reports_real_differences(rig):
    a = _saved(_run(rig))
    b = copy.deepcopy(a)
    b["projectId"], b["inputs"]["video"]["fileName"], b["status"]["stages"] = "x", "renamed.mp4", []
    same = compare(a, b)
    assert same["same"] == {"inputs": True, "settings": True, "software": True, "engine": True, "frames": True, "outputs": True}
    assert same["differences"] == []

    b["settings"]["fps"] = 2.0
    b["frames"]["samples"][0]["sha256"] = "0" * 64
    b["outputs"][0]["sha256"] = "0" * 64
    found = compare(a, b)
    assert found["same"] == {"inputs": True, "settings": False, "software": True, "engine": True, "frames": False, "outputs": False}
    assert {"field": "settings.fps", "a": 3.0, "b": 2.0} in found["differences"]
    assert [d["field"] for d in found["differences"]] == ["settings.fps", "frames.kept", "outputs.model.glb"]


def test_compare_says_unknown_when_one_side_never_recorded_it(rig):
    job = _run(rig)
    a = _saved(job)
    (job.work_dir / MANIFEST_FILE).unlink()
    old = rig.store.save_manifest(job)
    same = compare(old, a)["same"]
    assert same["inputs"] is None and same["frames"] is None and same["engine"] is None and same["outputs"] is None


# --- API ---------------------------------------------------------------------

@pytest.fixture
def client(rig, monkeypatch):
    monkeypatch.setattr(main_mod, "store", rig.store)
    monkeypatch.setattr(main_mod, "MIN_FREE_BYTES", 0)
    return TestClient(main_mod.app)


def _wait(store, job_id):
    for t in threading.enumerate():
        if t.name == f"poseye-worker-{job_id}":
            t.join(10)
    return store.get(job_id)


def test_reproduce_runs_the_same_inputs_and_settings_and_can_be_compared(rig, client):
    first = _run(rig, fps=2.0, blur_threshold=12.0, name="Dam")
    out = client.post(f"/jobs/{first.id}/reproduce")
    assert out.status_code == 200, out.text
    second = _wait(rig.store, out.json()["id"])
    assert out.json()["reproduces"] == first.id
    assert (second.stage, second.fps, second.blur_threshold, second.preset) == ("ready", 2.0, 12.0, "low")
    assert _saved(second)["reproduces"] == first.id
    result = client.get(f"/jobs/{second.id}/compare/{first.id}").json()
    assert result["same"]["inputs"] and result["same"]["settings"] and result["same"]["frames"]
    assert JobStore(rig.root).get(second.id).reproduces["projectId"] == first.id


@pytest.mark.parametrize("which,word", [("video", "video"), ("srt", "telemetry")])
def test_reproduce_stops_when_an_input_is_no_longer_the_same_file(rig, client, which, word):
    first = _run(rig)
    getattr(rig, which).write_bytes(b"another flight")
    second = _wait(rig.store, client.post(f"/jobs/{first.id}/reproduce").json()["id"])
    assert (second.stage, second.error_code) == ("error", "INPUT_CHANGED")
    assert word in second.error
    assert second.frame_count == 0


def test_ground_control_is_named_by_hash_without_its_coordinates(rig):
    job = _run(rig)
    plain = _saved(job)
    job.gcp = {"status": "submitted", "sha256": "f" * 64, "crsHeader": "EPSG:32615", "pointCount": 3, "observationCount": 9, "sourcePath": str(rig.video)}
    m = rig.store.save_manifest(job)
    assert m["groundControl"] == {"sha256": "f" * 64, "crsHeader": "EPSG:32615", "pointCount": 3, "observationCount": 9}
    assert {"field": "inputs.groundControl", "a": "none", "b": "f" * 64} in compare(plain, m)["differences"]


def test_reproduce_needs_the_original_video(rig, client):
    first = _run(rig)
    rig.video.unlink()
    assert client.post(f"/jobs/{first.id}/reproduce").status_code == 400
    assert client.post("/jobs/nope/reproduce").status_code == 404


def test_manifest_export_and_its_failure(rig, client):
    job = _run(rig)
    res = client.get(f"/jobs/{job.id}/assets/manifest.json")
    assert res.status_code == 200 and res.json()["projectId"] == job.id
    (job.work_dir / MANIFEST_FILE).write_text("{", encoding="utf-8")
    assert client.get(f"/jobs/{job.id}/assets/manifest.json").status_code == 409
    assert client.get(f"/jobs/{job.id}/compare/{job.id}").status_code == 409


def test_reading_a_missing_manifest(tmp_path):
    assert read_project_manifest(tmp_path / MANIFEST_FILE) is None
