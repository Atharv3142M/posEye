"""FlightProof regression fixtures: synthetic flights with known truth, and the semantics the report must keep.

Synthetic inputs only, so there is no licence or consent question. Real clips with independent checkpoints are
recorded separately in the benchmark notes and are not copied here.
"""
from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from orchestrator import bundle, cameras, eligibility, verify
from orchestrator.manifest import MANIFEST_FILE, SCHEMA, fingerprint, read_project_manifest
from pipeline import capture_check

SPREAD = [{"id": f"CP{i}", "x": x, "y": y, "error3D": 0.1} for i, (x, y) in enumerate([(0, 0), (100, 0), (0, 100), (100, 100), (50, 50), (20, 80)])]
START = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
GROUND = 153.0
X0, Y0, SPACING = 476000.0, 4046000.0, 25.0


def _flight(root: Path, n: int, tilt: float = 0.0, noise: float = 0.0, gps_altitude: float = GROUND, seed: int = 7) -> Path:
    """Cameras on a 6 by n/6 grid. Their known height is GROUND + tilt * (x - X0) + noise; the SRT holds gps_altitude."""
    rng = np.random.default_rng(seed)
    root.mkdir(parents=True, exist_ok=True)
    lines = []
    for i in range(60):
        stamp = datetime.fromtimestamp(START.timestamp() + i, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"{i + 1}\n00:00:{i:02d},000 --> 00:00:{i:02d},999\n{stamp},000\n"
                     f"latitude: 51.0, longitude: -4.0, abs_alt: {gps_altitude:.2f}\n")
    (root / "telemetry.srt").write_text("\n".join(lines), encoding="utf-8")
    features = []
    for i in range(n):
        x = X0 + (i % 6) * SPACING
        y = Y0 + (i // 6) * SPACING + 1.0
        z = GROUND + tilt * (x - X0) + (noise * rng.standard_normal() if noise else 0.0)
        features.append({"type": "Feature", "properties": {
            "filename": f"frame_{i:04d}.jpg", "capture_time": START.timestamp() + 1 + i, "translation": [x, y, z]}})
    shots = root / "odm" / "odm_report" / "shots.geojson"
    shots.parent.mkdir(parents=True, exist_ok=True)
    shots.write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
    return root


GOOD_CHECKS = {"count": 30, "rmsX": 0.1, "rmsY": 0.1, "rmsZ": 0.2, "rmsXY": 0.14, "rms3D": 0.25, "max3D": 0.4}


def test_known_tilt_is_found_and_withholds_every_metric_value(tmp_path):
    project = _flight(tmp_path / "tilted", 36, tilt=0.05)  # 0.05 m per m over 125 m: about 6 m across the site
    heights = cameras.height_agreement(project)
    assert heights["status"] == "warn"
    assert heights["tiltMPerM"][0] == pytest.approx(0.05, abs=0.005)
    result = eligibility.assess(georeferenced=True, checkpoints=GOOD_CHECKS, checkpoint_problem=False, checkpoint_points=SPREAD,
                                heights=heights, gps=None, coverage=None)
    assert result["overall"] == eligibility.INVALID
    assert set(result["measurements"].values()) == {eligibility.INVALID}


def test_a_flat_flight_with_noise_under_the_limit_keeps_its_checked_status(tmp_path):
    project = _flight(tmp_path / "flat", 36, noise=0.1)
    heights = cameras.height_agreement(project)
    assert heights["status"] == "ok"
    result = eligibility.assess(georeferenced=True, checkpoints=GOOD_CHECKS, checkpoint_problem=False, checkpoint_points=SPREAD,
                                heights=heights, gps=None, coverage={"fractionOfBounds": 0.9})
    assert result["overall"] == eligibility.VALIDATED


def test_a_constant_altitude_offset_is_not_read_as_a_bent_path(tmp_path):
    # A relative altitude in the SRT disagrees with the camera heights by one constant. That is not a bend, so the
    # camera check stays ok and reports the offset as the median. The "No real elevations" preflight warning covers it.
    project = _flight(tmp_path / "relative", 36, gps_altitude=18.0)
    heights = cameras.height_agreement(project)
    assert heights["status"] == "ok"
    assert heights["medianM"] == pytest.approx(GROUND - 18.0, abs=0.01)


def test_no_gps_input_is_relative_whatever_the_checks_say():
    result = eligibility.assess(georeferenced=False, checkpoints=GOOD_CHECKS, checkpoint_problem=False, checkpoint_points=SPREAD,
                                heights={"status": "ok"}, gps={"count": 30, "beyondThresholdCount": 0},
                                coverage={"fractionOfBounds": 1.0})
    assert result["overall"] == eligibility.RELATIVE
    assert set(result["measurements"].values()) == {eligibility.RELATIVE}


def test_low_overlap_keeps_volumes_unverified_and_says_why():
    result = eligibility.assess(georeferenced=True, checkpoints=GOOD_CHECKS, checkpoint_problem=False, checkpoint_points=SPREAD,
                                heights={"status": "ok"}, gps=None, coverage={"fractionOfBounds": 0.2})
    assert result["measurements"]["volume"] == eligibility.UNVERIFIED
    assert result["measurements"]["distance"] == eligibility.VALIDATED
    assert any("Less than half" in r for r in result["reasons"])


def test_variable_frame_rate_and_a_gap_are_both_warned_about():
    result = capture_check.assess(video={"durationS": 90.0}, timing={"variableFrameRate": True},
                                  telemetry={"positions": 100, "longestGapS": 12.0},
                                  sharpness=[300.0] * 20, blur_threshold=40.0, movement=[0.1] * 20)
    warned = {c["id"] for c in result["checks"] if c["status"] == "warn"}
    assert warned == {"frame-rate", "gps-gap"}


def test_a_repeat_run_with_an_output_changed_later_is_detected(tmp_path):
    work = tmp_path / "run"
    work.mkdir()
    (work / "model.glb").write_bytes(b"first run")
    manifest = {"schema": SCHEMA, "schemaVersion": 1, "recordedBy": "run",
                "outputs": [{"name": "model.glb", **fingerprint(work / "model.glb")}]}
    (work / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
    assert verify.verify(work)["result"] == "ok"
    (work / "model.glb").write_bytes(b"second run")  # same name, edited after it was made
    report = verify.verify(work)
    assert report["result"] == "changed"
    assert report["outputs"][0]["status"] == "modified"


def test_an_older_manifest_without_the_new_sections_still_reads_and_verifies(tmp_path):
    work = tmp_path / "old"
    work.mkdir()
    (work / "all.zip").write_bytes(b"archive")
    old = {"schema": SCHEMA, "schemaVersion": 1, "recordedBy": "earlier version", "name": "Old",
           "outputs": [{"name": "all.zip", **fingerprint(work / "all.zip")}]}
    (work / MANIFEST_FILE).write_text(json.dumps(old), encoding="utf-8")
    assert read_project_manifest(work / MANIFEST_FILE)["recordedBy"] == "earlier version"
    assert verify.verify(work)["result"] == "ok"
    redacted, _ = bundle.redact(old, set(bundle.CATEGORIES))
    assert "captureCheck" not in redacted and "alignment" not in redacted


def test_sharing_a_record_never_changes_the_original_manifest(tmp_path):
    work = tmp_path / "keep"
    work.mkdir()
    original = json.dumps({"schema": SCHEMA, "schemaVersion": 1, "name": "Keep me", "outputs": []})
    (work / MANIFEST_FILE).write_text(original, encoding="utf-8")
    bundle.write_bundle(work, tmp_path / "share.zip", set(bundle.CATEGORIES))
    assert (work / MANIFEST_FILE).read_text(encoding="utf-8") == original
    with zipfile.ZipFile(tmp_path / "share.zip") as z:
        assert "Keep me" not in z.read("manifest.json").decode("utf-8")
