"""The capture preflight in the API: measured on the real video, and an override that must say why."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrator.main import app
from pipeline.ffmpeg import generator_ffmpeg, ffmpeg_for_tests, resolve_ffmpeg

pytestmark = pytest.mark.skipif(ffmpeg_for_tests() is None, reason="needs ffmpeg (FFMPEG_PATH or PATH)")


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "flight.mp4"
    subprocess.run([generator_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=10",
                    "-t", "25", "-r", "10", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=120)
    return path


def test_the_preflight_measures_a_real_video_and_says_how_many_frames(video):
    res = TestClient(app).post("/probe/capture", json={"videoPath": str(video)})
    assert res.status_code == 200
    body = res.json()
    assert body["sampledFrames"] == 12 and body["blurThreshold"] == 40.0
    assert body["confidence"].startswith("heuristic")
    assert {c["id"] for c in body["checks"]} >= {"length", "blur", "motion"}


def test_a_missing_video_is_refused_before_any_measuring(tmp_path):
    assert TestClient(app).post("/probe/capture", json={"videoPath": str(tmp_path / "gone.mp4")}).status_code == 400


def test_warnings_without_a_reason_are_refused(video):
    res = TestClient(app).post("/jobs", json={"videoPath": str(video),
                                              "captureCheck": {"warnings": 2, "reason": "  "}})
    assert res.status_code == 400
    assert "Say why" in res.json()["detail"]


def test_the_reason_is_recorded_in_the_manifest(tmp_path):
    from orchestrator.jobs import JobStore

    store = JobStore(tmp_path)
    job = store.create(tmp_path / "video.mp4", capture_check={"checkVersion": 1, "warnings": 2, "reason": "Only flight we have"})
    record = json.loads((job.work_dir / "project_manifest.json").read_text(encoding="utf-8"))
    assert record["captureCheck"] == {"checkVersion": 1, "warnings": 2, "reason": "Only flight we have"}


def test_a_project_without_warnings_records_no_override(tmp_path):
    from orchestrator.jobs import JobStore

    job = JobStore(tmp_path).create(tmp_path / "video.mp4")
    record = json.loads((job.work_dir / "project_manifest.json").read_text(encoding="utf-8"))
    assert "captureCheck" not in record


def test_the_preflight_estimates_the_covered_ground_from_the_telemetry(video, tmp_path):
    lines = []
    for i in range(30):
        lines.append(f"{i + 1}\n00:00:{i:02d},000 --> 00:00:{i + 1:02d},000\n"
                     f"[latitude: 48.{i:04d}] [longitude: 11.000000] [rel_alt: 40.0 abs_alt: 500.0]\n")
    srt = tmp_path / "flight.srt"
    srt.write_text("\n".join(lines), encoding="utf-8")
    body = TestClient(app).post("/probe/capture", json={"videoPath": str(video), "srtPath": str(srt)}).json()
    estimate = body["coverageEstimate"]
    assert estimate["samples"] == 30 and estimate["areaM2"] > 0
    assert estimate["assumedHorizontalFovDeg"] == 84.0
    assert estimate["confidence"].startswith("estimate")
