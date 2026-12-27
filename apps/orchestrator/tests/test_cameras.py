"""Solved camera heights against the GPS altitude at each capture time: a bent or tilted path is warned about."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from orchestrator import cameras

START = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
GROUND = 100.0


def _write_project(root: Path, camera_heights: list[float], gps_altitude: float = 153.0, tilt: float = 0.0, spacing: float = 25.0) -> Path:
    """A project whose SRT holds 1 Hz absolute altitude and whose shots carry the solved heights and positions."""
    root.mkdir(parents=True, exist_ok=True)
    seconds = 60
    lines = []
    for i in range(seconds):
        stamp = datetime.fromtimestamp(START.timestamp() + i, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"{i + 1}\n00:00:{i:02d},000 --> 00:00:{i:02d},999\n{stamp},000\nlatitude: 51.0, longitude: -4.0, abs_alt: {gps_altitude:.2f}\n")
    (root / "telemetry.srt").write_text("\n".join(lines), encoding="utf-8")
    features = []
    n = len(camera_heights)
    for i, height in enumerate(camera_heights):
        x = 476000.0 + (i % 6) * spacing  # a grid of cameras across 125 m by default, so a tilt is readable
        y = 4046000.0 + (i // 6) * 25.0 + 1.0
        features.append({"type": "Feature", "properties": {
            "filename": f"frame_{i:04d}.jpg", "capture_time": START.timestamp() + 1 + i,
            "translation": [x, y, height + tilt * (x - 476000.0)]}})
    shots = root / "odm" / "odm_report" / "shots.geojson"
    shots.parent.mkdir(parents=True, exist_ok=True)
    shots.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    return root


def _heights(n: int, offset: float, spread: float, seed: int = 3) -> list[float]:
    rng = np.random.default_rng(seed)
    return list(153.0 + offset + spread * rng.standard_normal(n))


def test_a_path_that_agrees_with_gps_is_not_warned_about(tmp_path):
    project = _write_project(tmp_path, _heights(30, offset=0.0, spread=0.1))
    found = cameras.height_agreement(project)
    assert found["status"] == "ok" and found["message"] is None
    assert found["spreadM"] == pytest.approx(0.1, abs=0.04)


def test_gps_noise_alone_is_not_warned_about(tmp_path):
    project = _write_project(tmp_path, _heights(30, offset=0.0, spread=0.3, seed=7))
    found = cameras.height_agreement(project)
    assert found["status"] == "ok"


def test_a_bent_path_spread_by_metres_is_warned_about_in_plain_words(tmp_path):
    project = _write_project(tmp_path, _heights(30, offset=0.0, spread=1.7, seed=5))
    found = cameras.height_agreement(project)
    assert found["status"] == "warn"
    assert found["spreadM"] == pytest.approx(1.7, abs=0.4)
    shown = float(re.search(r"by ([\d.]+) m", found["message"]).group(1))
    assert shown == pytest.approx(found["spreadM"], abs=0.01) and "bent or tilted" in found["message"]


def test_too_few_cameras_is_unknown_not_ok(tmp_path):
    project = _write_project(tmp_path, [153.0, 153.1, 152.9])
    found = cameras.height_agreement(project)
    assert found["status"] == "unknown" and found["count"] == 3


def test_a_project_without_shots_has_no_camera_check(tmp_path):
    assert cameras.height_agreement(tmp_path) is None


def test_relative_altitude_only_cannot_be_compared(tmp_path):
    project = _write_project(tmp_path, _heights(30, offset=0.0, spread=0.1))
    text = (project / "telemetry.srt").read_text(encoding="utf-8").replace("abs_alt", "rel_alt")
    (project / "telemetry.srt").write_text(text, encoding="utf-8")
    assert cameras.height_agreement(project)["status"] == "unknown"


def test_the_tilt_is_read_across_a_wide_footprint(tmp_path):
    wide = _write_project(tmp_path / "wide", _heights(30, offset=0.0, spread=0.05), tilt=0.002)
    tilt_x, tilt_y = cameras.height_agreement(wide)["tiltMPerM"]
    assert tilt_x == pytest.approx(0.002, abs=0.001) and abs(tilt_y) < 0.001


def test_the_tilt_is_not_read_from_a_narrow_footprint(tmp_path):
    narrow = _write_project(tmp_path / "narrow", _heights(30, offset=0.0, spread=0.05), tilt=0.002, spacing=2.0)
    assert cameras.height_agreement(narrow)["tiltMPerM"] is None  # under 30 m across in x, so a slope cannot be read


def test_a_flight_with_real_climbs_and_descents_is_not_warned_about(tmp_path):
    # A flight that climbs 20 m and comes back down: solved heights follow GPS through every change, so the spread stays small.
    project = tmp_path / "climb"
    project.mkdir()
    profile = lambda i: 153.0 + 20.0 * np.sin(np.pi * i / 60.0)  # 1 Hz altitude over 60 s
    lines = []
    for i in range(60):
        stamp = datetime.fromtimestamp(START.timestamp() + i, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"{i + 1}\n00:00:{i:02d},000 --> 00:00:{i:02d},999\n{stamp},000\nlatitude: 51.0, longitude: -4.0, abs_alt: {profile(i):.2f}\n")
    (project / "telemetry.srt").write_text("\n".join(lines), encoding="utf-8")
    rng = np.random.default_rng(11)
    features = []
    for i in range(30):
        t = 1 + 2 * i
        height = profile(t) + 0.05 * rng.standard_normal()
        features.append({"type": "Feature", "properties": {"filename": f"frame_{i:04d}.jpg", "capture_time": START.timestamp() + t,
                         "translation": [476000.0 + (i % 6) * 25.0, 4046000.0 + (i // 6) * 25.0, height]}})
    shots = project / "odm" / "odm_report" / "shots.geojson"
    shots.parent.mkdir(parents=True)
    shots.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    found = cameras.height_agreement(project)
    assert found["status"] == "ok" and found["spreadM"] < 0.2
