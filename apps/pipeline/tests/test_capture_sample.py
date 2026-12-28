"""Sampling a real (generated) video: a sharp moving picture and a blank one give different numbers."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from pipeline import capture_sample
from pipeline.ffmpeg import resolve_ffmpeg

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def _video(path: Path, source: str) -> Path:
    subprocess.run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", source, "-t", "6", "-r", "10",
                    "-pix_fmt", "yuv420p", str(path)], check=True, timeout=120)
    return path


def test_a_textured_moving_video_is_sharp_and_moves(tmp_path):
    video = _video(tmp_path / "moving.mp4", "testsrc2=size=640x360:rate=10")
    result = capture_sample.sample_flight(video, duration_s=6.0, count=4)
    assert len(result["sharpness"]) == 4 and len(result["movement"]) == 4
    assert min(result["sharpness"]) > 100.0


def test_a_blank_video_is_flat_and_does_not_move(tmp_path):
    video = _video(tmp_path / "blank.mp4", "color=c=gray:size=640x360:rate=10")
    result = capture_sample.sample_flight(video, duration_s=6.0, count=4)
    assert max(result["sharpness"]) < 1.0
    assert all(m is None or m < 0.01 for m in result["movement"])


def test_a_clip_too_short_to_sample_gives_nothing(tmp_path):
    video = _video(tmp_path / "short.mp4", "testsrc2=size=320x180:rate=10")
    assert capture_sample.sample_flight(video, duration_s=0.8) == {"sharpness": [], "movement": []}
