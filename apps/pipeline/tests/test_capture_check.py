"""Capture preflight: each warning follows from its measured number and its threshold."""
from __future__ import annotations

import pytest

from pipeline import capture_check

GOOD_VIDEO = {"durationS": 120.0, "width": 3840, "height": 2160, "codec": "hevc"}
GOOD_TELEMETRY = {"positions": 500, "longestGapS": 0.5}
SHARP = [300.0] * 20
MOVING = [0.1] * 20


def _status(result, check_id):
    return next(c["status"] for c in result["checks"] if c["id"] == check_id)


def _assess(**over):
    base = dict(video=GOOD_VIDEO, timing={"variableFrameRate": False}, telemetry=GOOD_TELEMETRY,
                sharpness=SHARP, blur_threshold=100.0, movement=MOVING, texture=[40.0] * 20, repeats=[False] * 20)
    return capture_check.assess(**{**base, **over})


def test_a_well_flown_pass_has_no_warnings():
    result = _assess()
    assert result["warnings"] == 0 and result["unknown"] == 1  # only the camera angle, which this telemetry does not record
    assert _status(result, "orientation") == "unknown"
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


def test_a_camera_pitched_away_from_straight_down_is_a_warning(tmp_path):
    from pipeline import srt

    lines = []
    for i in range(30):
        pitch = -90.0 if i < 20 else -45.0  # a third of the samples look oblique
        lines.append(f"{i + 1}\n00:00:{i:02d},000 --> 00:00:{i + 1:02d},000\n"
                     f"[latitude: 48.0000{i:02d}] [longitude: 11.000000] [rel_alt: 40.0 abs_alt: 500.0] [gb_pitch: {pitch}]\n")
    path = tmp_path / "flight.srt"
    path.write_text("\n".join(lines), encoding="utf-8")
    summary = srt.describe(srt.parse_srt(path))
    assert summary["gimbalPitch"]["samples"] == 30 and summary["gimbalPitch"]["minDeg"] == -90.0
    assert summary["gimbalPitch"]["shareOblique"] == pytest.approx(10 / 30, abs=0.001)
    result = capture_check.assess(video=GOOD_VIDEO, timing=None, telemetry=summary, sharpness=SHARP, blur_threshold=100, movement=MOVING)
    assert _status(result, "orientation") == "warn"


def test_straight_down_or_no_pitch_at_all_is_not_a_warning():
    straight = {**GOOD_TELEMETRY, "gimbalPitch": {"samples": 50, "minDeg": -90.0, "maxDeg": -85.0, "shareOblique": 0.0}}
    assert _status(capture_check.assess(video=GOOD_VIDEO, timing=None, telemetry=straight, sharpness=SHARP, blur_threshold=100, movement=MOVING), "orientation") == "ok"
    assert _status(capture_check.assess(video=GOOD_VIDEO, timing=None, telemetry=GOOD_TELEMETRY, sharpness=SHARP, blur_threshold=100, movement=MOVING), "orientation") == "unknown"


def test_repeated_pairs_warn_above_the_share():
    result = _assess(repeats=[True] * 5 + [False] * 15)
    assert _status(result, "repeats") == "warn"
    assert "25%" in next(c["detail"] for c in result["checks"] if c["id"] == "repeats")


def test_few_repeats_are_ok_and_missing_measures_are_unknown():
    assert _status(_assess(repeats=[False] * 20), "repeats") == "ok"
    assert _status(_assess(repeats=None), "repeats") == "unknown"
    assert _status(_assess(texture=None), "texture") == "unknown"


def test_a_flat_picture_is_warned_with_its_spread():
    assert _status(_assess(texture=[5.0] * 20), "texture") == "warn"
    assert _status(_assess(texture=[40.0] * 20), "texture") == "ok"


def test_the_format_is_reported_with_size_and_codec():
    result = _assess()
    assert _status(result, "format") == "ok"
    detail = next(c["detail"] for c in result["checks"] if c["id"] == "format")
    assert "3840 x 2160" in detail and "hevc" in detail


def test_a_missing_codec_is_unknown_not_a_warning():
    result = _assess(video={**GOOD_VIDEO, "codec": None})
    assert _status(result, "format") == "unknown"
    assert result["warnings"] == 0
