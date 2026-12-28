"""Holes and repeated entries in the telemetry must neither invent a position nor double one."""
from __future__ import annotations

from pathlib import Path

from pipeline.srt import parse_srt, sample_at


def _cue(index: int, t0: int, t1: int, lat: float, lon: float = -0.1) -> str:
    return (
        f"{index}\n00:00:{t0:02d},000 --> 00:00:{t1:02d},000\n"
        f"[latitude: {lat}] [longitude: {lon}] [abs_alt: 50.0]\n"
    )


def _write(tmp_path: Path, *cues: str) -> Path:
    path = tmp_path / "flight.srt"
    path.write_text("\n".join(cues), encoding="utf-8")
    return path


def test_no_position_is_invented_across_a_hole_longer_than_the_gap_limit(tmp_path: Path):
    samples = parse_srt(_write(tmp_path, _cue(1, 0, 1, 51.0), _cue(2, 1, 2, 51.0001), _cue(3, 7, 8, 51.0009)))
    # Between 2 s and 7 s nothing was recorded. Interpolating across it would place the drone where it was never seen.
    assert sample_at(samples, 4.0) is None


def test_a_repeated_cue_is_kept_once(tmp_path: Path):
    samples = parse_srt(_write(tmp_path, _cue(1, 0, 1, 51.0), _cue(2, 1, 2, 51.1), _cue(3, 1, 2, 51.1)))
    assert len(samples) == 2


def test_inside_a_recorded_span_the_position_is_between_its_neighbours(tmp_path: Path):
    samples = parse_srt(_write(tmp_path, _cue(1, 0, 1, 51.0), _cue(2, 1, 2, 51.2)))
    mid = sample_at(samples, 0.5)
    assert mid is not None and mid.source == "interpolated"
    assert 51.0 < mid.latitude < 51.2


def test_a_number_that_is_not_plain_decimal_is_not_read_as_a_prefix(tmp_path: Path):
    # "1e308" must not be read as 1.0; a wrong number is worse than a missing one.
    cue = "1\n00:00:00,000 --> 00:00:01,000\n[latitude: 1e308] [longitude: -0.1]\n"
    samples = parse_srt(_write(tmp_path, cue))
    assert samples[0].latitude is None
