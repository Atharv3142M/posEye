"""Estimates the ground a flight will picture, before any processing, from its telemetry.

Each telemetry sample with a position and a height gives a square of ground under the camera. The square's side comes
from the height and an assumed horizontal field of view, because the lens is not known until the frames are processed.
The estimate is an estimate: it is shown as one, and it is not used to judge the measurements.
"""
from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np

from pipeline.srt import TelemetrySample

ASSUMED_HFOV_DEG = 84.0  # a common wide-angle field of view; stated in the result, not measured
MAX_GRID = 2000  # cells per side; a larger site is drawn on coarser cells
MIN_CELL_M = 0.5


def estimate(samples: Iterable[TelemetrySample], *, hfov_deg: float = ASSUMED_HFOV_DEG) -> dict[str, Any] | None:
    """Ground covered by the pictures, in square metres, with the share of the flown area that it covers.

    None when fewer than two samples have a position and a height above the ground."""
    rows = [s for s in samples if s.latitude is not None and s.longitude is not None and s.relative_altitude
            and s.relative_altitude > 0]
    if len(rows) < 2:
        return None
    lat0 = math.radians(sum(s.latitude for s in rows) / len(rows))
    x = np.array([(s.longitude) * math.cos(lat0) * 111320.0 for s in rows])
    y = np.array([s.latitude * 110574.0 for s in rows])
    half = np.array([s.relative_altitude * math.tan(math.radians(hfov_deg) / 2) for s in rows])
    x0, x1 = (x - half).min(), (x + half).max()
    y0, y1 = (y - half).min(), (y + half).max()
    cell = max(MIN_CELL_M, (x1 - x0) / MAX_GRID, (y1 - y0) / MAX_GRID)
    nx, ny = math.ceil((x1 - x0) / cell), math.ceil((y1 - y0) / cell)
    grid = np.zeros((ny, nx), dtype=bool)
    for cx, cy, h in zip(x, y, half):
        i0, i1 = int((cy - h - y0) / cell), min(ny, math.ceil((cy + h - y0) / cell))
        j0, j1 = int((cx - h - x0) / cell), min(nx, math.ceil((cx + h - x0) / cell))
        grid[max(0, i0):i1, max(0, j0):j1] = True
    covered = float(grid.sum()) * cell * cell
    return {
        "areaM2": round(covered, 1),
        "samples": len(rows),
        "assumedHorizontalFovDeg": hfov_deg,
        "cellM": round(cell, 2),
        "confidence": "estimate from the telemetry before processing; the field of view is assumed, not measured",
    }
