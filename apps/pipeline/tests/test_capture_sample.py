"""Sampling a real (generated) video: a sharp moving picture and a blank one give different numbers."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pipeline import capture_sample
from pipeline.ffmpeg import generator_ffmpeg, ffmpeg_for_tests, resolve_ffmpeg

pytestmark = pytest.mark.skipif(ffmpeg_for_tests() is None, reason="needs ffmpeg (FFMPEG_PATH or PATH)")


def _video(path: Path, source: str) -> Path:
    subprocess.run([generator_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", source, "-t", "6", "-r", "10",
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
    assert capture_sample.sample_flight(video, duration_s=0.8) == {"sharpness": [], "movement": [], "texture": [], "repeats": []}


def test_a_textured_pan_moves_by_the_distance_it_travels(tmp_path):
    """A non-repeating texture panned 120 px a second over 640 px frames: about 0.09 of the width per half second."""
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    rng = np.random.default_rng(3)
    canvas = np.zeros((480, 2400), np.float32)
    for _ in range(3000):
        cv2.circle(canvas, (int(rng.integers(0, 2400)), int(rng.integers(0, 480))), int(rng.integers(3, 25)), float(rng.integers(40, 255)), -1)
    canvas = cv2.normalize(cv2.GaussianBlur(canvas, (0, 0), 1.2), None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    texture = tmp_path / "texture.png"
    cv2.imwrite(str(texture), cv2.cvtColor(canvas, cv2.COLOR_GRAY2BGR))
    video = tmp_path / "pan.mp4"
    subprocess.run([generator_ffmpeg(), "-v", "error", "-y", "-loop", "1", "-i", str(texture), "-t", "6",
                    "-vf", "crop=640:480:x='min(120*t\\,1200)':y=0,format=yuv420p", "-r", "10", str(video)], check=True, timeout=120)
    movement = [m for m in capture_sample.sample_flight(video, 6.0, count=4)["movement"] if m is not None]
    assert movement and all(0.07 < m < 0.11 for m in movement)
