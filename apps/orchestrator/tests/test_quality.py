"""The quality summary: its numbers come from the engine and the frames, and its warnings say what they do not show."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from orchestrator import quality

ROOT = Path(__file__).parent / "fixtures"
UTM52N = "EPSG:32652"


def _job(work: Path, **over) -> SimpleNamespace:
    base = dict(id="p1", name="Field <b>1</b>", work_dir=work, is_georeferenced=True, preset="fast", duration_s=120.0,
                resumes=[], accuracy={}, gcp={}, engine={})
    return SimpleNamespace(**{**base, **over})


@pytest.fixture
def odm(tmp_path: Path) -> Path:
    out = tmp_path / "odm"
    (out / "odm_report").mkdir(parents=True)
    shutil.copy(ROOT / "odm_3.6.2" / "shots.geojson", out / "odm_report" / "shots.geojson")
    # The key is the camera name the engine's shots use, here the one of the odm_3.6.2 fixture.
    model = next(iter(json.loads((ROOT / "checkpoints" / "cameras.json").read_text(encoding="utf-8")).values()))
    (out / "cameras.json").write_text(json.dumps({"  3840 2160 brown 0.85": {**model, "width": 3840, "height": 2160}}), encoding="utf-8")
    return out


def _ortho(path: Path, opaque_fraction: float = 1.0) -> None:
    """A 4-band picture whose left part has no picture; alpha 0 marks the empty part."""
    path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 400, 200
    data = np.full((4, height, width), 120, np.uint8)
    data[3, :, : int(width * (1 - opaque_fraction))] = 0
    with rasterio.open(path, "w", driver="GTiff", width=width, height=height, count=4, dtype="uint8", crs=UTM52N,
                       transform=from_origin(300000, 4000000, 0.5, 0.5), photometric="RGB", alpha="YES") as dst:
        dst.write(data)


def _frames(*offsets: float | None) -> list[dict]:
    return [{"name": f"f{i}", "gps": [0, 0], "solved": [0, 0] if o is not None else None, "offsetM": o} for i, o in enumerate(offsets)]


def test_html_escapes_the_project_name(odm, tmp_path):
    report = quality.build(_job(tmp_path), {"frames": None, "outputs": []}, None)
    assert "<b>" not in quality.render_html(report)
    assert "Field &lt;b&gt;1&lt;/b&gt;" in quality.render_html(report)


def test_cameras_further_than_the_benchmark_limit_are_warned_about(odm, tmp_path):
    report = quality.build(_job(tmp_path), {"frames": None, "outputs": []}, _frames(0.4, 1.0, 9.5, 14.0))
    assert report["gpsAgreement"]["beyondThresholdCount"] == 2
    assert report["gpsAgreement"]["maxM"] == 14.0
    assert any("2 of 4 cameras lie more than 6 m" in w for w in report["warnings"])


def test_cameras_close_to_gps_raise_no_drift_warning(odm, tmp_path):
    report = quality.build(_job(tmp_path, gcp={"check": {"pointCount": 40}}), {"frames": None, "outputs": []}, _frames(0.4, 2.0))
    assert report["gpsAgreement"]["beyondThresholdCount"] == 0
    assert not any("bent" in w for w in report["warnings"])


def test_a_project_without_checkpoints_says_nothing_checks_it(odm, tmp_path):
    report = quality.build(_job(tmp_path), {"frames": None, "outputs": []}, None)
    assert "No checkpoints were given. Nothing independent checks this model." in report["warnings"]


def test_few_checkpoints_are_called_an_indication(odm, tmp_path):
    job = _job(tmp_path, gcp={"check": {"pointCount": 2}}, accuracy={"checkpoints": {"count": 2, "rms3D": 0.4},
                                                                      "checkpointReport": {"submitted": 2, "warnings": []}})
    report = quality.build(job, {"frames": None, "outputs": []}, None)
    assert any("Only 2 checkpoints could be measured" in w for w in report["warnings"])


def test_rejected_frames_come_from_the_record(odm, tmp_path):
    manifest = {"frames": {"counts": {"kept": 96, "blurred": 70, "little-movement": 27}}, "outputs": [{"name": "model.glb"}]}
    report = quality.build(_job(tmp_path), manifest, None)
    assert report["frames"] == {"sampled": 193, "kept": 96, "rejected": {"blurred": 70, "little-movement": 27},
                                "blurThreshold": None, "minMovement": None, "placedByEngine": None, "gpsButNotPlaced": None}
    assert report["exports"] == [{"name": "model.glb"}]


def test_the_frame_thresholds_that_decided_the_frames_are_reported(odm, tmp_path):
    selection = {"fps": 3.0, "blurThreshold": 40.0, "minMovement": 0.02, "rules": ["blurred: ..."]}
    manifest = {"frames": {"counts": {"kept": 5, "blurred": 2}, "samples": [], "selection": selection}, "outputs": []}
    report = quality.build(_job(tmp_path), manifest, None)
    assert report["frames"]["blurThreshold"] == 40.0 and report["frames"]["minMovement"] == 0.02
    page = quality.render_html(report)
    assert "Blur threshold" in page and "Minimum movement" in page


def test_the_lens_models_list_their_frames_and_estimated_values(odm, tmp_path):
    report = quality.build(_job(tmp_path), {"frames": None, "outputs": []}, None)
    (model,) = report["cameras"]["models"]
    assert model["projection"] == "brown" and model["widthPx"] == 3840
    assert set(model["distortion"]) == {"k1", "k2", "k3", "p1", "p2"}
    assert report["cameras"]["count"] == model["frames"]


def test_coverage_counts_only_the_picture_not_its_empty_edge(odm, tmp_path):
    _ortho(odm / "odm_orthophoto" / "odm_orthophoto.tif", opaque_fraction=0.75)
    report = quality.build(_job(tmp_path), {"frames": None, "outputs": []}, None)
    assert report["coverage"]["fractionOfBounds"] == pytest.approx(0.75, abs=0.01)
    # 300 x 200 pixels of 0.5 m, a quarter metre squared each
    assert report["coverage"]["areaM2"] == pytest.approx(300 * 200 * 0.25, rel=0.01)


def test_an_unplaced_frame_with_gps_is_counted(odm, tmp_path):
    frames = [{"name": "a", "gps": [0, 0], "solved": None, "offsetM": None}, {"name": "b", "gps": [0, 0], "solved": [0, 0], "offsetM": 0.1}]
    report = quality.build(_job(tmp_path), {"frames": None, "outputs": []}, frames)
    assert report["frames"]["placedByEngine"] == 1 and report["frames"]["gpsButNotPlaced"] == 1
    assert any("The engine did not place 1 of the frames that have a GPS position" in w for w in report["warnings"])


def test_a_project_without_position_is_named_as_such(odm, tmp_path):
    report = quality.build(_job(tmp_path, is_georeferenced=False), {"frames": None, "outputs": []}, None)
    assert report["warnings"][0].startswith("This project has no position on Earth")


def test_the_quality_report_states_which_measurements_are_checked(odm, tmp_path):
    job = _job(tmp_path, accuracy={"checkpoints": {"count": 3, "rms3D": 0.4, "rmsZ": 0.2}, "checkpointReport": {"submitted": 3, "warnings": []}})
    eligibility = quality.build(job, {"frames": None, "outputs": []}, None)["measurementEligibility"]
    assert eligibility["schema"] == "poseye.measurement-eligibility"
    assert eligibility["overall"] == "georeferenced-unverified"
    assert eligibility["checkpointError"]["count"] == 3


def test_the_evidence_page_carries_the_record_and_escapes_user_text(odm, tmp_path):
    manifest = {
        "frames": None, "outputs": [],
        "captureCheck": {"confidence": "heuristic: measured on the frames sampled",
                         "checks": [{"id": "blur", "label": "Sharpness <script>", "status": "warn", "detail": "Blurred & soft"}]},
        "alignment": {"heightAgreement": {"status": "ok", "reason": "Heights agree.", "medianM": 0.1}},
        "inputs": {"video": {"sha256": "ab" * 32, "bytes": 1234, "path": "/home/someone/secret/flight.mp4"}},
    }
    report = quality.build(_job(tmp_path, name="Field <b>1</b>"), manifest, None)
    page = quality.render_html(report)
    assert "Sharpness &lt;script&gt;" in page and "Blurred &amp; soft" in page and "<script>" not in page
    assert "Measurement status" in page and "Heights agree." in page
    assert "ab" * 32 in page and "/home/someone" not in page and "secret" not in page
    assert report["inputs"] == {"video": {"sha256": "ab" * 32, "bytes": 1234}}


def test_the_page_names_the_height_reference_and_the_checkpoints_far_off(odm, tmp_path):
    job = _job(tmp_path, accuracy={"checkpoints": {"count": 30, "rmsZ": 0.1, "rms3D": 0.2}, "checkpointReport": {"surveyCrs": "EPSG:32632"}})
    page = quality.render_html(quality.build(job, {"frames": None, "outputs": []}, None))
    assert "Height reference" in page and "unknown: the survey" in page

def test_a_recorded_camera_height_fault_withholds_metric_values_without_the_folder(tmp_path):
    manifest = {"frames": None, "outputs": [],
                "alignment": {"heightAgreement": {"status": "warn", "count": 30, "spreadM": 1.847, "thresholdM": 0.5,
                                                 "message": "The solved camera heights differ from GPS by 1.85 m."}}}
    report = quality.build(_job(tmp_path, accuracy={"checkpoints": {"count": 30, "rmsZ": 0.1, "rms3D": 0.2}}), manifest, None)
    assert report["measurementEligibility"]["measurements"] == {"distance": "invalid", "area": "invalid", "volume": "invalid"}
    assert any("1.85 m" in w for w in report["warnings"])
