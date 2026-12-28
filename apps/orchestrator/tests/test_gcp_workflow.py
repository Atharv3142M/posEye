"""P1b: opt-in pause after frame preparation, external gcp_list.txt validation, single submission, resume."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from orchestrator import jobs as jobs_mod
from orchestrator.gcp import MANIFEST_NAME, load_manifest, validate_gcp_file, write_frame_manifest
from orchestrator.jobs import GcpSubmissionConflict, JobStore
from orchestrator.main import app
from orchestrator.nodeodm import NodeODMClient

FIXTURE_GEOJSON = Path(__file__).parent / "fixtures" / "odm_3.6.2" / "ground_control_points.geojson"
W, H = 64, 48
GOOD_GCP = (
    "EPSG:32615\n"
    "544256.7 5320919.9 5 10 12 image_000001.jpg gcp1\n"
    "544256.7 5320919.9 5 20 22 image_000002.jpg gcp1\n"
    "544256.7 5320919.9 5 30 32 image_000003.jpg gcp1\n"
    "544300.0 5320950.0 6 11 13 image_000001.jpg gcp2\n"
    "544300.0 5320950.0 6 21 23 image_000002.jpg gcp2\n"
    "544300.0 5320950.0 6 31 33 image_000003.jpg gcp2\n"
    "544350.0 5320990.0 7 12 14 image_000002.jpg gcp3\n"
    "544350.0 5320990.0 7 22 24 image_000003.jpg gcp3\n"
    "544350.0 5320990.0 7 32 34 image_000004.jpg gcp3\n"
)


def _make_frames(frames_dir: Path, n: int = 4, mask: bool = True) -> list[Path]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(1, n + 1):
        p = frames_dir / f"image_{i:06d}.jpg"
        Image.new("RGB", (W, H), (i * 20, 0, 0)).save(p)
        out.append(p)
    if mask:
        Image.new("L", (W, H), 255).save(frames_dir / "image_000001_mask.jpg")
    return out


class _FakeExtract:
    def __init__(self):
        self.calls = 0

    def __call__(self, config, progress=None, should_stop=None, record=None):
        self.calls += 1
        frames = _make_frames(config.output_dir / "frames")
        stats = {"retainedFrames": len(frames), "duration": 10.0, "telemetryStart": "2026-05-10T12:00:00+00:00"}
        return SimpleNamespace(frames=frames, geotagged=len(frames), as_dict=lambda: stats,
                               capture_start="2026-05-10T12:00:00+00:00", capture_end="2026-05-10T12:00:10+00:00")


class _FakeNodeODM:
    calls: list[dict] = []
    geojson: str | None = None

    def __init__(self, url=None, timeout=None):  # timeout: the real client takes it too
        pass

    def create_task(self, images_dir, options, zip_path=None, name="", extra_files=None):
        extras = list(extra_files or [])
        _FakeNodeODM.calls.append({
            "images": sorted(p.name for p in images_dir.iterdir()),
            "extras": [(p.name, p.read_text(encoding="utf-8")) for p in extras],
        })
        return f"task-{len(_FakeNodeODM.calls)}"

    def wait(self, uuid, progress=None, should_stop=None):
        return SimpleNamespace(gpu_sift_detected=False)

    def cancel_task(self, uuid):
        return True

    def download_asset(self, uuid, asset, dest):
        with zipfile.ZipFile(dest, "w") as zf:
            zf.writestr("odm_georeferencing/proj.txt", "+proj=utm +zone=15 +datum=WGS84 +units=m +no_defs")
            zf.writestr("odm_georeferencing/coords.txt", "WGS84 UTM 15N\n544000 5320000\n")
            zf.writestr("odm_texturing/odm_textured_model_geo.obj", "v 0 0 0\n")
            if _FakeNodeODM.geojson is not None:
                zf.writestr("odm_georeferencing/ground_control_points.geojson", _FakeNodeODM.geojson)
        return dest


@pytest.fixture
def env(tmp_path, monkeypatch):
    extract = _FakeExtract()
    _FakeNodeODM.calls = []
    _FakeNodeODM.geojson = FIXTURE_GEOJSON.read_text(encoding="utf-8")
    monkeypatch.setattr(jobs_mod, "extract_frames", extract)
    monkeypatch.setattr(jobs_mod, "NodeODMClient", _FakeNodeODM)

    def fake_convert(src, dest, transform_out=None):
        dest.write_bytes(b"glTF")
        return dest

    monkeypatch.setattr(jobs_mod, "convert_textured_model", fake_convert)
    monkeypatch.setattr(jobs_mod, "validate_glb", lambda p: {"vertices": 1})
    gcp_file = tmp_path / "gcp_list.txt"
    gcp_file.write_text(GOOD_GCP, encoding="utf-8")
    return SimpleNamespace(root=tmp_path / "jobs", extract=extract, gcp=gcp_file, tmp=tmp_path)


def _paused_job(env):
    store = JobStore(env.root)
    job = store.create(env.tmp / "video.mp4", pause_for_gcp=True)
    store.run_job(job)
    return store, job


# --- validator -------------------------------------------------------------

def _manifest(tmp_path: Path) -> dict:
    frames = tmp_path / "frames"
    _make_frames(frames)
    return write_frame_manifest(frames, tmp_path / MANIFEST_NAME)


def test_manifest_records_frames_and_masks(tmp_path):
    m = _manifest(tmp_path)
    roles = {f["name"]: f["role"] for f in m["files"]}
    assert roles["image_000001_mask.jpg"] == "mask"
    assert roles["image_000001.jpg"] == "frame"
    assert all(f["width"] == W and f["height"] == H and len(f["sha256"]) == 64 for f in m["files"])
    assert load_manifest(tmp_path / MANIFEST_NAME) == m


def test_valid_gcp_file_summary_is_control_only(tmp_path):
    p = tmp_path / "gcp.txt"
    p.write_text("\ufeff" + GOOD_GCP.replace("\n", "\r\n") + "# comment\n\n", encoding="utf-8")
    v = validate_gcp_file(p, _manifest(tmp_path))
    assert v.ok, v.errors
    assert v.summary["crsHeader"] == "EPSG:32615"
    assert v.summary["pointCount"] == 3
    assert v.summary["observationCount"] == 9
    assert v.summary["framesReferenced"] == 4
    assert v.summary["pointRole"] == "control"
    assert v.warnings == []


@pytest.mark.parametrize("header", ["WGS84 UTM 15N", "+proj=utm +zone=15 +datum=WGS84 +units=m +no_defs", "epsg:4326"])
def test_engine_header_forms_accepted(tmp_path, header):
    p = tmp_path / "gcp.txt"
    p.write_text(GOOD_GCP.replace("EPSG:32615", header), encoding="utf-8")
    assert validate_gcp_file(p, _manifest(tmp_path)).ok


@pytest.mark.parametrize("body, expected", [
    ("NAD83 something\n1 2 3 4 5 image_000001.jpg\n", "unsupported coordinate system header"),
    ("EPSG:32615\n1 2 3 4 5 frame_9.jpg\n", "not one of this job's staged frames"),
    ("EPSG:32615\n1 2 3 4 5 IMAGE_000001.JPG\n", "case-sensitive"),
    ("EPSG:32615\n1 2 3 4 5 image_000001_mask.jpg\n", "is a mask"),
    ("EPSG:32615\n1 2 3 65 5 image_000001.jpg\n", "outside image_000001.jpg (64x48)"),
    ("EPSG:32615\n1 2 3 -1 5 image_000001.jpg\n", "outside"),
    ("EPSG:32615\n1 2 x 4 5 image_000001.jpg\n", "must be numbers"),
    ("EPSG:32615\n1 2 nan 4 5 image_000001.jpg\n", "finite"),
    ("EPSG:32615\n1 2 3 4 image_000001.jpg\n", "needs 'geo_x"),
    ("EPSG:32615\n# only comments\n", "no observation lines"),
    ("", "empty"),
    ("EPSG:32615\n1 2 3 4 5 image_000001.jpg a\n1 2 3 4 5 image_000002.jpg b\n", "same coordinates"),
    ("EPSG:32615\n1 2 3 4 5 image_000001.jpg a\n7 8 9 4 5 image_000002.jpg a\n", "used with 2 different coordinates"),
])
def test_invalid_gcp_files_rejected(tmp_path, body, expected):
    p = tmp_path / "gcp.txt"
    p.write_text(body, encoding="utf-8")
    v = validate_gcp_file(p, _manifest(tmp_path))
    assert not v.ok
    assert any(expected in e for e in v.errors), v.errors


def test_engine_soft_limits_are_warnings(tmp_path):
    p = tmp_path / "gcp.txt"
    p.write_text("EPSG:32615\n1 2 3 4 5 image_000001.jpg a\n", encoding="utf-8")
    v = validate_gcp_file(p, _manifest(tmp_path))
    assert v.ok
    assert any("at least 3" in w for w in v.warnings)
    assert any("distinct GCP" in w for w in v.warnings)


# --- job workflow ----------------------------------------------------------

def test_automatic_path_unchanged(env):
    store = JobStore(env.root)
    job = store.create(env.tmp / "video.mp4")
    _FakeNodeODM.geojson = None
    store.run_job(job)
    assert job.stage == "ready", job.message
    assert env.extract.calls == 1
    assert len(_FakeNodeODM.calls) == 1 and _FakeNodeODM.calls[0]["extras"] == []
    assert "awaiting_gcp" not in [e.stage for e in job.events]
    assert job.gcp == {} and job.pause_for_gcp is False
    assert job.georeferencing["metricScaleStatus"] == "approximate_consumer_gps"


def test_pause_persist_relaunch_submit_resume(env):
    store, job = _paused_job(env)
    assert job.stage == "awaiting_gcp"
    assert _FakeNodeODM.calls == []
    assert (job.work_dir / "extract" / MANIFEST_NAME).is_file()
    assert job.gcp["status"] == "awaiting"

    # Relaunch keeps the paused job waiting instead of marking it interrupted.
    store = JobStore(env.root)
    job = store.get(job.id)
    assert job.stage == "awaiting_gcp" and job.pause_for_gcp
    assert job.extract_stats["retainedFrames"] == 4

    # Invalid file: rejected, job keeps waiting, rejection persisted.
    bad = env.tmp / "bad.txt"
    bad.write_text("EPSG:32615\n1 2 3 4 5 nope.jpg\n", encoding="utf-8")
    v = store.submit_gcp(job, bad)
    assert not v.ok and job.stage == "awaiting_gcp"
    assert JobStore(env.root).get(job.id).gcp["lastRejection"]["errors"]

    v = store.submit_gcp(job, env.gcp)
    assert v.ok and job.stage == "uploading"
    with pytest.raises(GcpSubmissionConflict):
        store.submit_gcp(job, env.gcp)

    store.resume_with_gcp(job)
    assert job.stage == "ready", job.message
    assert env.extract.calls == 1  # resumed without re-extracting
    assert len(_FakeNodeODM.calls) == 1
    call = _FakeNodeODM.calls[0]
    assert call["extras"] == [("gcp_list.txt", GOOD_GCP)]
    assert "image_000001_mask.jpg" in call["images"]

    # Direct regression check: GCP control output sets gcp_control and never claims checkpoint validation.
    assert job.georeferencing["metricScaleStatus"] == "gcp_control"
    assert job.georeferencing["checkpointValidationStatus"] == "unvalidated"
    assert job.accuracy["accuracyKind"] == "control_residuals"
    assert job.accuracy["checkpointValidation"] == "unavailable"
    assert job.gcp["status"] == "submitted" and job.gcp["engineResiduals"] == "found"
    assert job.gcp["pointRole"] == "control" and job.gcp["checkpointCount"] == 0
    assert "lastRejection" not in job.gcp

    # A finished job cannot be submitted again.
    with pytest.raises(GcpSubmissionConflict):
        store.submit_gcp(job, env.gcp)
    saved = json.loads((job.work_dir / "job.json").read_text(encoding="utf-8"))
    assert saved["gcp"]["sha256"] == job.gcp["sha256"] and saved["pauseForGcp"] is True


def test_submitted_gcp_without_engine_residuals_is_flagged(env):
    store, job = _paused_job(env)
    _FakeNodeODM.geojson = None
    assert store.submit_gcp(job, env.gcp).ok
    store.resume_with_gcp(job)
    assert job.stage == "ready"
    assert job.gcp["engineResiduals"] == "missing"
    assert job.georeferencing["metricScaleStatus"] != "gcp_control"


def test_frames_changed_after_pause_are_rejected(env):
    store, job = _paused_job(env)
    frame = job.work_dir / "extract" / "frames" / "image_000002.jpg"
    data = bytearray(frame.read_bytes())
    data[-3] ^= 0xFF  # same size, different content
    frame.write_bytes(bytes(data))
    v = store.submit_gcp(job, env.gcp)
    assert not v.ok and "changed since extraction" in v.errors[0]
    assert job.stage == "awaiting_gcp"


def test_relaunch_with_missing_frames_marks_interrupted(env):
    _, job = _paused_job(env)
    (job.work_dir / "extract" / "frames" / "image_000003.jpg").unlink()
    reloaded = JobStore(env.root).get(job.id)
    assert reloaded.stage == "interrupted" and reloaded.error_code == "INTERRUPTED"


def test_cancel_while_awaiting_then_submit_conflicts(env):
    store, job = _paused_job(env)
    store.cancel(job)
    assert job.stage == "cancelled"
    with pytest.raises(GcpSubmissionConflict):
        store.submit_gcp(job, env.gcp)
    assert _FakeNodeODM.calls == []


def test_cancel_after_claim_before_upload(env):
    store, job = _paused_job(env)
    assert store.submit_gcp(job, env.gcp).ok
    job.canceled = True
    store.resume_with_gcp(job)
    assert job.stage == "cancelled" and _FakeNodeODM.calls == []


def test_non_txt_rejected_before_copy(env):
    store, job = _paused_job(env)
    v = store.submit_gcp(job, env.tmp / "gcp.csv")
    assert not v.ok and job.stage == "awaiting_gcp"
    assert not (job.work_dir / "gcp_list.txt").exists()


# --- API -------------------------------------------------------------------

def test_api_frames_and_gcp_endpoints(env, monkeypatch):
    store, job = _paused_job(env)
    monkeypatch.setattr("orchestrator.main.store", store)
    client = TestClient(app)

    frames = client.get(f"/jobs/{job.id}/frames").json()
    assert [f["name"] for f in frames["frames"]] == [f"image_{i:06d}.jpg" for i in range(1, 5)]

    bad = env.tmp / "bad.txt"
    bad.write_text("EPSG:32615\n1 2 3 4 5 nope.jpg\n", encoding="utf-8")
    res = client.post(f"/jobs/{job.id}/gcp", json={"gcpPath": str(bad)})
    assert res.status_code == 400
    assert res.json()["detail"]["errors"]

    started = []
    monkeypatch.setattr(store, "resume_with_gcp", lambda j: started.append(j.id))
    res = client.post(f"/jobs/{job.id}/gcp", json={"gcpPath": str(env.gcp)})
    assert res.status_code == 200
    body = res.json()
    assert body["stage"] == "uploading" and body["gcp"]["pointCount"] == 3 and body["pauseForGcp"] is True
    assert client.post(f"/jobs/{job.id}/gcp", json={"gcpPath": str(env.gcp)}).status_code == 409
    assert started == [job.id]

    auto = store.create(env.tmp / "v.mp4")
    assert client.get(f"/jobs/{auto.id}/frames").status_code == 409
    assert client.post(f"/jobs/{auto.id}/gcp", json={"gcpPath": str(env.gcp)}).status_code == 409


def test_create_job_accepts_pause_flag(env, monkeypatch):
    store = JobStore(env.root)
    monkeypatch.setattr("orchestrator.main.store", store)
    monkeypatch.setattr(store, "run_job", lambda j: None)
    video = env.tmp / "video.mp4"
    video.write_bytes(b"x")
    res = TestClient(app).post("/jobs", json={"videoPath": str(video), "pauseForGcp": True})
    assert res.status_code == 200 and res.json()["pauseForGcp"] is True


# --- NodeODM transport -----------------------------------------------------

def test_create_task_uploads_gcp_file_in_images_field(tmp_path, monkeypatch):
    frames = tmp_path / "frames"
    _make_frames(frames, n=2, mask=False)
    gcp = tmp_path / "gcp_list.txt"
    gcp.write_text(GOOD_GCP, encoding="utf-8")
    bodies: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("task/new/init"):
            return httpx.Response(200, json={"uuid": "u1"})
        if "task/new/upload/u1" in url:
            bodies.append(request.read())
            return httpx.Response(200, json={"success": True})
        if "task/new/commit/u1" in url:
            return httpx.Response(200, json={"uuid": "u1"})
        return httpx.Response(404)

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: real_client(*a, **{**k, "transport": httpx.MockTransport(handler)}))
    assert NodeODMClient("http://nodeodm.test").create_task(frames, [], tmp_path / "upload.zip", extra_files=[gcp]) == "u1"
    joined = b"".join(bodies)
    assert b'name="images"; filename="gcp_list.txt"' in joined
    assert b"EPSG:32615" in joined
    assert "gcp_list.txt" in zipfile.ZipFile(tmp_path / "upload.zip").namelist()


# --- restart recovery ------------------------------------------------------

def _two_paused_jobs(env):
    store = JobStore(env.root)
    jobs = []
    for _ in range(2):
        job = store.create(env.tmp / "video.mp4", pause_for_gcp=True)
        store.run_job(job)
        assert job.stage == "awaiting_gcp"
        jobs.append(job)
    return jobs


def _rewrite_manifest(job, mutate):
    path = job.work_dir / "extract" / MANIFEST_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(mutate(data), encoding="utf-8")


def test_restart_keeps_healthy_paused_job_after_full_hash_check(env, monkeypatch):
    _, job = _paused_job(env)
    from orchestrator import gcp as gcp_mod
    hashed = []
    real = gcp_mod._sha256
    monkeypatch.setattr(gcp_mod, "_sha256", lambda p: hashed.append(p.name) or real(p))
    reloaded = JobStore(env.root).get(job.id)
    assert reloaded.stage == "awaiting_gcp" and reloaded.error_code is None
    assert len(hashed) == 5  # 4 frames + 1 mask, all re-hashed at startup


def test_restart_detects_same_size_edit(env):
    bad, good = _two_paused_jobs(env)
    frame = bad.work_dir / "extract" / "frames" / "image_000002.jpg"
    data = bytearray(frame.read_bytes())
    data[-3] ^= 0xFF
    frame.write_bytes(bytes(data))
    store = JobStore(env.root)
    assert store.get(good.id).stage == "awaiting_gcp"
    j = store.get(bad.id)
    assert j.stage == "interrupted" and j.error_code == "INTERRUPTED"
    assert "image_000002.jpg" in j.message and "changed since extraction" in j.message
    assert "Start a new project" in j.message


@pytest.mark.parametrize("mutate, reason", [
    (lambda d: "{not json", "not valid JSON"),
    (lambda d: json.dumps({"files": []}), "no file records"),
    (lambda d: json.dumps({"files": "x"}), "no file records"),
    (lambda d: json.dumps([1, 2]), "no file records"),
    (lambda d: json.dumps({**d, "files": [1] + d["files"]}), "record 0 is not an object"),
    (lambda d: json.dumps({**d, "files": [{**d["files"][0], "name": "../evil.jpg"}] + d["files"][1:]}), "invalid file name"),
    (lambda d: json.dumps({**d, "files": [{**d["files"][0], "name": "a.txt"}] + d["files"][1:]}), "not an image file"),
    (lambda d: json.dumps({**d, "files": [{**d["files"][0], "role": "checkpoint"}] + d["files"][1:]}), "unknown role"),
    (lambda d: json.dumps({**d, "files": [{**d["files"][0], "width": "64"}] + d["files"][1:]}), "invalid 'width'"),
    (lambda d: json.dumps({**d, "files": [{**d["files"][0], "bytes": True}] + d["files"][1:]}), "invalid 'bytes'"),
    (lambda d: json.dumps({**d, "files": [{**d["files"][0], "sha256": "abc"}] + d["files"][1:]}), "invalid sha256"),
    (lambda d: json.dumps({**d, "files": [d["files"][0], d["files"][0]] + d["files"][1:]}), "twice"),
    (lambda d: json.dumps({**d, "files": [f for f in d["files"] if f["role"] == "mask"]}), "lists no frames"),
])
def test_restart_malformed_manifest_interrupts_only_that_job(env, mutate, reason):
    bad, good = _two_paused_jobs(env)
    _rewrite_manifest(bad, mutate)
    store = JobStore(env.root)
    assert store.get(good.id).stage == "awaiting_gcp"
    j = store.get(bad.id)
    assert j.stage == "interrupted" and reason in j.message, j.message
    # The API reports the reason instead of failing on the bad record.
    from orchestrator import main as main_mod
    original = main_mod.store
    main_mod.store = store
    try:
        res = TestClient(app).get(f"/jobs/{bad.id}/frames")
    finally:
        main_mod.store = original
    assert res.status_code == 409 and reason in res.json()["detail"]


def test_restart_missing_manifest_interrupts(env):
    _, job = _paused_job(env)
    (job.work_dir / "extract" / MANIFEST_NAME).unlink()
    j = JobStore(env.root).get(job.id)
    assert j.stage == "interrupted" and "manifest is missing" in j.message


def test_restart_io_failure_interrupts_only_that_job(env, monkeypatch):
    bad, good = _two_paused_jobs(env)
    from orchestrator import gcp as gcp_mod
    real = gcp_mod._sha256

    def flaky(p):
        if bad.id in str(p):
            raise PermissionError(13, "Permission denied", str(p))
        return real(p)

    monkeypatch.setattr(gcp_mod, "_sha256", flaky)
    store = JobStore(env.root)
    assert store.get(good.id).stage == "awaiting_gcp"
    j = store.get(bad.id)
    assert j.stage == "interrupted" and "Cannot read staged file" in j.message and "Permission denied" in j.message


def test_restart_unexpected_error_interrupts_only_that_job(env, monkeypatch):
    bad, good = _two_paused_jobs(env)
    from orchestrator import jobs as jm
    real = jm.verify_frames

    def boom(frames_dir, manifest, **kw):
        if bad.id in str(frames_dir):
            raise RuntimeError("disk vanished")
        return real(frames_dir, manifest, **kw)

    monkeypatch.setattr(jm, "verify_frames", boom)
    store = JobStore(env.root)
    assert store.get(good.id).stage == "awaiting_gcp"
    assert "could not be verified (disk vanished)" in store.get(bad.id).message


def test_submit_with_malformed_manifest_is_rejected_not_crashed(env):
    store, job = _paused_job(env)
    _rewrite_manifest(job, lambda d: json.dumps({**d, "files": [{"name": 5}]}))
    v = store.submit_gcp(job, env.gcp)
    assert not v.ok and "malformed" in v.errors[0] and job.stage == "awaiting_gcp"


# --- in-app frame tagger (export only) -------------------------------------

def _tagger_client(env, monkeypatch):
    store, job = _paused_job(env)
    monkeypatch.setattr("orchestrator.main.store", store)
    return store, job, TestClient(app)


def test_tagger_serves_only_manifest_frames(env, monkeypatch):
    _, job, client = _tagger_client(env, monkeypatch)
    res = client.get(f"/jobs/{job.id}/frames/image_000002.jpg")
    assert res.status_code == 200
    assert res.content == (job.work_dir / "extract" / "frames" / "image_000002.jpg").read_bytes()
    # Masks are staged and in the manifest, but are not photos the operator can tag.
    assert (job.work_dir / "extract" / "frames" / "image_000001_mask.jpg").is_file()
    assert client.get(f"/jobs/{job.id}/frames/image_000001_mask.jpg").status_code == 404
    # Names must match exactly: wrong case, traversal and unknown files are refused.
    for name in ("IMAGE_000002.jpg", "image_000002.JPG", "..%2Fjob.json", "frames_manifest.json"):
        assert client.get(f"/jobs/{job.id}/frames/{name}").status_code == 404, name
    listed = [f["name"] for f in client.get(f"/jobs/{job.id}/frames").json()["frames"]]
    assert "image_000001_mask.jpg" not in listed


def test_tagger_refuses_jobs_not_waiting_for_gcp(env, monkeypatch):
    store, job, client = _tagger_client(env, monkeypatch)
    auto = store.create(env.tmp / "v.mp4")
    assert client.get(f"/jobs/{auto.id}/frames/image_000001.jpg").status_code == 409
    assert client.post(f"/jobs/{auto.id}/gcp/export", json={"crsHeader": "EPSG:32615", "points": [], "observations": []}).status_code == 409
    assert client.get("/jobs/nope/frames/image_000001.jpg").status_code == 404


def _tags(frames_per_point=3):
    points = [
        {"id": "gcp1", "x": 544256.7, "y": 5320919.9, "z": 5.0},
        {"id": "gcp2", "x": 544300.0, "y": 5320950.0, "z": 6.0},
        {"id": "gcp3", "x": 544350.0, "y": 5320990.0, "z": 7.25},
    ]
    obs = [
        {"pointId": p["id"], "frame": f"image_{(i + k) % 4 + 1:06d}.jpg", "px": 10.5 + k, "py": 12.25 + i}
        for i, p in enumerate(points) for k in range(frames_per_point)
    ]
    return {"crsHeader": "EPSG:32615", "points": points, "observations": obs}


def test_tagger_export_passes_p1b_validator_and_imports(env, monkeypatch):
    store, job, client = _tagger_client(env, monkeypatch)
    res = client.post(f"/jobs/{job.id}/gcp/export", json=_tags()).json()
    assert res["ok"], res
    assert res["warnings"] == []
    assert res["summary"]["pointCount"] == 3 and res["summary"]["observationCount"] == 9
    assert res["summary"]["framesReferenced"] == 4
    out = Path(res["path"])
    assert out.parent == job.work_dir / "gcp_tagger" and out.name == "gcp_list.txt"
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "EPSG:32615"
    assert lines[1] == "544256.7 5320919.9 5.0 10.5 12.25 image_000001.jpg gcp1"
    assert job.stage == "awaiting_gcp" and not (job.work_dir / "gcp_list.txt").exists()  # export never submits

    # The exported file goes back through the unchanged P1b import + submit path.
    started = []
    monkeypatch.setattr(store, "resume_with_gcp", lambda j: started.append(j.id))
    sub = client.post(f"/jobs/{job.id}/gcp", json={"gcpPath": str(out)})
    assert sub.status_code == 200 and sub.json()["gcp"]["pointCount"] == 3 and started == [job.id]
    assert (job.work_dir / "gcp_list.txt").read_text(encoding="utf-8") == out.read_text(encoding="utf-8")


def test_tagger_export_shows_validator_errors_and_warnings(env, monkeypatch):
    _, job, client = _tagger_client(env, monkeypatch)
    few = client.post(f"/jobs/{job.id}/gcp/export", json=_tags(frames_per_point=2)).json()
    assert few["ok"] and any("at least 3" in w for w in few["warnings"])

    bad = _tags()
    bad["observations"][0]["px"] = 9999  # outside the 64x48 frame
    res = client.post(f"/jobs/{job.id}/gcp/export", json=bad).json()
    assert not res["ok"] and res["path"] is None and any("outside" in e for e in res["errors"])

    bad = _tags()
    bad["observations"][0]["frame"] = "image_000001_mask.jpg"
    assert any("is a mask" in e for e in client.post(f"/jobs/{job.id}/gcp/export", json=bad).json()["errors"])

    bad = _tags()
    bad["crsHeader"] = "WGS84"
    assert any("coordinate system header" in e for e in client.post(f"/jobs/{job.id}/gcp/export", json=bad).json()["errors"])

    bad = _tags()
    bad["observations"].append(dict(bad["observations"][0]))
    assert any("one observation per frame" in e for e in client.post(f"/jobs/{job.id}/gcp/export", json=bad).json()["errors"])

    bad = _tags()
    bad["points"][1]["id"] = "gcp 2"
    assert not client.post(f"/jobs/{job.id}/gcp/export", json=bad).json()["ok"]
    assert sorted(p.name for p in (job.work_dir / "gcp_tagger").iterdir()) == ["gcp_list.txt"]  # no temp files left


def test_tagger_failed_reexport_keeps_last_valid_file(env, monkeypatch):
    store, job, client = _tagger_client(env, monkeypatch)
    out = job.work_dir / "gcp_tagger" / "gcp_list.txt"

    a = client.post(f"/jobs/{job.id}/gcp/export", json=_tags()).json()
    assert a["ok"] and Path(a["path"]) == out
    a_bytes = out.read_bytes()

    # Invalid re-export (validator error) and builder error: A stays byte-for-byte, no selectable path, no temp files.
    bad = _tags()
    bad["observations"][0]["px"] = 9999
    for body in (bad, {**_tags(), "crsHeader": ""}):
        res = client.post(f"/jobs/{job.id}/gcp/export", json=body).json()
        assert not res["ok"] and res["path"] is None and res["errors"]
        assert out.read_bytes() == a_bytes
        assert sorted(p.name for p in out.parent.iterdir()) == ["gcp_list.txt"]

    # Valid export B replaces A, and B is what the unchanged import submits.
    b_tags = _tags()
    for o in b_tags["observations"]:
        o["px"] += 7.5
    b = client.post(f"/jobs/{job.id}/gcp/export", json=b_tags).json()
    assert b["ok"] and Path(b["path"]) == out
    b_bytes = out.read_bytes()
    assert b_bytes != a_bytes
    expected = [f"{o['px']!r} {o['py']!r} {o['frame']} {o['pointId']}" for o in b_tags["observations"]]
    assert [" ".join(ln.split()[3:]) for ln in b_bytes.decode().splitlines()[1:]] == expected

    monkeypatch.setattr(store, "resume_with_gcp", lambda j: None)
    sub = client.post(f"/jobs/{job.id}/gcp", json={"gcpPath": b["path"]})
    assert sub.status_code == 200 and sub.json()["gcp"]["sha256"] == b["summary"]["sha256"]
    assert (job.work_dir / "gcp_list.txt").read_bytes() == b_bytes


def test_a_fast_project_with_control_points_asks_for_the_residuals(env, monkeypatch):
    """ODM works out the residuals with its report, which Fast skips; without them the result looks unaligned."""
    sent = []
    create = _FakeNodeODM.create_task
    monkeypatch.setattr(_FakeNodeODM, "create_task", lambda self, frames, options, **kw: (sent.append(options), create(self, frames, options, **kw))[1])
    store = JobStore(env.root)
    for pause in (True, False):
        job = store.create(env.tmp / "video.mp4", preset="low", pause_for_gcp=pause)
        store.run_job(job)
        if pause:
            assert store.submit_gcp(job, env.gcp).ok
            store.resume_with_gcp(job)
        assert job.stage == "ready", job.error
        assert job.checkpoint["engineOptions"] == sent[-1]
    with_points, without = ({o["name"] for o in options} for options in sent)
    assert "skip-report" not in with_points and without == with_points | {"skip-report"}
