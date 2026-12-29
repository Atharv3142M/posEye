"""Error paths that used to stop a background thread, a job or a share silently: each one now logs and carries on."""
from __future__ import annotations

import json
import logging
import threading
import zipfile
from pathlib import Path

import pytest

import orchestrator.jobs as jobs_mod
from orchestrator import bundle, verify
from orchestrator.jobs import JobStore
from orchestrator.manifest import MANIFEST_FILE, SCHEMA, fingerprint
from orchestrator.nodeodm import NodeODMError, TaskInfo, TaskLost

OFFLINE = "http://127.0.0.1:1"


@pytest.fixture(autouse=True)
def no_background_retry(monkeypatch):
    # The retry thread would race the assertions; the tests call the methods directly.
    monkeypatch.setattr(JobStore, "_start_cancel_retry", lambda self: None)


class _Engine:
    """A stand-in NodeODM client. Tests set the errors each task raises; everything else succeeds."""

    task_errors: dict[str, Exception] = {}
    cancel_error: Exception | None = None
    cancelled: list[str] = []

    def __init__(self, url=None, timeout=None):
        self.url = url

    def status(self, uuid):
        if uuid in _Engine.task_errors:
            raise _Engine.task_errors[uuid]
        return TaskInfo(uuid, 20, 0, "", {})

    def cancel(self, uuid):
        if _Engine.cancel_error is not None:
            raise _Engine.cancel_error
        _Engine.cancelled.append(uuid)
        return True


@pytest.fixture
def engine(monkeypatch):
    _Engine.task_errors = {}
    _Engine.cancel_error = None
    _Engine.cancelled = []
    monkeypatch.setattr(jobs_mod, "engine_for_url", lambda url, timeout=30.0: _Engine(url, timeout))
    return _Engine


# 1. Engine cancel retries: an unexpected failure answers False and is logged, it does not escape.

def test_a_cancel_that_fails_with_an_engine_error_is_kept_pending_and_logged(engine, caplog):
    engine.task_errors["task-7"] = NodeODMError("engine said no")
    with caplog.at_level(logging.WARNING, logger="orchestrator.jobs"):
        assert JobStore._try_cancel(OFFLINE, "task-7") is False
    assert "task-7" in caplog.text and "engine said no" in caplog.text


def test_a_cancel_with_an_unparseable_engine_reply_is_kept_pending(engine):
    engine.cancel_error = ValueError("invalid literal for int() with base 10: 'ok'")
    assert JobStore._try_cancel(OFFLINE, "task-8") is False


def test_the_retry_pass_survives_a_failing_task_and_still_cancels_the_next(tmp_path: Path, engine):
    store = JobStore(tmp_path)
    store._remember_cancel(OFFLINE, "bad-task")
    store._remember_cancel(OFFLINE, "good-task")
    engine.task_errors["bad-task"] = NodeODMError("unexpected body")
    assert store.retry_pending_cancels() == 1  # the bad one stays pending; the pass itself does not raise
    assert engine.cancelled == ["good-task"]
    left = json.loads((tmp_path / "engine_cancel_pending.json").read_text())
    assert left == [{"url": OFFLINE, "uuid": "bad-task"}]


def test_a_task_the_engine_forgot_still_counts_as_cancelled(tmp_path: Path, engine):
    store = JobStore(tmp_path)
    store._remember_cancel(OFFLINE, "gone")
    engine.task_errors["gone"] = TaskLost("gone")
    assert store.retry_pending_cancels() == 0


# 2. Record export: every build writes its own temporary file, so two builds never share a partial file.

def _project(tmp_path: Path) -> Path:
    work = tmp_path / "project"
    work.mkdir()
    (work / "model.glb").write_bytes(b"glb")
    manifest = {"schema": SCHEMA, "schemaVersion": 1, "name": "Field", "recordedBy": "run",
                "outputs": [{"name": "model.glb", **fingerprint(work / "model.glb")}]}
    (work / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
    return work


def test_each_build_of_the_record_uses_its_own_temporary_file(tmp_path: Path, monkeypatch):
    work = _project(tmp_path)
    out = tmp_path / "shared" / bundle.BUNDLE_NAME
    temp_names: list[str] = []
    real_mkstemp = bundle.tempfile.mkstemp

    def recording_mkstemp(*args, **kwargs):
        fd, name = real_mkstemp(*args, **kwargs)
        temp_names.append(name)
        return fd, name

    monkeypatch.setattr(bundle.tempfile, "mkstemp", recording_mkstemp)
    bundle.write_bundle(work, out, set())
    bundle.write_bundle(work, out, set())

    assert len(temp_names) == 2 and temp_names[0] != temp_names[1]
    assert out.with_suffix(out.suffix + ".part").name not in temp_names
    assert all(Path(n).parent == out.parent for n in temp_names), "the rename stays on one filesystem"
    assert list(out.parent.iterdir()) == [out], "no temporary file is left behind"


def test_concurrent_builds_each_leave_a_valid_zip(tmp_path: Path):
    work = _project(tmp_path)
    out = tmp_path / "shared" / bundle.BUNDLE_NAME
    errors: list[BaseException] = []

    def build():
        try:
            bundle.write_bundle(work, out, {"names"})
        except BaseException as exc:  # collected for the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=build) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert sorted(z.namelist()) == ["bundle.json", "manifest.json", "verification.json"]


def test_a_failed_build_removes_its_temporary_file(tmp_path: Path, monkeypatch):
    work = _project(tmp_path)
    out = tmp_path / "shared" / bundle.BUNDLE_NAME

    def broken_replace(src, dst):
        raise OSError("disk went away")

    monkeypatch.setattr(bundle.os, "replace", broken_replace)
    with pytest.raises(OSError):
        bundle.write_bundle(work, out, set())
    assert not out.exists()
    assert list(out.parent.iterdir()) == []


# 3. The check inside the record must not name the files when names are removed.

def test_the_shared_check_names_no_file_when_names_are_removed(tmp_path: Path):
    work = _project(tmp_path)
    (work / "all.zip").write_bytes(b"zip")
    manifest = json.loads((work / MANIFEST_FILE).read_text())
    manifest["outputs"].append({"name": "all.zip", **fingerprint(work / "all.zip")})
    (work / MANIFEST_FILE).write_text(json.dumps(manifest))

    out = tmp_path / "share.zip"
    bundle.write_bundle(work, out, {"names"})
    with zipfile.ZipFile(out) as z:
        check = z.read("verification.json").decode("utf-8")
    for file_name in ("model.glb", "all.zip"):
        assert file_name not in check
    parsed = json.loads(check)
    assert [o["index"] for o in parsed["outputs"]] == [0, 1]
    assert [o["status"] for o in parsed["outputs"]] == ["ok", "ok"]


def test_the_shared_check_keeps_names_when_names_are_kept(tmp_path: Path):
    work = _project(tmp_path)
    out = tmp_path / "share.zip"
    bundle.write_bundle(work, out, {"times"})
    with zipfile.ZipFile(out) as z:
        parsed = json.loads(z.read("verification.json"))
    assert parsed["outputs"] == [{"name": "model.glb", "status": "ok"}]


def test_the_unnamed_check_still_reports_a_changed_file(tmp_path: Path):
    work = _project(tmp_path)
    (work / "model.glb").write_bytes(b"changed bytes here")
    report = verify.verify(work, include_names=False)
    assert report["result"] == "changed"
    assert report["outputs"] == [{"index": 0, "status": "modified", "reason": "size differs",
                                  "recordedBytes": 3, "bytes": len(b"changed bytes here")}]


# 4. A job whose error details cannot be written still reports its error.

def test_a_job_whose_error_file_cannot_be_written_still_emits_the_error(tmp_path: Path, monkeypatch):
    store = JobStore(tmp_path)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    job = store.create(video)
    real_write_text = Path.write_text

    def failing_for_error_file(self, *args, **kwargs):
        if self.name == "error.txt":
            raise OSError("read-only folder")
        return real_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_for_error_file)

    def body(j, _start):
        raise RuntimeError("the reconstruction broke")

    store._run_worker(job, body)  # must not raise

    assert job.stage == "error"
    assert job.error_code == "UNKNOWN"
    assert job.error == "the reconstruction broke"
    assert job.id not in store._workers


# 5. An unreadable project record is skipped, and the skip is logged with its path.

def test_an_unreadable_project_record_is_skipped_with_a_logged_warning(tmp_path: Path, caplog):
    broken = tmp_path / "abandoned-project"
    broken.mkdir()
    (broken / "job.json").write_text("{not json", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="orchestrator.jobs"):
        store = JobStore(tmp_path)

    assert store.list() == []
    assert str(broken / "job.json") in caplog.text


# 6. The unused exception binding is gone: the cancel branch still handles its exception.

def test_a_cancelled_extraction_is_reported_as_cancelled(tmp_path: Path):
    from pipeline.errors import ExtractCanceledError

    store = JobStore(tmp_path)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    job = store.create(video)

    def body(j, _start):
        raise ExtractCanceledError("stopped")

    store._run_worker(job, body)
    assert job.stage == "cancelled"


def test_a_new_export_does_not_touch_a_record_a_download_is_still_reading(tmp_path: Path):
    work = _project(tmp_path)
    shared = tmp_path / "shared"
    first = bundle.new_record_path(shared)
    bundle.write_bundle(work, first, {"names"})
    with first.open("rb") as download:  # a slow download holds the first record open
        second = bundle.new_record_path(shared)
        bundle.write_bundle(work, second, {"names"})
        assert download.read(4) == b"PK\x03\x04"
    assert first != second


def test_clearing_old_records_keeps_only_the_newest(tmp_path: Path):
    work = _project(tmp_path)
    shared = tmp_path / "shared"
    paths = []
    for _ in range(3):
        p = bundle.new_record_path(shared)
        bundle.write_bundle(work, p, {"names"})
        paths.append(p)
    bundle.clear_old_records(shared, keep=paths[-1])
    assert [p.name for p in shared.glob(f"{bundle.RECORD_PREFIX}*.zip")] == [paths[-1].name]
