"""Overrides applied to a run's frames, with a real ffmpeg reading the source video at each frame's own time."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from PIL import Image
from pipeline.errors import PipelineError
from pipeline.exif import read_gps_exif
from pipeline.ffmpeg import generator_ffmpeg, resolve_ffmpeg
from pipeline.forced import SourceMoved
from pipeline.srt import parse_srt

from orchestrator.overrides_apply import apply_overrides, forced_name


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "source.mp4"
    subprocess.run([generator_ffmpeg(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=12",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@pytest.fixture
def srt(tmp_path: Path) -> Path:
    path = tmp_path / "flight.srt"
    cues = [f"{i+1}\n00:00:{i:02d},000 --> 00:00:{i+1:02d},000\n[latitude: {36.0 + i * 0.0001:.6f}] [longitude: 128.0]\n" for i in range(12)]
    path.write_text("\n".join(cues), encoding="utf-8")
    return path


def _frames(tmp_path: Path, kept_times: list[float], dropped_times: list[float]) -> tuple[Path, list[dict]]:
    frames = tmp_path / "frames"
    frames.mkdir(exist_ok=True)
    samples = []
    for n, t in enumerate(kept_times, start=1):
        name = f"image_{n:06d}.jpg"
        Image.new("RGB", (32, 24), (n, 0, 0)).save(frames / name)
        samples.append({"index": n, "timeS": t, "outcome": "kept", "file": name})
    for k, t in enumerate(dropped_times, start=1):
        samples.append({"index": 100 + k, "timeS": t, "outcome": "blurred"})
    return frames, samples


def test_an_excluded_frame_is_removed_and_a_dropped_one_is_taken_again_from_the_video(tmp_path, video, srt):
    frames, samples = _frames(tmp_path, [0.0, 2.0, 4.0, 6.0], [3.0])
    active = [{"index": 2, "action": "exclude", "reason": "blur"}, {"index": 101, "action": "include", "reason": "sharp in the video"}]
    result = apply_overrides(frames_dir=frames, samples=samples, active=active, video=video, telemetry=parse_srt(srt),
                             ffmpeg=resolve_ffmpeg(), min_frames=3)
    assert not (frames / "image_000002.jpg").exists()
    assert (frames / forced_name(101)).is_file()
    assert result["removed"] == ["image_000002.jpg"] and result["added"] == [forced_name(101)]
    assert result["frames"] == 4
    assert result["geotaggedRemoved"] == 1 and result["geotaggedAdded"] == 1, "a removed frame that had a position stops counting"
    lat, lon, _ = read_gps_exif(frames / forced_name(101))
    assert lat is not None and abs(lat - 36.0003) < 0.001, "geotagged from the telemetry at the frame's own time"


def test_too_few_frames_is_refused_before_any_file_is_removed(tmp_path, video, srt):
    frames, samples = _frames(tmp_path, [0.0, 2.0, 4.0], [])
    active = [{"index": 1, "action": "exclude", "reason": "a"}, {"index": 2, "action": "exclude", "reason": "b"}]
    with pytest.raises(PipelineError) as refused:
        apply_overrides(frames_dir=frames, samples=samples, active=active, video=video, telemetry=[], ffmpeg=resolve_ffmpeg(), min_frames=2)
    assert refused.value.code == "TOO_FEW_FRAMES"
    assert len(list(frames.glob("image_*.jpg"))) == 3, "nothing was removed"


def test_a_moved_source_stops_a_put_back_but_not_a_plain_exclusion(tmp_path, video, srt):
    frames, samples = _frames(tmp_path, [0.0, 2.0, 4.0], [3.0])
    moved = tmp_path / "moved.mp4"
    with pytest.raises(SourceMoved):
        apply_overrides(frames_dir=frames, samples=samples, active=[{"index": 101, "action": "include", "reason": "x"}],
                        video=moved, telemetry=[], ffmpeg=resolve_ffmpeg(), min_frames=2)
    assert not (frames / forced_name(101)).exists()
    result = apply_overrides(frames_dir=frames, samples=samples, active=[{"index": 1, "action": "exclude", "reason": "x"}],
                             video=moved, telemetry=[], ffmpeg=resolve_ffmpeg(), min_frames=2)
    assert result["removed"] == ["image_000001.jpg"]


def test_a_frame_that_is_not_in_the_record_or_has_the_wrong_kind_is_refused(tmp_path, video):
    frames, samples = _frames(tmp_path, [0.0, 2.0, 4.0], [3.0])
    for active in ([{"index": 77, "action": "exclude", "reason": "x"}], [{"index": 3, "action": "include", "reason": "x"}],
                   [{"index": 101, "action": "exclude", "reason": "x"}], [{"index": 1, "action": "include", "reason": "x"}]):
        with pytest.raises(PipelineError):
            apply_overrides(frames_dir=frames, samples=samples, active=active, video=video, telemetry=[], ffmpeg=resolve_ffmpeg(), min_frames=1)
    assert len(list(frames.glob("image_*.jpg"))) == 3


def test_a_put_back_without_telemetry_is_still_a_frame(tmp_path, video):
    frames, samples = _frames(tmp_path, [0.0, 2.0, 4.0], [3.0])
    result = apply_overrides(frames_dir=frames, samples=samples, active=[{"index": 101, "action": "include", "reason": "x"}],
                             video=video, telemetry=[], ffmpeg=resolve_ffmpeg(), min_frames=2)
    assert (frames / forced_name(101)).is_file() and result["geotaggedAdded"] == 0
