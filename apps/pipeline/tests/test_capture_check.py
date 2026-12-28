"""Capture preflight: each warning follows from its measured number and its threshold."""
from __future__ import annotations

from pipeline import capture_check

GOOD_VIDEO = {"durationS": 120.0}
GOOD_TELEMETRY = {"positions": 500, "longestGapS": 0.5}
SHARP = [300.0] * 20
MOVING = [0.1] * 20


def _status(result, check_id):
    return next(c["status"] for c in result["checks"] if c["id"] == check_id)


def _assess(**over):
    base = dict(video=GOOD_VIDEO, timing={"variableFrameRate": False}, telemetry=GOOD_TELEMETRY,
                sharpness=SHARP, blur_threshold=100.0, movement=MOVING)
    return capture_check.assess(**{**base, **over})


def test_a_well_flown_pass_has_no_warnings():
    result = _assess()
    assert result["warnings"] == 0 and result["unknown"] == 0
    assert result["confidence"].startswith("heuristic")


def test_a_short_flight_is_warned_with_the_length():
    result = _assess(video={"durationS": 12.0})
    assert _status(result, "length") == "warn"
    assert "12 s" in result["checks"][0]["detail"]


def test_blurred_frames_warn_only_above_the_share():
    just_under = [50.0] * 3 + [300.0] * 17  # 15 percent
    over = [50.0] * 9 + [300.0] * 11  # 45 percent
    assert _status(_assess(sharpness=just_under), "blur") == "ok"
    assert _status(_assess(sharpness=over), "blur") == "warn"


def test_too_few_sharpness_samples_is_unknown_not_ok():
    assert _status(_assess(sharpness=[50.0] * 4), "blur") == "unknown"


def test_hovering_frames_warn_on_movement():
    still = [0.005] * 15 + [0.1] * 5
    assert _status(_assess(movement=still), "motion") == "warn"
    assert _status(_assess(movement=[None] * 20), "motion") == "unknown"


def test_a_gap_in_gps_warns_with_its_length():
    result = _assess(telemetry={"positions": 500, "longestGapS": 8.5})
    gap = next(c for c in result["checks"] if c["id"] == "gps-gap")
    assert gap["status"] == "warn" and "8.5 s" in gap["detail"]


def test_no_telemetry_is_a_mode_not_a_capture_risk():
    assert not [c for c in _assess(telemetry=None)["checks"] if c["id"] == "gps"]


def test_a_telemetry_file_without_positions_is_warned_about():
    assert _status(_assess(telemetry={"positions": 0}), "gps") == "warn"


def test_a_variable_frame_rate_is_warned_about():
    assert _status(_assess(timing={"variableFrameRate": True}), "frame-rate") == "warn"
