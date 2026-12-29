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
REPEAT_MEAN_DIFF = 1.0  # grey levels (0-255) on average; a pair closer than this is the same picture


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
    """Sharpness and texture of `count` frames spread over the middle of the flight, the movement between each frame
    and the next one, and whether that next frame repeats the first one."""
    if duration_s <= gap_s * 2:
        return {"sharpness": [], "movement": [], "texture": [], "repeats": []}
    ffmpeg = resolve_ffmpeg()
    path = Path(video)
    starts = np.linspace(0.05 * duration_s, 0.95 * duration_s - gap_s, count)
    sharpness: list[float] = []
    movement: list[float | None] = []
    texture: list[float] = []
    repeats: list[bool] = []
    for start in starts:
        if should_stop and should_stop():
            break
        first = _grab(ffmpeg, path, float(start))
        second = _grab(ffmpeg, path, float(start) + gap_s)
        grey_a = cv2.cvtColor(first, cv2.COLOR_BGR2GRAY)
        grey_b = cv2.cvtColor(second, cv2.COLOR_BGR2GRAY)
        sharpness.append(laplacian_variance(first))
        texture.append(float(np.std(grey_a)))
        repeats.append(float(np.mean(cv2.absdiff(grey_a, grey_b))) < REPEAT_MEAN_DIFF)
        movement.append(image_movement(grey_a, grey_b))
    return {"sharpness": sharpness, "movement": movement, "texture": texture, "repeats": repeats}
