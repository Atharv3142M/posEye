"""Frames a person asked for that the filter dropped: taken again from the source video at the frame's own time.

The original frame is what the filter decided about, so this reads the same moment of the same video and geotags it from
the same telemetry, as extraction does. Nothing is kept for the dropped frames beforehand, so the source must still exist.
"""
from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

from pipeline.errors import PipelineError
from pipeline.exif import write_gps_exif
from pipeline.srt import TelemetrySample, sample_at

MAX_OFFSET_S = 1.5  # the tolerance extraction uses to match a frame to a telemetry sample


class SourceMoved(PipelineError):
    code = "SOURCE_VIDEO_MOVED"


def extract_frame_at(ffmpeg: str, video: Path, seconds: float, dest: Path) -> None:
    """One frame of the video at `seconds`, written as a JPEG at dest."""
    if not video.is_file():
        raise SourceMoved(f"The video {video.name} is no longer where the project was made, so a dropped frame cannot be taken from it again.")
    try:
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-ss", f"{max(0.0, seconds):.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(dest)],
            check=True, timeout=120, capture_output=True,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise PipelineError(f"Frame at {seconds:.2f} s could not be read from {video.name}.", "VIDEO_UNREADABLE") from exc
    if not dest.is_file():
        raise PipelineError(f"Frame at {seconds:.2f} s could not be read from {video.name}.", "VIDEO_UNREADABLE")


def geotag(dest: Path, samples: list[TelemetrySample], seconds: float) -> bool:
    """Write the position from the telemetry at that time, as extraction does. False when there is none."""
    sample = sample_at(samples, seconds, max_offset_s=MAX_OFFSET_S)
    if sample is None or sample.latitude is None or sample.longitude is None:
        return False
    write_gps_exif(dest, sample.latitude, sample.longitude, sample.altitude, sample.altitude_ref, timestamp=sample.timestamp or None)
    return True
