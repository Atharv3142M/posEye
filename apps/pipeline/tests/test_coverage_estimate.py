"""The coverage estimate is a geometry check: a square of ground per sample, joined where the squares overlap."""
from __future__ import annotations

import math

from pipeline import coverage_estimate
from pipeline.srt import TelemetrySample


def _sample(lat, lon, height):
    return TelemetrySample(t_start=0.0, t_end=1.0, latitude=lat, longitude=lon, altitude=None, relative_altitude=height)


def test_one_picture_covers_its_square_of_ground():
    height = 100.0
    side = 2 * height * math.tan(math.radians(coverage_estimate.ASSUMED_HFOV_DEG) / 2)
    # Two samples far apart give two separate squares, each about side x side.
    a = _sample(0.0, 0.0, height)
    b = _sample(0.0, 0.01, height)
    result = coverage_estimate.estimate([a, b])
    assert result is not None
    assert abs(result["areaM2"] - 2 * side * side) / (2 * side * side) < 0.02
    assert result["assumedHorizontalFovDeg"] == coverage_estimate.ASSUMED_HFOV_DEG


def test_overlapping_pictures_are_counted_once():
    a = _sample(0.0, 0.0, 50.0)
    single = coverage_estimate.estimate([a, _sample(0.0, 0.0000002, 50.0)])
    assert single is not None
    side = 2 * 50.0 * math.tan(math.radians(coverage_estimate.ASSUMED_HFOV_DEG) / 2)
    assert single["areaM2"] < 1.2 * side * side


def test_samples_without_a_position_or_height_are_left_out():
    assert coverage_estimate.estimate([_sample(None, None, 50.0), _sample(0.0, 0.0, None)]) is None
    assert coverage_estimate.estimate([_sample(0.0, 0.0, 0.0), _sample(0.0, 0.0, 0.0)]) is None
