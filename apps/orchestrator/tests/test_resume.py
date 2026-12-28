"""Resuming a stopped project: only from work that is proven unchanged, and never from the video by itself."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import orchestrator.jobs as jobs_mod
import orchestrator.main as main_mod
from orchestrator.convert import ConvertError
from orchestrator.jobs import JobStore, ResumeConflict
from orchestrator.nodeodm import NodeODMError, TaskInfo, TaskLost
from test_gcp_workflow import _FakeNodeODM, _paused_job, env  # noqa: F401  (env is a fixture)


class _Engine(_FakeNodeODM):
    """The GCP tests' engine double, plus a task state and a hook that runs while the engine works."""
    task_state: int | Exception = 20
    during = None

    def status(self, uuid):
        if isinstance(_Engine.task_state, Exception):
            raise _Engine.task_state
        return TaskInfo(uuid, _Engine.task_state, 0, "", {})

    def wait(self, uuid, progress=None, should_stop=None):
        hook, _Engine.during = _Engine.during, None
        if hook:
            hook()
        return super().wait(uuid, progress, should_stop)


@pytest.fixture
def world(env, monkeypatch):  # noqa: F811
    _Engine.task_state, _Engine.during = 20, None
    monkeypatch.setattr(jobs_mod, "engine_for_url", _Engine)
    env.video = env.tmp / "video.mp4"
    env.video.write_bytes(b"flight")
    return env


def _crash_during_reconstruction(world) -> tuple[JobStore, object]:
    """What the next start of posEye finds when the app died while the engine was working."""
    store = JobStore(world.root)
    job = store.create(world.video)
    after_crash = world.tmp / "after_crash"
    _Engine.during = lambda: shutil.copytree(world.root, after_crash)
    store.run_job(job)
    found = JobStore(after_crash)
    return found, found.get(job.id)


def _fail(world, exc: Exception) -> tuple[JobStore, object]:
    def broken():
        raise exc
    store = JobStore(world.root)
    job = store.create(world.video)
    _Engine.during = broken
    store.run_job(job)
    assert job.stage == "error"
    return store, job


def _resume(store, job):
    store.claim_resume(job)
    assert job.stage == "queued" and job.error is None
    store.run_resumed(job)
    return job


def test_after_a_crash_the_engine_task_is_picked_up_again(world):
    store, job = _crash_during_reconstruction(world)
    assert (job.stage, store.resume_point(job)) == ("interrupted", "engine")
    _resume(store, job)
    assert job.stage == "ready", job.error
    assert len(_Engine.calls) == 1 and world.extract.calls == 1
    manifest = store.save_manifest(job)
    assert [r["from"] for r in manifest["resumes"]] == ["engine"]


@pytest.mark.parametrize("state", [30, 50, TaskLost("unknown task")])
def test_frames_are_sent_again_when_the_engine_lost_the_work(world, state):
    store, job = _crash_during_reconstruction(world)
    _Engine.task_state = state
    _resume(store, job)
    assert job.stage == "ready", job.error
    assert len(_Engine.calls) == 2 and world.extract.calls == 1
    assert _Engine.calls[0]["images"] == _Engine.calls[1]["images"]
    assert job.resumes[-1]["from"] == "frames"


def test_an_engine_that_does_not_answer_keeps_the_task_for_the_next_try(world):
    store, job = _crash_during_reconstruction(world)
    _Engine.task_state = httpx.ConnectError("refused")
    _resume(store, job)
    assert job.stage == "error" and "Docker" in job.error
    assert store.resume_point(job) == "engine" and len(_Engine.calls) == 1
    _Engine.task_state = 40
    assert _resume(store, job).stage == "ready"


def test_a_failed_task_resumes_from_the_frames(world):
    store, job = _fail(world, TaskLost("Killed: out of memory"))
    assert store.resume_point(job) == "frames"
    assert _resume(store, job).stage == "ready"
    assert world.extract.calls == 1


def test_a_failed_conversion_does_not_compute_the_model_again(world, monkeypatch):
    working = jobs_mod.convert_textured_model

    def full_disk(*args, **kw):
        raise ConvertError("disk full")
    monkeypatch.setattr(jobs_mod, "convert_textured_model", full_disk)
    store = JobStore(world.root)
    job = store.create(world.video)
    store.run_job(job)
    assert (job.stage, store.resume_point(job)) == ("error", "archive")
    monkeypatch.setattr(jobs_mod, "convert_textured_model", working)
    stale = job.work_dir / "odm" / "left_over.laz"
    stale.write_bytes(b"old")
    assert _resume(store, job).stage == "ready"
    assert len(_Engine.calls) == 1 and not stale.exists()


def test_a_damaged_archive_is_not_used(world):
    store, job = _crash_during_reconstruction(world)
    assert _resume(store, job).stage == "ready"
    data = json.loads((job.work_dir / "job.json").read_text(encoding="utf-8"))
    (job.work_dir / "job.json").write_text(json.dumps({**data, "stage": "converting"}), encoding="utf-8")
    archive = job.work_dir / "all.zip"
    archive.write_bytes(b"\0" * archive.stat().st_size)
    store = JobStore(job.work_dir.parent)
    job = store.get(job.id)
    # The model file alone does not make it finished: its georeferencing may not have been recorded.
    assert (job.stage, store.resume_point(job)) == ("interrupted", "archive")
    _Engine.task_state = TaskLost("gone")
    assert _resume(store, job).stage == "ready"
    assert job.resumes[-1]["from"] == "frames" and len(_Engine.calls) == 2


@pytest.mark.parametrize("damage", [
    lambda frames: (frames / "image_000002.jpg").write_bytes(b"other"),
    lambda frames: (frames / "image_000002.jpg").unlink(),
    lambda frames: (frames / "extra.jpg").write_bytes(b"x"),
    lambda frames: (frames.parent / "frames_manifest.json").unlink(),
    lambda frames: (frames.parent / "frames_manifest.json").write_text(
        (frames.parent / "frames_manifest.json").read_text(encoding="utf-8") + " ", encoding="utf-8"),
])
def test_changed_frames_stop_the_resume(world, damage):
    store, job = _fail(world, TaskLost("failed"))
    damage(job.work_dir / "extract" / "frames")
    _resume(store, job)
    assert (job.stage, job.error_code) == ("error", "CHECKPOINT_CHANGED")
    assert store.resume_point(job) is None
    assert len(_Engine.calls) == 1 and world.extract.calls == 1


def test_a_different_video_stops_the_resume_but_a_missing_one_does_not(world):
    store, job = _fail(world, TaskLost("failed"))
    world.video.write_bytes(b"another flight")
    _resume(store, job)
    assert (job.stage, job.error_code) == ("error", "INPUT_CHANGED")
    world.video.unlink()
    assert _resume(store, job).stage == "ready"


@pytest.mark.parametrize("change", ["PARSER_VERSION", "FILTER_VERSION", "CHECKPOINT_VERSION"])
def test_frames_made_by_other_rules_are_not_offered(world, monkeypatch, change):
    store, job = _fail(world, TaskLost("failed"))
    monkeypatch.setattr(jobs_mod, change, 999)
    assert store.resume_point(job) is None
    with pytest.raises(ResumeConflict):
        store.claim_resume(job)
    assert job.stage == "error"


def test_engine_work_with_other_options_is_not_used(world, monkeypatch):
    store, job = _crash_during_reconstruction(world)
    monkeypatch.setattr(jobs_mod, "preset_options", lambda preset: [{"name": "new", "value": "1"}])
    assert store.resume_point(job) == "frames"
    assert _resume(store, job).stage == "ready"
    assert len(_Engine.calls) == 2


def test_a_project_that_never_started_goes_back_in_the_queue(world):
    JobStore(world.root).create(world.video)
    store = JobStore(world.root)
    job = store.list()[0]
    assert (job.stage, store.resume_point(job)) == ("interrupted", "queue")
    assert _resume(store, job).stage == "ready"
    assert world.extract.calls == 1


def test_a_cancelled_project_can_continue_from_its_frames(world):
    store = JobStore(world.root)
    job = store.create(world.video)
    _Engine.during = lambda: store.cancel(job)
    store.run_job(job)
    _Engine.task_state = 50
    assert (job.stage, store.resume_point(job)) == ("cancelled", "frames")
    assert _resume(store, job).stage == "ready"


def test_a_cancelled_gcp_pause_resumes_to_the_pause_and_a_submitted_file_is_sent_again(world):
    store, job = _paused_job(world)
    store.cancel(job)
    assert _resume(store, job).stage == "awaiting_gcp" and _Engine.calls == []
    assert store.submit_gcp(job, world.gcp).ok

    def broken():
        raise TaskLost("failed")
    _Engine.during = broken
    store.resume_with_gcp(job)
    assert _resume(store, job).stage == "ready", job.error
    assert _Engine.calls[1]["extras"] == _Engine.calls[0]["extras"] != []


def test_a_finished_or_running_project_cannot_be_resumed(world):
    store = JobStore(world.root)
    job = store.create(world.video)
    with pytest.raises(ResumeConflict):
        store.claim_resume(job)
    store.run_job(job)
    with pytest.raises(ResumeConflict):
        store.claim_resume(job)
    assert job.stage == "ready"


def test_api_resumes_once_and_the_event_stream_passes_the_old_failure(world, monkeypatch):
    store, job = _fail(world, NodeODMError("failed"))
    monkeypatch.setattr(main_mod, "store", store)
    monkeypatch.setattr(main_mod, "JOBS_ROOT", world.root)
    client = TestClient(main_mod.app)
    headers = {"Authorization": f"Bearer {main_mod.API_TOKEN}"}
    assert client.get(f"/jobs/{job.id}", headers=headers).json()["resumeFrom"] == "engine"
    assert client.post(f"/jobs/{job.id}/resume", headers=headers).status_code == 200
    assert client.post(f"/jobs/{job.id}/resume", headers=headers).status_code == 409
    deadline = time.monotonic() + 10
    while job.stage != "ready" and time.monotonic() < deadline:
        time.sleep(0.01)
    seen = []
    with client.websocket_connect(f"/jobs/{job.id}/events", headers=headers) as ws:
        while not seen or seen[-1] != "ready":
            seen.append(ws.receive_json()["stage"])
    assert "error" in seen
    assert client.get(f"/jobs/{job.id}", headers=headers).json()["resumeFrom"] is None
    assert client.post("/jobs/nope/resume", headers=headers).status_code == 404


def test_a_project_loaded_from_disk_sends_live_events(world, monkeypatch):
    store, job = _crash_during_reconstruction(world)
    monkeypatch.setattr(main_mod, "store", store)
    headers = {"Authorization": f"Bearer {main_mod.API_TOKEN}"}
    with TestClient(main_mod.app).websocket_connect(f"/jobs/{job.id}/events", headers=headers) as ws:
        _resume(store, job)  # everything after this point reaches the listener live, not by replay
        seen = []
        while not seen or seen[-1] != "ready":
            seen.append(ws.receive_json()["stage"])
    assert seen[:2] == ["queued", "validating"]


def test_deleting_a_stopped_project_stops_its_engine_work(world, monkeypatch):
    cancelled = []
    monkeypatch.setattr(_Engine, "cancel", lambda self, uuid: cancelled.append(uuid) or True)  # the real client returns bool
    store, job = _crash_during_reconstruction(world)
    task = job.nodeodm_uuid
    store.delete(job)
    assert cancelled == [task], "the next project would wait in the engine behind work that nobody can see"
    finished = store.create(world.video)
    store.run_job(finished)
    store.delete(finished)
    assert cancelled == [task]


def test_projects_use_the_configured_engine(world, monkeypatch):
    asked = []
    monkeypatch.setattr(_Engine, "__init__", lambda self, url=None: asked.append(url))
    monkeypatch.setenv("NODEODM_URL", "http://127.0.0.1:3001")
    store, job = _crash_during_reconstruction(world)
    assert set(asked) == {"http://127.0.0.1:3001"}
    # The engine moved to another port while posEye was closed; the old address stays silent.
    monkeypatch.setenv("NODEODM_URL", "http://127.0.0.1:3002")
    _Engine.task_state = httpx.ConnectError("refused")
    assert _resume(store, job).stage == "ready", job.error
    assert job.resumes[-1]["from"] == "frames" and asked[-1] == "http://127.0.0.1:3002"
