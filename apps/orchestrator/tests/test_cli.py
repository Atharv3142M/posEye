"""posEye-cli: same pipeline as the app, with exit codes and JSON status. Only the engine is stubbed."""
from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest

import orchestrator.cli as cli
import orchestrator.jobs as jobs_mod
from orchestrator.nodeodm import TaskLost

from test_cpu_smoke import _make_clip, _make_srt, _StubEngine

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg on PATH")


class _FailingEngine(_StubEngine):
    def wait(self, uuid, progress=None, should_stop=None):
        raise TaskLost("engine rejected the images")


def _run(argv, monkeypatch=None):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(argv, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_missing_video_is_a_usage_error(tmp_path: Path):
    code, out, err = _run(["run", str(tmp_path / "missing.mp4"), "--projects-dir", str(tmp_path / "p")])
    assert code == cli.EXIT_USAGE
    assert "video not found" in err


def test_missing_srt_is_a_usage_error(tmp_path: Path):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x")
    code, _, err = _run(["run", str(video), "--srt", str(tmp_path / "none.srt"), "--projects-dir", str(tmp_path / "p")])
    assert code == cli.EXIT_USAGE
    assert "SRT not found" in err


def test_unknown_project_is_not_found(tmp_path: Path):
    code, _, err = _run(["status", "abc123", "--projects-dir", str(tmp_path / "p")])
    assert code == cli.EXIT_NOT_FOUND
    assert "no project abc123" in err


def test_refused_when_resources_are_short(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(cli, "_preflight", lambda _d: "only 1.0 GB is free")
    code, _, err = _run(["run", str(video), "--projects-dir", str(tmp_path / "p")])
    assert code == cli.EXIT_REFUSED
    assert "refused" in err


def test_preflight_thresholds_match_the_app():
    from orchestrator import main as app

    assert cli.MIN_FREE_BYTES == app.MIN_FREE_BYTES
    assert cli.MIN_AVAILABLE_RAM_BYTES == app.MIN_AVAILABLE_RAM_BYTES


@needs_ffmpeg
def test_run_to_ready_writes_json_and_status_agrees(tmp_path: Path, monkeypatch):
    video, srt = tmp_path / "flight.mp4", tmp_path / "flight.srt"
    _make_clip(video)
    _make_srt(srt)
    monkeypatch.setattr(jobs_mod, "engine_for_url", _StubEngine)
    projects = tmp_path / "projects"

    code, out, _ = _run(["run", str(video), "--srt", str(srt), "--projects-dir", str(projects), "--json", "--quiet"])
    payload = json.loads(out)
    assert code == cli.EXIT_READY == payload["exitCode"]
    assert payload["stage"] == "ready"
    assert payload["schemaVersion"] == 1 and payload["command"] == "run"
    assert payload["frameCount"] > 0 and payload["geotaggedFrames"] == payload["frameCount"]
    assert Path(payload["model"]).is_file()

    code2, out2, _ = _run(["status", payload["jobId"], "--projects-dir", str(projects), "--json"])
    status = json.loads(out2)
    assert code2 == cli.EXIT_READY
    assert status["command"] == "status" and status["stage"] == "ready" and status["model"] == payload["model"]


@needs_ffmpeg
def test_engine_failure_exits_not_ready_with_error_code(tmp_path: Path, monkeypatch):
    video, srt = tmp_path / "flight.mp4", tmp_path / "flight.srt"
    _make_clip(video)
    _make_srt(srt)
    monkeypatch.setattr(jobs_mod, "engine_for_url", _FailingEngine)

    code, out, _ = _run(["run", str(video), "--srt", str(srt), "--projects-dir", str(tmp_path / "p"), "--json", "--quiet"])
    payload = json.loads(out)
    assert code == cli.EXIT_NOT_READY == payload["exitCode"]
    assert payload["stage"] == "error"
    assert payload["error"] and payload["model"] is None
