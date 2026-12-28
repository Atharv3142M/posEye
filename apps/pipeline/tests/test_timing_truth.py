"""Frame times on a variable-frame-rate clip, and orientation of a rotated clip, checked against known truth."""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from pipeline.extract import _run_ffmpeg
from pipeline.ffmpeg import generator_ffmpeg, ffmpeg_for_tests, resolve_ffmpeg
from pipeline.probe import probe_video

pytestmark = pytest.mark.skipif(ffmpeg_for_tests() is None, reason="needs ffmpeg (FFMPEG_PATH or PATH)")

# Each still is a solid colour, shown for a stated time on the timeline. Colours are unmistakable after JPEG.
COLOURS = {"red": (0, 0, 255), "green": (0, 255, 0), "blue": (255, 0, 0), "white": (255, 255, 255)}  # BGR
TIMELINE = [("red", 1.0), ("green", 0.5), ("blue", 2.0), ("white", 0.5)]  # (colour, seconds on screen)


def _colour_at(t: float) -> str:
    start = 0.0
    for name, seconds in TIMELINE:
        if start <= t < start + seconds:
            return name
        start += seconds
    return TIMELINE[-1][0]


def _build_vfr_clip(folder: Path) -> Path:
    for name, _ in TIMELINE:
        img = np.zeros((240, 320, 3), np.uint8)
        img[:] = COLOURS[name]
        cv2.imwrite(str(folder / f"{name}.png"), img)
    # Concat durations are per still; the last one is repeated so the final duration is honoured.
    body = "\n".join(f"file '{n}.png'\nduration {s}" for n, s in TIMELINE)
    (folder / "list.txt").write_text(body + f"\nfile '{TIMELINE[-1][0]}.png'\n", encoding="utf-8")
    out = folder / "vfr.mp4"
    subprocess.run(
        [generator_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(folder / "list.txt"), "-vf", "format=yuv420p", "-fps_mode", "vfr", str(out)],
        check=True,
    )
    return out


def _mean_colour(path: Path) -> str:
    img = cv2.imread(str(path)).astype(float)
    b, g, r = img.reshape(-1, 3).mean(axis=0)
    if min(r, g, b) > 200:
        return "white"
    return max({"red": r, "green": g, "blue": b}.items(), key=lambda kv: kv[1])[0]


def test_stills_on_a_variable_rate_clip_show_the_moment_they_are_timed_for(tmp_path: Path):
    clip = _build_vfr_clip(tmp_path)
    fps = 2.0
    out = tmp_path / "frames"
    out.mkdir()
    _run_ffmpeg(resolve_ffmpeg(), clip, out / "frame_%06d.jpg", fps, 95)

    stills = sorted(out.glob("frame_*.jpg"))
    assert len(stills) >= 7
    checked = 0
    for index, still in enumerate(stills):
        t = index / fps  # the time extract.py assigns this still
        # Skip the stills that fall on a colour change: their side is decided by ffmpeg's rounding, not by timing.
        boundaries, acc = [], 0.0
        for _, s in TIMELINE:
            acc += s
            boundaries.append(acc)
        if any(abs(t - b) < 1e-6 for b in boundaries):
            continue
        assert _mean_colour(still) == _colour_at(t), f"still {index + 1} at {t}s shows the wrong moment"
        checked += 1
    assert checked >= 5


def test_a_rotated_clip_gives_upright_stills(tmp_path: Path):
    clip = _build_vfr_clip(tmp_path)
    rotated = tmp_path / "rotated.mp4"
    subprocess.run(
        [generator_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-display_rotation", "90", "-i", str(clip),
         "-c", "copy", str(rotated)],
        check=True,
    )
    info = probe_video(rotated)
    assert info.rotation == 90.0
    out = tmp_path / "frames"
    out.mkdir()
    _run_ffmpeg(resolve_ffmpeg(), rotated, out / "frame_%06d.jpg", 2.0, 95)
    still = next(out.glob("frame_*.jpg"))
    h, w = cv2.imread(str(still)).shape[:2]
    assert (w, h) == (240, 320), "the displayed picture is portrait; stills must match what the drone shows"
