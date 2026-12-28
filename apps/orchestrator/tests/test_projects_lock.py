"""One writer per projects folder: the lock, read-only status, and the app's and CLI's use of it."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import orchestrator.cli as cli
import orchestrator.projects_lock as pl
from orchestrator.jobs import JobStore


def test_second_holder_is_refused_with_a_message_naming_the_first(tmp_path: Path):
    first = pl.acquire(tmp_path, "posEye app test")
    try:
        with pytest.raises(pl.ProjectsFolderBusy) as info:
            pl.acquire(tmp_path, "posEye-cli run test")
        message = str(info.value)
        assert "posEye app test" in message and str(tmp_path) in message
        assert f"process {os.getpid()}" in message
    finally:
        first.release()


def test_release_lets_the_next_holder_in(tmp_path: Path):
    pl.acquire(tmp_path, "a").release()
    pl.acquire(tmp_path, "b").release()


def test_is_held_reads_without_taking_the_lock(tmp_path: Path):
    assert pl.is_held(tmp_path) is False
    holder = pl.acquire(tmp_path, "held")
    try:
        # On Windows the locked byte 0 cannot be read by another handle, so compare the holder record beyond it.
        def record() -> bytes:
            with (tmp_path / pl.LOCK_NAME).open("rb") as fh:
                fh.seek(pl._INFO_OFFSET)
                return fh.read(4096)

        before = record()
        assert pl.is_held(tmp_path) is True
        assert record() == before  # the holder record is untouched
    finally:
        holder.release()
    assert pl.is_held(tmp_path) is False


@pytest.mark.skipif(sys.platform == "win32", reason="the crash case uses SIGKILL")
def test_lock_is_released_when_the_holder_is_killed(tmp_path: Path):
    src = str(Path(pl.__file__).resolve().parents[1])
    script = textwrap.dedent(f"""
        import sys, time
        sys.path.insert(0, {src!r})
        from pathlib import Path
        from orchestrator.projects_lock import acquire
        acquire(Path({str(tmp_path)!r}), "crashing holder")
        print("held", flush=True)
        time.sleep(60)
    """)
    child = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held"
        assert pl.is_held(tmp_path) is True
        child.kill()
        child.wait(timeout=10)
    finally:
        if child.poll() is None:
            child.kill()
    pl.acquire(tmp_path, "after the crash").release()  # the OS released it with the process


def _unfinished_project(root: Path) -> str:
    store = JobStore(root)
    job = store.create(Path("flight.mp4"))
    job.stage = "reconstructing"
    job.percent = 40.0
    store.persist(job)
    return job.id


def test_read_only_store_never_marks_a_project_interrupted(tmp_path: Path):
    job_id = _unfinished_project(tmp_path)
    job_file = tmp_path / job_id / "job.json"
    before = job_file.read_bytes()

    store = JobStore(tmp_path, readonly=True)
    assert store.get(job_id).stage == "reconstructing"
    assert job_file.read_bytes() == before  # nothing written


def test_writable_store_does_mark_it_interrupted(tmp_path: Path):
    """The contrast: the same folder, opened for writing, is reconciled. That is why writers must hold the lock."""
    job_id = _unfinished_project(tmp_path)
    assert JobStore(tmp_path).get(job_id).stage == "interrupted"


def test_status_works_while_a_run_holds_the_folder(tmp_path: Path):
    job_id = _unfinished_project(tmp_path)
    holder = pl.acquire(tmp_path, "posEye app")
    try:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["status", job_id, "--projects-dir", str(tmp_path), "--json"], out=out, err=err)
        payload = json.loads(out.getvalue())
        assert code == cli.EXIT_NOT_READY
        assert payload["stage"] == "reconstructing"
        assert payload["folderInUse"] is True
    finally:
        holder.release()


def test_run_is_refused_while_the_folder_is_held(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(cli, "_preflight", lambda _d: None)
    holder = pl.acquire(tmp_path / "projects", "posEye app")
    try:
        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["run", str(video), "--projects-dir", str(tmp_path / "projects")], out=out, err=err)
        assert code == cli.EXIT_BUSY
        assert "in use by posEye app" in err.getvalue()
    finally:
        holder.release()


def test_a_refused_open_is_retried_not_taken_as_a_verdict(tmp_path: Path, monkeypatch):
    """Windows can refuse an open for a moment after another handle closes the file (virus scanners do this)."""
    pl.acquire(tmp_path, "a").release()  # the file exists
    real_open = Path.open
    refusals = {"left": 2}

    def flaky_open(self, *args, **kwargs):
        if self.name == pl.LOCK_NAME and refusals["left"] > 0:
            refusals["left"] -= 1
            raise PermissionError(13, "Permission denied")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", flaky_open)
    assert pl.is_held(tmp_path) is False
    assert refusals["left"] == 0


def test_a_file_that_stays_refused_is_reported_as_held(tmp_path: Path, monkeypatch):
    pl.acquire(tmp_path, "a").release()
    real_open = Path.open

    def refuse(self, *args, **kwargs):
        if self.name == pl.LOCK_NAME:
            raise PermissionError(13, "Permission denied")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refuse)
    assert pl.is_held(tmp_path) is True


def test_a_restart_waits_briefly_for_a_holder_that_is_still_exiting(tmp_path: Path):
    import threading

    holder = pl.acquire(tmp_path, "previous backend")
    timer = threading.Timer(0.5, holder.release)
    timer.start()
    try:
        lock = pl.acquire(tmp_path, "restarted backend", wait_s=5.0)  # waits, then gets it
        lock.release()
    finally:
        timer.join()


def test_a_holder_that_never_exits_is_refused_after_the_wait(tmp_path: Path):
    holder = pl.acquire(tmp_path, "running backend")
    try:
        with pytest.raises(pl.ProjectsFolderBusy):
            pl.acquire(tmp_path, "second backend", wait_s=0.5)
    finally:
        holder.release()


def test_the_backend_refuses_to_start_with_a_message_when_the_folder_is_held(tmp_path: Path):
    """The desktop app shows this line; it must name the holder and exit with code 5."""
    holder = pl.acquire(tmp_path, "posEye-cli run 4242")
    try:
        env = dict(os.environ, DT_JOBS_DIR=str(tmp_path))
        proc = subprocess.run(
            [sys.executable, "-c", "import orchestrator.main"],
            env=env, capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 5, proc.stderr[-500:]
        assert "posEye cannot start: The projects folder" in proc.stderr
        assert "posEye-cli run 4242" in proc.stderr
    finally:
        holder.release()
