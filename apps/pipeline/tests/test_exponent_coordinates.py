from pathlib import Path

from pipeline.srt import parse_srt


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "clip.srt"
    p.write_text(text, encoding="utf-8")
    return p


def test_a_number_that_is_not_plain_decimal_is_not_read_as_a_prefix(tmp_path: Path):
    # "1e308" must not be read as 1.0; a wrong number is worse than a missing one.
    cue = "1\n00:00:00,000 --> 00:00:01,000\n[latitude: 1e308] [longitude: -0.1]\n"
    samples = parse_srt(_write(tmp_path, cue))
    assert samples[0].latitude is None
