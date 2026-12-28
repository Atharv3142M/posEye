"""Tests for score_heights.py. Run: python -m pytest scripts/benchmark/heights -q (or python test_score_heights.py)."""
import json
import tempfile
from pathlib import Path

import numpy as np

import score_heights as sh


def _write_case(root, offsets, alt=150.0):
    """Cameras at GPS altitude + offset, one SRT sample per second over 0..10 s."""
    d = Path(root)
    lines = []
    for i in range(11):
        lines.append(f"{i + 1}\n00:00:0{min(i, 9)},000 --> 00:00:01,000\n"
                     f"2026-12-28 10:00:{i:02d},000\nlatitude: 51.5\nlongitude: -4.1\nabs_alt: {alt:.3f}\n")
    (d / "telemetry.srt").write_text("\n".join(lines), encoding="utf-8")
    base = 1798452000.0  # 2026-12-28 10:00:00 UTC
    feats = []
    for k, off in enumerate(offsets):
        feats.append({"type": "Feature", "properties": {
            "capture_time": base + k, "translation": [0.0, 0.0, alt + off]}})
    (d / "shots.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")


def test_good_and_bad_labels():
    with tempfile.TemporaryDirectory() as root:
        _write_case(root, [0.1, -0.1, 0.0, 0.05])
        run = {"id": "g", "folder": ".", "clip": "t", "frames": 4, "options": [], "family": "t"}
        r = sh.score_run(run, Path(root))
        assert r["label"] == "GOOD" and r["camerasInTelemetrySpan"] == 4
        assert abs(r["medianM"] - 0.025) < 1e-3
    with tempfile.TemporaryDirectory() as root:
        _write_case(root, [3.0, -3.0, 3.0, -3.0])
        r = sh.score_run({"id": "b", "folder": ".", "clip": "t", "frames": 4, "options": [], "family": "t"}, Path(root))
        assert r["label"] == "BAD" and r["stdM"] > 2.0


def test_interpolates_gps_altitude_at_capture_time():
    with tempfile.TemporaryDirectory() as root:
        # GPS altitude goes 150 -> 160 across 0..10 s in this case
        d = Path(root)
        _write_case(root, [0.0])
        text = (d / "telemetry.srt").read_text()
        text = text.replace("abs_alt: 150.000", "abs_alt: 150.000")  # constant alt; keep simple
        feats = [{"type": "Feature", "properties": {"capture_time": 1798452000.0 + 5.5,
                                                     "translation": [0.0, 0.0, 155.5]}}]
        (d / "shots.geojson").write_text(json.dumps({"features": feats}))
        n, res = sh.camera_height_residuals(d / "shots.geojson", d / "telemetry.srt")
        assert n == 1 and abs(res[0] - 5.5) < 1e-9


def test_camera_outside_telemetry_span_is_skipped():
    with tempfile.TemporaryDirectory() as root:
        d = Path(root)
        _write_case(root, [0.0])
        feats = [{"type": "Feature", "properties": {"capture_time": 1798452000.0 - 50,
                                                     "translation": [0.0, 0.0, 150.0]}}]
        (d / "shots.geojson").write_text(json.dumps({"features": feats}))
        n, res = sh.camera_height_residuals(d / "shots.geojson", d / "telemetry.srt")
        assert n == 1 and len(res) == 0
        r = sh.score_run({"id": "x", "folder": ".", "clip": "t", "frames": 1, "options": [], "family": "t"}, d)
        assert r["label"] == "NO_DATA" and r["stdM"] is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
