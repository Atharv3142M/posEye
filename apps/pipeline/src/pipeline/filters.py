from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np


THUMB_WIDTH = 320
FILTER_VERSION = 2  # raise when the same frames could be judged differently; 1 compared brightness patterns


@dataclass(frozen=True)
class FrameScore:
    path: Path
    sharpness: float
    thumb: np.ndarray


def laplacian_variance(image_bgr: np.ndarray) -> float:
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def thumbnail(image_bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    if width <= THUMB_WIDTH:
        return gray
    return cv2.resize(gray, (THUMB_WIDTH, round(height * THUMB_WIDTH / width)), interpolation=cv2.INTER_AREA)


def image_movement(a: np.ndarray, b: np.ndarray) -> float | None:
    """Median distance the picture content moved from a to b, as a share of the frame width.

    None when too few details can be followed: the views are too different or have no texture.
    """
    corners = cv2.goodFeaturesToTrack(a, 300, 0.01, 8)
    if corners is None:
        return None
    ahead, found, _ = cv2.calcOpticalFlowPyrLK(a, b, corners, None, winSize=(21, 21), maxLevel=4)
    back, returned, _ = cv2.calcOpticalFlowPyrLK(b, a, ahead, None, winSize=(21, 21), maxLevel=4)
    # A detail counts only if following it back lands where it started.
    drift = np.linalg.norm((corners - back).reshape(-1, 2), axis=1)
    good = (found.ravel() == 1) & (returned.ravel() == 1) & (drift < 1)
    if good.sum() < 12:
        return None
    moved = np.linalg.norm((ahead - corners).reshape(-1, 2)[good], axis=1)
    return float(np.median(moved)) / a.shape[1]


def score_frames(
    paths: list[Path],
    on_progress: Callable[[int, int], None] | None = None,
) -> list[FrameScore]:
    scores: list[FrameScore] = []
    total = len(paths)
    for i, path in enumerate(paths, start=1):
        image = cv2.imread(str(path))
        if image is None:
            continue
        scores.append(FrameScore(path, laplacian_variance(image), thumbnail(image)))
        if on_progress and (i % 10 == 0 or i == total):
            on_progress(i, total)
    return scores


def select_frames(
    scores: list[FrameScore],
    *,
    blur_threshold: float,
    min_movement: float = 0.02,
    movements: dict[Path, float | None] | None = None,
) -> list[FrameScore]:
    """Drop blurry frames, then frames whose picture has barely moved since the last kept one.

    movements, when given, receives the movement measured for each compared frame.
    """
    kept: list[FrameScore] = []
    for score in scores:
        if score.sharpness < blur_threshold:
            continue
        if kept:
            moved = image_movement(kept[-1].thumb, score.thumb)
            if movements is not None:
                movements[score.path] = moved
            if moved is not None and moved < min_movement:
                continue
        kept.append(score)
    return kept
