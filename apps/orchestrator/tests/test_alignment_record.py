"""The alignment part of the manifest: camera-height agreement and the engine's control-point errors, never invented."""
from __future__ import annotations

from pathlib import Path

from orchestrator.jobs import alignment_record


def test_a_project_without_camera_positions_records_no_height_check(tmp_path: Path):
    record = alignment_record(tmp_path, {"controlPoints": {"count": 3, "rms3D": 0.5}, "checkpoints": None})
    assert record["heightAgreement"] is None
    assert record["controlPoints"] == {"count": 3, "rms3D": 0.5}
    assert record["checkpoints"] is None


def test_a_damaged_camera_file_is_recorded_as_unknown_not_ok(tmp_path: Path):
    odm = tmp_path / "odm" / "odm_report"
    odm.mkdir(parents=True)
    (odm / "shots.geojson").write_text("{ not json", encoding="utf-8")
    record = alignment_record(tmp_path, {})
    assert record["heightAgreement"]["status"] == "unknown"
    assert "could not be checked" in record["heightAgreement"]["reason"]
