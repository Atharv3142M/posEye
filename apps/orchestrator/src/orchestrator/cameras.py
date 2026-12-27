"""Solved camera heights against the GPS altitude at the same moment, after processing.

The engine can return a camera path that is bent or tilted although its frames are good: the same 30 frames gave a path that
agreed with GPS to 0.07 m in one run and spread by 1.7 m in another, and the model then tilts by up to several metres.
Nothing else in the project shows this, so the check runs on any finished project that still holds its shots and telemetry
(or its frames), including projects made before this check existed.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from pipeline.exif import read_gps_exif

SPREAD_WARN_M = 0.5  # the spread of camera height minus GPS altitude above which the path is taken as bent or tilted
# Measured on the runs in /mnt/project-files/v1.2-check/height-cause: good paths spread 0.07 to 0.13 m, bad ones 1.72 to 1.80 m.
# GPS altitude noise alone is inside the good range, so a path is only flagged when its spread is several times that.
MIN_CAMERAS = 5
TILT_MIN_SPAN_M = 30.0  # the cameras must spread this far in both directions before a tilt is read
TELEMETRY_FILE = "telemetry.srt"  # the copy a run keeps; see geomap
_ABS = re.compile(r"abs_alt:\s*(-?[\d.]+)")
_STAMP = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d{3})")


def _srt_altitudes(path: Path) -> tuple[np.ndarray, np.ndarray] | None:
    """Times (UTC seconds) and absolute altitudes from a DJI SRT. None when the file has no absolute altitude."""
    times, alts = [], []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8", errors="ignore")):
        stamp, altitude = _STAMP.search(block), _ABS.search(block)
        if not stamp or not altitude:
            continue
        moment = datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        times.append(moment + int(stamp.group(2)) / 1000)
        alts.append(float(altitude.group(1)))
    if len(times) < 2:
        return None
    return np.array(times), np.array(alts)


def _shots(work_dir: Path) -> list[dict[str, Any]]:
    path = next(iter(sorted((work_dir / "odm").rglob("shots.geojson"))), None)
    if path is None:
        return []
    try:
        features = json.loads(path.read_text(encoding="utf-8"))["features"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    shots = []
    for feature in features:
        props = feature.get("properties") or {}
        try:
            x, y, z = (float(v) for v in props["translation"])
        except (KeyError, TypeError, ValueError):
            continue
        if not all(map(math.isfinite, (x, y, z))):
            continue
        shots.append({"name": str(props.get("filename", "")), "time": props.get("capture_time"), "x": x, "y": y, "z": z})
    return shots


def _gps_altitude(shot: dict[str, Any], srt: tuple[np.ndarray, np.ndarray] | None, frames: Path) -> float | None:
    """The absolute altitude at the shot's capture time from the SRT, else from the frame's own EXIF."""
    time = shot["time"]
    if srt is not None and isinstance(time, (int, float)) and srt[0][0] <= time <= srt[0][-1]:
        return float(np.interp(time, srt[0], srt[1]))
    path = frames / shot["name"]
    if path.is_file():
        try:
            _, _, altitude = read_gps_exif(path)
        except Exception:  # a damaged frame says nothing about the others
            return None
        if altitude is not None and math.isfinite(altitude):
            return float(altitude)
    return None


def height_agreement(work_dir: Path) -> dict[str, Any] | None:
    """Camera height minus GPS altitude over the cameras both know. None when the project has no camera positions."""
    shots = _shots(work_dir)
    if not shots:
        return None
    telemetry = work_dir / TELEMETRY_FILE
    srt = None
    if telemetry.is_file():
        try:
            srt = _srt_altitudes(telemetry)
        except (OSError, ValueError):
            srt = None
    frames = work_dir / "extract" / "frames"
    rows = []
    for shot in shots:
        altitude = _gps_altitude(shot, srt, frames)
        if altitude is not None:
            rows.append((shot["z"] - altitude, shot["x"], shot["y"]))
    if len(rows) < MIN_CAMERAS:
        return {"status": "unknown", "count": len(rows), "thresholdM": SPREAD_WARN_M,
                "reason": f"Only {len(rows)} cameras have a solved height and a GPS altitude; at least {MIN_CAMERAS} are needed."}

    data = np.array(rows)
    diff = data[:, 0]
    x = data[:, 1] - data[:, 1].mean()
    y = data[:, 2] - data[:, 2].mean()
    spread = float(np.std(diff))
    # The tilt is fitted without the cameras that stray from the plane, so one bent stretch does not read as a slope.
    keep = np.ones(diff.size, dtype=bool)
    design = np.column_stack([np.ones_like(x), x, y])
    for _ in range(6):
        coef = np.linalg.lstsq(design[keep], diff[keep], rcond=None)[0]
        residual = diff - design @ coef
        scale = max(1.4826 * float(np.median(np.abs(residual[keep]))), 0.02)
        keep = np.abs(residual) <= 3 * scale
    flagged = spread > SPREAD_WARN_M
    return {
        "status": "warn" if flagged else "ok", "count": len(rows), "thresholdM": SPREAD_WARN_M,
        "medianM": round(float(np.median(diff)), 3), "spreadM": round(spread, 3),
        # A slope is only read where the cameras spread across the site; along a single flight line it is not defined.
        "tiltMPerM": [round(float(coef[1]), 4), round(float(coef[2]), 4)] if min(np.ptp(data[:, 1]), np.ptp(data[:, 2])) >= TILT_MIN_SPAN_M else None,
        "message": (
            f"The solved camera heights differ from GPS by {spread:.2f} m (spread) across {len(rows)} cameras. The camera path may be "
            "bent or tilted, so the model may be shifted over the site. Check the 3D view and the checkpoints, and do not compare "
            "its volumes with another project before that is resolved.") if flagged else None,
    }
