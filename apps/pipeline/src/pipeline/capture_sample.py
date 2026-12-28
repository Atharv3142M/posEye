"""Measures the numbers the capture preflight needs from a few pairs of frames across the flight.

Each sample is one frame and a second frame `gap_s` later, both small and in grey. Sharpness comes from the first frame.
Movement comes from the pair, with the same measure the frame filter uses. Frames are read with FFmpeg, so the video is
never fully decoded and nothing is written to disk.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from pipeline.ffmpeg import resolve_ffmpeg
from pipeline.filters import image_movement, laplacian_variance

SAMPLE_WIDTH = 640  # the frame filter judges pictures at this width too
DEFAULT_COUNT = 12
DEFAULT_GAP_S = 0.5


class SampleError(RuntimeError):
    """A frame could not be read. The message says where, so the person can check the file."""


def _grab(ffmpeg: str, video: Path, at_s: float) -> np.ndarray:
    command = [ffmpeg, "-v", "error", "-ss", f"{at_s:.3f}", "-i", str(video), "-frames:v", "1",
               "-vf", f"scale={SAMPLE_WIDTH}:-2", "-f", "image2pipe", "-vcodec", "png", "pipe:1"]
    done = subprocess.run(command, capture_output=True, timeout=60, check=False)
    image = cv2.imdecode(np.frombuffer(done.stdout, dtype=np.uint8), cv2.IMREAD_COLOR) if done.stdout else None
    if image is None:
        raise SampleError(f"No frame could be read at {at_s:.1f} s.")
    return image


def sample_flight(video: str | Path, duration_s: float, *, count: int = DEFAULT_COUNT, gap_s: float = DEFAULT_GAP_S,
                  should_stop: Callable[[], bool] | None = None) -> dict[str, list]:
    """Sharpness of `count` frames spread over the middle of the flight, and the movement between each frame and the next one."""
    if duration_s <= gap_s * 2:
        return {"sharpness": [], "movement": []}
    ffmpeg = resolve_ffmpeg()
    path = Path(video)
    starts = np.linspace(0.05 * duration_s, 0.95 * duration_s - gap_s, count)
    sharpness: list[float] = []
    movement: list[float | None] = []
    for start in starts:
        if should_stop and should_stop():
            break
        first = _grab(ffmpeg, path, float(start))
        second = _grab(ffmpeg, path, float(start) + gap_s)
        sharpness.append(laplacian_variance(first))
        movement.append(image_movement(cv2.cvtColor(first, cv2.COLOR_BGR2GRAY), cv2.cvtColor(second, cv2.COLOR_BGR2GRAY)))
    return {"sharpness": sharpness, "movement": movement}
