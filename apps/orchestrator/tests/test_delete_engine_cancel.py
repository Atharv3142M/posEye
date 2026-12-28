"""Deleting a project whose engine task could not be cancelled: the delete finishes, and the cancel is kept and retried."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import orchestrator.jobs as jobs_mod
from orchestrator.jobs import JobStore
from orchestrator.nodeodm import TaskInfo

OFFLINE = "http://127.0.0.1:1"  # nothing listens here: connection refused at once


@pytest.fixture(autouse=True)
def no_background_retry(monkeypatch):
    # The retry thread would race the assertions; the tests call retry_pending_cancels directly.
    monkeypatch.setattr(JobStore, "_start_cancel_retry", lambda self: None)


def _stopped_job(store: JobStore, tmp_path: Path, uuid_task: str = "task-9") -> object:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    job = store.create(video)
    job.nodeodm_url = OFFLINE
    job.nodeodm_uuid = uuid_task
    store._emit(job, "validating", 1.0, "v")
    store._emit(job, "reconstructing", 40.0, "r")
    store._emit(job, "error", 40.0, "engine stopped")
    return job


def test_delete_with_engine_offline_finishes_and_keeps_the_cancel(tmp_path: Path):
    store = JobStore(tmp_path)
    job = _stopped_job(store, tmp_path)
    folder = job.work_dir

    assert store.delete(job) is True, "the operator is told the engine is still stopping"
    assert store.get(job.id) is None
    assert not folder.exists()
    pending = json.loads((tmp_path / "engine_cancel_pending.json").read_text())
    assert pending == [{"url": OFFLINE, "uuid": "task-9"}]


def test_a_restart_retries_the_kept_cancel_and_clears_it(tmp_path: Path, monkeypatch):
    store = JobStore(tmp_path)
    job = _stopped_job(store, tmp_path)
    store.delete(job)  # engine offline: the cancel is kept

    asked = []

    class _Engine:
        def __init__(self, url=None, timeout=None):
            self.url = url

        def task_info(self, uuid):
            return TaskInfo(uuid, 20, 0, "", {})

        def cancel_task(self, uuid):
            asked.append((self.url, uuid))
            return True

    monkeypatch.setattr(jobs_mod, "NodeODMClient", _Engine)
    restarted = JobStore(tmp_path)  # a new process reads the same folder
    assert restarted.retry_pending_cancels() == 0
    assert asked == [(OFFLINE, "task-9")]
    assert json.loads((tmp_path / "engine_cancel_pending.json").read_text()) == []


def test_a_task_the_engine_already_forgot_is_not_kept(tmp_path: Path, monkeypatch):
    store = JobStore(tmp_path)
    store.delete(_stopped_job(store, tmp_path))

    from orchestrator.nodeodm import TaskLost

    class _Gone:
        def __init__(self, url=None, timeout=None):
            pass

        def task_info(self, uuid):
            raise TaskLost("gone")

    monkeypatch.setattr(jobs_mod, "NodeODMClient", _Gone)
    assert JobStore(tmp_path).retry_pending_cancels() == 0
