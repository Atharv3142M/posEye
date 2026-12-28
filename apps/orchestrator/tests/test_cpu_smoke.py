"""CPU-only end-to-end smoke: real ffmpeg extraction, SRT geotagging and GLB conversion. Only the engine is stubbed."""
from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import orchestrator.jobs as jobs_mod
from orchestrator.jobs import JobStore
from orchestrator.nodeodm import TaskInfo
from pipeline.ffmpeg import generator_ffmpeg, ffmpeg_for_tests, resolve_ffmpeg

pytestmark = pytest.mark.skipif(ffmpeg_for_tests() is None, reason="needs ffmpeg (FFMPEG_PATH or PATH)")

OBJ = "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"


def _make_clip(path: Path, seconds: int = 16) -> None:
    subprocess.run(
        [generator_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", f"testsrc2=size=640x480:rate=5:duration={seconds}", "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )


def _make_srt(path: Path, seconds: int = 16) -> None:
    blocks = []
    for i in range(seconds):
        blocks.append(
            f"{i + 1}\n00:00:{i:02d},000 --> 00:00:{i + 1:02d},000\n"
            f"2024-05-01 10:00:{i:02d},000\n"
            f"[latitude: 51.50{i:02d}] [longitude: -0.12{i:02d}] [rel_alt: 30.0 abs_alt: 80.0]\n"
        )
    path.write_text("\n".join(blocks), encoding="utf-8")


class _StubEngine:
    """The only stand-in: accepts the upload and returns a one-triangle OBJ archive."""

    def __init__(self, url=None):
        self.url = url

    def create_task(self, images_dir, options, zip_path=None, name="", extra_files=None):
        self.images = sorted(p.name for p in Path(images_dir).glob("*.jpg"))
        return "stub-task"

    def wait(self, uuid, progress=None, should_stop=None):
        return TaskInfo(uuid, 40, 100.0, "", {})

    def task_info(self, uuid):
        return TaskInfo(uuid, 40, 100.0, "", {})

    def task_output(self, uuid, line=0):
        return []

    def info(self):
        return {}

    def cancel_task(self, uuid):
        return True

    def download_asset(self, uuid, asset, dest):
        with zipfile.ZipFile(dest, "w") as zf:
            zf.writestr("odm_texturing/odm_textured_model_geo.obj", OBJ)
        return dest


def test_video_and_telemetry_become_a_model_on_cpu(tmp_path: Path, monkeypatch, caplog):
    video, srt = tmp_path / "flight.mp4", tmp_path / "flight.srt"
    _make_clip(video)
    _make_srt(srt)
    monkeypatch.setattr(jobs_mod, "NodeODMClient", _StubEngine)

    store = JobStore(tmp_path / "projects")
    job = store.create(video, srt_path=srt)
    store.run_job(job)

    assert "Rejected invalid state transition" not in caplog.text, "a normal run must not log state warnings"
    assert job.stage == "ready", job.error
    assert job.frame_count > 0
    assert job.geotagged == job.frame_count, "every kept still is in the telemetry, so each one must carry a position"
    assert job.glb_path and job.glb_path.is_file()
    assert job.model_stats  # GLB was read back by the validator
