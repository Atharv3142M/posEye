"""Measurement eligibility: which claims a project may make, and why the others are withheld."""
from __future__ import annotations

from orchestrator.eligibility import INVALID, RELATIVE, UNVERIFIED, VALIDATED, assess

GOOD_CHECKS = {"count": 40, "rmsX": 0.1, "rmsY": 0.1, "rmsZ": 0.2, "rmsXY": 0.14, "rms3D": 0.25, "max3D": 0.5}
OK_HEIGHTS = {"status": "ok", "count": 30}
OK_GPS = {"count": 30, "beyondThresholdCount": 0}
GOOD_COVERAGE = {"areaM2": 900.0, "fractionOfBounds": 0.95}
CORNERS = [{"id": f"CP{i}", "x": x, "y": y, "error3D": 0.1} for i, (x, y) in enumerate([(0, 0), (100, 0), (0, 100), (100, 100), (50, 50), (20, 80)])]


def _assess(**over):
    base = dict(georeferenced=True, checkpoints=GOOD_CHECKS, checkpoint_problem=False, heights=OK_HEIGHTS,
                gps=OK_GPS, coverage=GOOD_COVERAGE, checkpoint_points=[dict(p) for p in CORNERS])
    return assess(**{**base, **over})


def test_without_a_position_on_earth_everything_is_relative_whatever_the_checks_say():
    result = _assess(georeferenced=False)
    assert result["overall"] == RELATIVE
    assert set(result["measurements"].values()) == {RELATIVE}
    assert "model units" in result["reasons"][0]


def test_checkpoints_that_agree_validate_the_measurements_with_the_conditions_stated():
    result = _assess(checkpoints={**GOOD_CHECKS, "count": 30})
    assert result["overall"] == VALIDATED
    assert result["measurements"] == {"distance": VALIDATED, "area": VALIDATED, "volume": VALIDATED}
    assert result["checkpointError"]["rms3D"] == 0.25
    assert any("for this project only" in r for r in result["reasons"])


def test_fewer_than_thirty_checkpoints_is_an_indication_not_a_validation():
    result = _assess(checkpoints={**GOOD_CHECKS, "count": 3})
    assert result["overall"] == UNVERIFIED
    assert "Only 3 independent checkpoints" in result["reasons"][0]


def test_no_checkpoints_leave_a_georeferenced_model_unverified():
    result = _assess(checkpoints=None)
    assert result["overall"] == UNVERIFIED
    assert result["checkpointError"] is None
    assert "nothing outside the model checks its position" in result["reasons"][0]


def test_a_checkpoint_comparison_that_failed_does_not_validate_anything():
    assert _assess(checkpoint_problem=True)["overall"] == UNVERIFIED


def test_a_camera_height_fault_withholds_every_metric_value():
    result = _assess(heights={"status": "warn", "count": 30, "spreadM": 1.8})
    assert result["overall"] == INVALID
    assert set(result["measurements"].values()) == {INVALID}


def test_a_bent_model_withholds_metric_values_even_with_good_checkpoints():
    result = _assess(gps={"count": 20, "beyondThresholdCount": 5})
    assert result["overall"] == INVALID
    assert "5 of 20 cameras" in " ".join(result["reasons"])


def test_a_few_cameras_beyond_the_drift_limit_do_not_withhold_anything():
    result = _assess(gps={"count": 100, "beyondThresholdCount": 5})
    assert result["overall"] == VALIDATED


def test_missing_picture_coverage_keeps_areas_and_volumes_unverified():
    result = _assess(coverage=None)
    assert result["measurements"]["distance"] == VALIDATED
    assert result["measurements"]["area"] == UNVERIFIED
    assert result["measurements"]["volume"] == UNVERIFIED


def test_sparse_coverage_keeps_volumes_unverified_but_not_distances():
    result = _assess(coverage={"areaM2": 100.0, "fractionOfBounds": 0.3})
    assert result["measurements"]["volume"] == UNVERIFIED
    assert result["measurements"]["distance"] == VALIDATED


def test_checkpoints_without_a_vertical_error_do_not_validate_volumes():
    result = _assess(checkpoints={k: v for k, v in GOOD_CHECKS.items() if k != "rmsZ"})
    assert result["measurements"]["distance"] == UNVERIFIED
    assert result["measurements"]["volume"] == UNVERIFIED




def test_checkpoints_bunched_in_one_corner_do_not_validate_the_site():
    bunched = [{"id": f"B{i}", "x": 1 + i * 0.1, "y": 1 + i * 0.1, "error3D": 0.1} for i in range(6)]
    result = _assess(checkpoint_points=bunched)
    assert result["measurements"]["distance"] == UNVERIFIED
    assert any("bunched" in r for r in result["reasons"])


def test_spread_checkpoints_validate_and_far_off_ones_are_named():
    points = [dict(p) for p in CORNERS]
    points[2]["error3D"] = 0.9  # far off the rest
    result = _assess(checkpoint_points=points)
    assert result["measurements"]["distance"] == VALIDATED
    assert [o["id"] for o in result["checkpointError"]["outliers"]] == ["CP2"]
    assert any("CP2" in r for r in result["reasons"])


def test_no_camera_height_check_means_checkpoints_do_not_validate():
    result = _assess(heights=None)
    assert result["measurements"] == {"distance": UNVERIFIED, "area": UNVERIFIED, "volume": UNVERIFIED}
    assert any("could not be checked" in r for r in result["reasons"])


def test_the_height_reference_is_stated_only_when_the_survey_names_one():
    from orchestrator.eligibility import vertical_reference

    assert vertical_reference("EPSG:32632").startswith("unknown")
    assert vertical_reference("EPSG:32632+5773").startswith("stated")
    assert vertical_reference(None).startswith("unknown")
    assert _assess(survey_crs="EPSG:32632")["heightReference"].startswith("unknown")


def test_an_older_record_without_checkpoint_places_keeps_the_lower_status():
    result = _assess(checkpoint_points=None)
    assert result["measurements"]["distance"] == UNVERIFIED
    assert any("spread of the checkpoints" in r and "not recorded" in r for r in result["reasons"])


def test_the_minimum_checkpoint_count_is_thirty():
    result = _assess(checkpoints={**GOOD_CHECKS, "count": 29}, checkpoint_points=CORNERS)
    assert result["measurements"]["distance"] == UNVERIFIED
    assert any("Only 29 independent checkpoints" in r for r in result["reasons"])
