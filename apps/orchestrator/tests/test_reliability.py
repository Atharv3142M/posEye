"""Failures that would lose hours of work or mislead the operator."""

import json
import logging
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import orchestrator.jobs as jobs_mod
import orchestrator.main as main_mod
from orchestrator.convert import ConvertError, safe_extract_zip
from orchestrator.jobs import JobStore, _inspect_georeferencing
from orchestrator.nodeodm import NodeODMClient, NodeODMError, TaskInfo, TaskLost


def _info(code: int, progress: float = 0) -> TaskInfo:
    return TaskInfo("u", code, progress, "", {})


def _scripted_client(monkeypatch, script) -> NodeODMClient:
    client = NodeODMClient("http://nodeodm.test")
    steps = iter(script)

    def task_info(_uuid):
        step = next(steps)
        if isinstance(step, Exception):
            raise step
        return step

    monkeypatch.setattr(client, "task_info", task_info)
    monkeypatch.setattr(client, "task_output", lambda uuid, line=0: [])
    return client


def test_wait_survives_a_short_connection_loss(monkeypatch):
    lost = httpx.ConnectError("refused")
    client = _scripted_client(monkeypatch, [_info(20, 10), lost, httpx.ReadTimeout("slow"), _info(40, 100)])
    seen = []
    client.wait("u", poll_s=0, progress=lambda s, p, m: seen.append((p, m)))
    assert any("Lost contact" in m for _, m in seen)


def test_wait_gives_up_after_a_bounded_loss_and_stops_the_task(monkeypatch):
    client = _scripted_client(monkeypatch, [_info(20)] + [httpx.ConnectError("refused")] * 1000)
    cancelled = []
    monkeypatch.setattr(client, "cancel_task", lambda u: cancelled.append(u))
    with pytest.raises(NodeODMError, match="did not respond"):
        client.wait("u", poll_s=0.001, max_silence_s=0.02)
    assert cancelled == ["u"]


def test_wait_does_not_retry_an_unknown_task(monkeypatch):
    gone = httpx.HTTPStatusError("404", request=httpx.Request("GET", "http://x"), response=httpx.Response(404))
    client = _scripted_client(monkeypatch, [gone, _info(40)])
    with pytest.raises(NodeODMError, match="404"):
        client.wait("u", poll_s=0)


class _Engine:
    """Minimal NodeODM double: records calls, and `hold` keeps a reconstruction running."""

    def __init__(self):
        self.created, self.cancelled, self.zip_paths = [], [], []
        self.status = 20
        self.hold = threading.Event()
        self.hold.set()

    def __call__(self, url=None):
        return self

    def create_task(self, images_dir, options, zip_path=None, name="", extra_files=None):
        self.zip_paths.append(zip_path)
        self.created.append(images_dir)
        return f"task-{len(self.created)}"

    def wait(self, uuid, progress=None, should_stop=None):
        progress("reconstructing", 0.0, "start")
        while not self.hold.wait(0.01):
            if should_stop():
                raise NodeODMError("Job canceled")
        progress("reconstructing", 100.0, "end")
        return SimpleNamespace(gpu_sift_detected=False)

    def task_info(self, uuid):
        return TaskInfo(uuid, self.status, 0, "", {})

    def cancel_task(self, uuid):
        self.cancelled.append(uuid)
        return True

    def download_asset(self, uuid, asset, dest):
        with zipfile.ZipFile(dest, "w") as zf:
            zf.writestr("odm_texturing/odm_textured_model_geo.obj", "v 0 0 0\n")
        return dest


@pytest.fixture
def engine(monkeypatch):
    fake = _Engine()

    def extract(config, progress=None, should_stop=None, record=None):
        frames = config.output_dir / "frames"
        frames.mkdir(parents=True)
        (frames / "a.jpg").write_bytes(b"x")
        return SimpleNamespace(frames=[1], geotagged=0, as_dict=lambda: {}, capture_start=None, capture_end=None)

    def convert(src, dest, transform_out=None):
        dest.write_bytes(b"glTF")
        return dest

    monkeypatch.setattr(jobs_mod, "NodeODMClient", fake)
    monkeypatch.setattr(jobs_mod, "extract_frames", extract)
    monkeypatch.setattr(jobs_mod, "convert_textured_model", convert)
    monkeypatch.setattr(jobs_mod, "validate_glb", lambda p: {"vertices": 1})
    return fake


def test_engine_progress_uses_its_whole_range_and_frames_are_not_copied_to_a_zip(engine, tmp_path):
    store = JobStore(tmp_path)
    job = store.create(tmp_path / "v.mp4")
    store.run_job(job)
    assert job.stage == "ready"
    pct = [e.percent for e in job.events if e.stage == "reconstructing"]
    assert pct[0] == 38.0 and pct[-1] == 85.0
    assert engine.zip_paths == [None]


def test_jobs_run_one_at_a_time_and_a_queued_job_can_be_cancelled(engine, tmp_path):
    store = JobStore(tmp_path)
    engine.hold.clear()
    first, second, third = (store.create(tmp_path / f"{n}.mp4") for n in "abc")
    workers = [threading.Thread(target=store.run_job, args=(j,), daemon=True) for j in (first, second, third)]
    workers[0].start()
    deadline = time.monotonic() + 5
    while not engine.created and time.monotonic() < deadline:
        time.sleep(0.01)
    workers[1].start()
    workers[2].start()
    time.sleep(0.1)
    assert (second.stage, third.stage) == ("queued", "queued")
    assert len(engine.created) == 1
    store.cancel(third)
    workers[2].join(5)
    assert third.stage == "cancelled"
    engine.hold.set()
    for w in workers:
        w.join(5)
    assert (first.stage, second.stage) == ("ready", "ready")


def test_engine_task_left_by_an_interrupted_job_is_stopped_before_the_next_one(engine, tmp_path):
    old = tmp_path / "aaaaaaaaaaaa"
    old.mkdir()
    (old / "job.json").write_text(json.dumps({"id": old.name, "stage": "reconstructing", "nodeodmUuid": "orphan"}), encoding="utf-8")
    store = JobStore(tmp_path)
    store.run_job(store.create(tmp_path / "v.mp4"))
    assert engine.cancelled == ["orphan"]
    assert store.get(old.name).nodeodm_uuid is None


def test_finished_engine_work_of_a_stopped_job_is_kept(engine, tmp_path):
    old = tmp_path / "aaaaaaaaaaaa"
    old.mkdir()
    (old / "job.json").write_text(json.dumps({"id": old.name, "stage": "error", "nodeodmUuid": "done"}), encoding="utf-8")
    engine.status = 40
    store = JobStore(tmp_path)
    store.run_job(store.create(tmp_path / "v.mp4"))
    assert engine.cancelled == [] and store.get(old.name).nodeodm_uuid == "done"


def test_waiting_jobs_run_in_the_order_they_arrived(engine, tmp_path):
    store = JobStore(tmp_path)
    engine.hold.clear()
    jobs = [store.create(tmp_path / f"{n}.mp4") for n in range(6)]
    workers = []
    for position, job in enumerate(jobs):
        workers.append(threading.Thread(target=store.run_job, args=(job,), daemon=True))
        workers[-1].start()
        deadline = time.monotonic() + 5
        while len(store._line) <= position and time.monotonic() < deadline:
            time.sleep(0.005)
    time.sleep(0.05)
    assert "Waiting for 5 other projects" in jobs[5].message
    engine.hold.set()
    for w in workers:
        w.join(10)
    assert [p.parts[-3] for p in engine.created] == [j.id for j in jobs]


def test_unknown_task_is_reported_even_though_the_engine_answers_200(monkeypatch):
    answer = httpx.Response(200, json={"error": "u not found"}, request=httpx.Request("GET", "http://x"))
    monkeypatch.setattr(httpx.Client, "get", lambda self, url, **kw: answer)
    with pytest.raises(TaskLost, match="no longer knows"):
        NodeODMClient("http://nodeodm.test").wait("u", poll_s=0)


def test_restart_keeps_error_code_and_update_time(tmp_path):
    d = tmp_path / "bbbbbbbbbbbb"
    d.mkdir()
    (d / "job.json").write_text(json.dumps({"id": d.name, "stage": "error", "errorCode": "NOT_ENOUGH_FRAMES", "updatedAt": "2026-01-02T00:00:00+00:00"}), encoding="utf-8")
    job = JobStore(tmp_path).get(d.name)
    assert (job.error_code, job.updated_at) == ("NOT_ENOUGH_FRAMES", "2026-01-02T00:00:00+00:00")


@pytest.mark.parametrize(("raw", "advice"), [
    ("Not enough frames with overlap; parameter unsupported", None),
    ("Report export failed", None),
    ("Killed: out of memory", "ran out of memory"),
    ("connection refused", "Docker"),
])
def test_error_advice_matches_words_not_fragments(raw, advice):
    msg = JobStore._enrich_error(NodeODMError(raw), "NODEODM_FAILED")
    assert (msg == raw) if advice is None else (advice in msg)


@pytest.mark.parametrize(("proj", "units"), [
    ("+proj=utm +zone=43 +datum=WGS84 +units=m +no_defs", "meters"),
    ("+proj=tmerc +lat_0=49 +units=m", "meters"),
    ("+proj=longlat +datum=WGS84 +no_defs", "degrees"),
    ("EPSG:2263", None),
])
def test_crs_metadata_claims_only_what_the_output_states(tmp_path, proj, units):
    geo = tmp_path / "odm_georeferencing"
    geo.mkdir()
    (geo / "proj.txt").write_text(proj, encoding="utf-8")
    (geo / "coords.txt").write_text("x", encoding="utf-8")
    _, meta = _inspect_georeferencing(tmp_path, 5)
    assert meta["horizontalUnits"] == units
    assert meta["verticalDatum"] is None


def test_highly_compressible_engine_output_is_accepted_but_an_oversized_archive_is_not(tmp_path, monkeypatch):
    archive = tmp_path / "all.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("odm_dem/dsm.tif", b"\0" * 5_000_000)
    safe_extract_zip(archive, tmp_path / "out")
    monkeypatch.setattr("orchestrator.convert.shutil.disk_usage", lambda p: SimpleNamespace(free=1_000_000))
    with pytest.raises(ConvertError, match="disk"):
        safe_extract_zip(archive, tmp_path / "out2")


def test_job_is_refused_when_the_projects_drive_is_nearly_full(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(main_mod.shutil, "disk_usage", lambda p: SimpleNamespace(free=1024**3))
    res = TestClient(main_mod.app).post("/jobs", json={"videoPath": str(video)})
    assert res.status_code == 507 and "free" in res.json()["detail"]


def test_diagnostics_hide_the_windows_user_name(monkeypatch):
    home = str(Path.home())
    monkeypatch.setenv("DT_JOBS_DIR", str(Path.home() / "AppData" / "jobs"))
    text = json.dumps(TestClient(main_mod.app).get("/system/diagnostics").json())
    assert json.dumps(home)[1:-1] not in text and home not in text


def test_public_health_exposes_no_paths_and_ignores_paused_jobs(monkeypatch):
    monkeypatch.setattr(main_mod.store, "jobs", {"a": SimpleNamespace(stage="awaiting_gcp"), "b": SimpleNamespace(stage="reconstructing")})
    body = TestClient(main_mod.app).get("/health").json()
    assert "jobsDir" not in body
    assert body["activeJobs"] == 1


def test_status_is_logged_only_when_it_changes(monkeypatch):
    state = {"docker": {"ok": False}, "nodeodm": {"ok": False, "url": "u"}, "ffmpeg": {"ok": True, "path": "p"}}
    monkeypatch.setattr(main_mod, "system_status", lambda: state)
    monkeypatch.setattr(main_mod, "_STATUS_CACHE", None)
    main_mod._APP_LOG.clear()
    main_mod._refresh_status_cache()
    first = len(main_mod._APP_LOG)
    main_mod._refresh_status_cache()
    assert first == 3 and len(main_mod._APP_LOG) == first


def test_telemetry_check_reports_whether_the_srt_really_has_positions(tmp_path):
    client = TestClient(main_mod.app)
    srt = tmp_path / "a.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:00,033\n[latitude: 48.10] [longitude: 11.50] [abs_alt: 520.0]\n\n"
        "2\n00:00:00,033 --> 00:00:00,066\nF/2.8 ISO 100\n",
        encoding="utf-8",
    )
    found = client.post("/probe/telemetry", json={"srtPath": str(srt)}).json()
    assert (found["entries"], found["positions"], found["lastPositionS"]) == (2, 1, 0.033)
    assert found["altitudeReferences"] == {"absolute": 1} and found["positionDecimals"] == 1
    assert "48.1" not in str(found)
    assert client.post("/probe/telemetry", json={"srtPath": str(tmp_path / "none.srt")}).status_code == 400


def test_job_payload_can_prefill_a_retry(tmp_path):
    job = JobStore(tmp_path).create(tmp_path / "v.mp4", srt_path=tmp_path / "v.srt", fps=2.0, blur_threshold=55.0)
    out = main_mod._out(job)
    assert (out.srtPath, out.fps, out.blurThreshold) == (str(tmp_path / "v.srt"), 2.0, 55.0)


def test_health_notices_an_engine_that_started_after_the_service(monkeypatch):
    """The first check runs before Docker is up; the app only polls /health after that."""
    import time

    import orchestrator.main as main_mod

    def status(ok):
        service = {"ok": ok, "status": "running" if ok else "stopped", "message": "", "version": ""}
        return {"docker": service, "nodeodm": {**service, "url": ""}, "ffmpeg": {"ok": True, "detected": True}}

    monkeypatch.setattr(main_mod, "_STATUS_CACHE", status(False))
    monkeypatch.setattr(main_mod, "_STATUS_CHECKED", 0.0)
    monkeypatch.setattr(main_mod, "system_status", lambda: status(True))
    main_mod.health()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not main_mod.health()["nodeodm"]["ok"]:
        time.sleep(0.02)
    assert main_mod.health()["nodeodm"]["ok"]
