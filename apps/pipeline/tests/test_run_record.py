"""What extraction records about its input and its choices, for the project manifest."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pipeline.errors import ExtractCanceledError, NotEnoughFrames
from pipeline.extract import ExtractConfig, extract_frames
from pipeline.ffmpeg import generator_ffmpeg, resolve_ffmpeg
from pipeline.probe import probe_video, video_timing
from pipeline.srt import PARSER_VERSION


def _ffmpeg(*args: str) -> None:
    subprocess.run([generator_ffmpeg(), "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def clip(tmp_path_factory) -> Path:
    """A moving picture that stands still from 1 s to 2 s."""
    path = tmp_path_factory.mktemp("clip") / "clip.mp4"
    _ffmpeg(
        "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=1:end_pts=1", "-frames:v", "1", str(path.with_suffix(".png")))
    slide = "crop=320:180:x='if(lt(t,1),60*t,if(lt(t,2),60,60*(t-1)))':y=90"
    _ffmpeg("-loop", "1", "-framerate", "30000/1001", "-t", "4", "-i", str(path.with_suffix(".png")), "-vf", slide,
            "-pix_fmt", "yuv420p", str(path))
    return path


def _srt(path: Path, cues: list[tuple[int, int, str]]) -> Path:
    path.write_text("\n\n".join(f"{i}\n00:00:0{a},000 --> 00:00:0{b},000\n{text}" for i, (a, b, text) in enumerate(cues, 1)), encoding="utf-8")
    return path


def test_timing_is_exact_and_tells_constant_from_variable_rate(clip, tmp_path):
    timing = video_timing(clip)
    assert timing["timeBase"] == "1/30000"
    assert timing["averageFrameRate"] == pytest.approx(30000 / 1001, abs=1e-4)
    assert timing["frameCount"] == 120
    assert timing["variableFrameRate"] is False
    uneven = tmp_path / "uneven.mp4"
    _ffmpeg("-i", str(clip), "-vf", "select='not(eq(mod(n,5),2))'", "-fps_mode", "vfr", str(uneven))
    assert video_timing(uneven)["variableFrameRate"] is True


def test_timing_stops_when_the_job_is_cancelled(clip):
    with pytest.raises(ExtractCanceledError):
        video_timing(clip, should_stop=lambda: True)


def test_probe_reads_rotation(clip, tmp_path):
    turned = tmp_path / "turned.mp4"
    _ffmpeg("-display_rotation", "90", "-i", str(clip), "-c", "copy", str(turned))
    assert abs(probe_video(turned).rotation) == 90
    assert probe_video(clip).rotation == 0


def test_every_sampled_frame_is_recorded_with_its_outcome(clip, tmp_path):
    srt = _srt(tmp_path / "clip.srt", [
        (0, 1, "latitude: 28.6 longitude: 77.2 rel_alt: 30.0"),
        (1, 2, "latitude: 0 longitude: 0"),
        (2, 3, "latitude: 28.6 longitude: 77.2 abs_alt: 230.0"),
    ])
    record: dict = {}
    result = extract_frames(ExtractConfig(clip, tmp_path / "out", srt, fps=4, blur_threshold=1), record=record)
    samples = record["samples"]
    assert [s["index"] for s in samples] == list(range(1, len(samples) + 1))
    assert samples[4]["timeS"] == 1.0
    kept = [s for s in samples if s["outcome"] == "kept"]
    assert [s["file"] for s in kept] == [p.name for p in result.frames]
    still = [s for s in samples if s["outcome"] == "little-movement"]
    assert still and all(1 <= s["timeS"] <= 2.1 and s["movement"] < 0.02 and "file" not in s for s in still)
    assert len(kept) + len(still) == result.raw_count
    assert kept[0]["position"] == "matchedExact" and kept[0]["altitudeReference"] == "relative"
    assert [s["position"] for s in kept if 2 < s["timeS"] < 3] == ["matchedExact"] * 3
    assert kept[-1]["timeS"] > 3 and kept[-1]["position"] == "nearest"

    assert record["telemetry"] == {
        "parser": "srt", "parserVersion": PARSER_VERSION, "entries": 3, "positions": 2, "firstPositionS": 0.0, "lastPositionS": 3.0,
        "longestGapS": 1.0, "altitudeReferences": {"relative": 1, "absolute": 1}, "clockTimes": 0,
        "positionDecimals": 1,
    }
    assert record["video"]["width"] == 320 and record["video"]["rotation"] == 0
    assert record["video"]["timeBase"] == "1/30000"
    assert record["ffmpeg"].startswith("ffmpeg version")


def test_a_failed_selection_still_says_why_each_frame_was_dropped(clip, tmp_path):
    record: dict = {}
    with pytest.raises(NotEnoughFrames):
        extract_frames(ExtractConfig(clip, tmp_path / "out", fps=4, blur_threshold=1e9), record=record)
    assert {s["outcome"] for s in record["samples"]} == {"blurred"}


def test_without_telemetry_no_position_is_claimed(clip, tmp_path):
    record: dict = {}
    extract_frames(ExtractConfig(clip, tmp_path / "out", fps=4, blur_threshold=1), record=record)
    assert "telemetry" not in record
    assert not any("position" in s for s in record["samples"])
