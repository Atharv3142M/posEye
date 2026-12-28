"""Flight replay: every frame the engine was given or left out, in step with the flight path. Read-only.

Each row comes from the project's frame record (the manifest's frames section). A kept frame also has its picture and the
camera the engine placed; a dropped frame has only its time and the reason. Positions come from the flight telemetry
at the frame's time, so a dropped frame still has a place on the path. Without a position on Earth only time and outcome
are shown, and nothing is placed on a map or in 3D.
"""
from __future__ import annotations

import bisect
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from pipeline.srt import parse_srt
from rasterio.warp import transform as reproject

from orchestrator.geomap import GEOGRAPHIC, MapUnavailable, _solved_cameras, _telemetry, project_grid

MAX_OFFSET_S = 1.5  # the same tolerance the extraction uses to match a frame to a telemetry sample
FRAME_NAME = re.compile(r"image_\d{6}\.jpg")  # the names extraction gives kept frames; nothing else is served
REASONS = {
    "kept": "Kept: sharp enough, and the picture had moved on from the last kept frame.",
    "blurred": "Dropped: too blurry.",
    "little-movement": "Dropped: the picture had barely moved since the last kept frame.",
    "unreadable": "Dropped: the frame could not be read.",
}


class ReplayUnavailable(RuntimeError):
    """The project has no frame record to replay; the text says why."""


def _track_index(srt_path: Path | None) -> tuple[list[float], list[Any]] | None:
    """Sorted sample starts with their samples that carry a position, for finding the position at a time."""
    if srt_path is None:
        return None
    placed = [s for s in parse_srt(srt_path) if s.latitude is not None and s.longitude is not None]
    if not placed:
        return None
    return [s.t_start for s in placed], placed


def _position_at(index: tuple[list[float], list[Any]], t: float) -> tuple[float, float] | None:
    """Longitude and latitude of the telemetry sample at time t, within the tolerance; None when there is none."""
    starts, placed = index
    i = bisect.bisect_right(starts, t) - 1
    for j in (i, i + 1):
        if 0 <= j < len(placed):
            sample = placed[j]
            if sample.t_start - MAX_OFFSET_S <= t <= sample.t_end + MAX_OFFSET_S:
                return sample.longitude, sample.latitude
    return None


def describe_replay(work_dir: Path, manifest: dict[str, Any] | None, *, srt_path: Path | None, georeferenced: bool) -> dict[str, Any]:
    samples = ((manifest or {}).get("frames") or {}).get("samples") or []
    if not samples:
        raise ReplayUnavailable("This project has no record of which frames were kept, so it cannot be replayed.")

    crs = cameras = index = None
    notice = None
    if georeferenced:
        try:
            crs, _, _ = project_grid(work_dir)
        except MapUnavailable:
            crs = None
        telemetry = _telemetry(work_dir, srt_path, ((manifest.get("inputs") or {}).get("telemetry") or {}).get("sha256"))
        index = _track_index(telemetry) if telemetry else None
        cameras = _solved_cameras(work_dir) if crs is not None else {}
        if crs is None:
            notice = "The project's coordinate system is unknown, so positions are not shown. Only time and outcome are."
        elif index is None:
            notice = "No flight telemetry is kept for this project, so only the camera positions of kept frames are shown."
    else:
        notice = "This project has no position on Earth, so the replay shows time and frame outcome only. Nothing is placed on the map or in 3D."

    rows = []
    for sample in samples:
        t = sample.get("timeS")
        outcome = sample.get("outcome")
        name = sample.get("file") if outcome == "kept" else None
        row: dict[str, Any] = {
            "index": sample.get("index"),
            "timeS": round(float(t), 4) if isinstance(t, (int, float)) and math.isfinite(t) else None,
            "outcome": outcome,
            "reason": REASONS.get(outcome, "Dropped."),
            "sharpness": sample.get("sharpness"),
            "movement": sample.get("movement"),
            "name": name if name and FRAME_NAME.fullmatch(name) else None,
            "gps": None, "solved": None, "height": None,
        }
        if crs is not None and index is not None and row["timeS"] is not None:
            lon_lat = _position_at(index, row["timeS"])
            if lon_lat is not None:
                xs, ys = reproject(GEOGRAPHIC, crs, [lon_lat[0]], [lon_lat[1]])
                if math.isfinite(xs[0]) and math.isfinite(ys[0]):
                    row["gps"] = [xs[0], ys[0]]
        camera = (cameras or {}).get(name) if name else None
        if camera:
            row["solved"], row["height"] = camera["solved"], camera["height"]
        rows.append(row)

    times = [r["timeS"] for r in rows if r["timeS"] is not None]
    return {
        "georeferenced": bool(georeferenced and crs is not None),
        "notice": notice,
        "duration": max(times) if times else None,
        "counts": dict(Counter(r["outcome"] for r in rows)),
        "samples": rows,
    }
