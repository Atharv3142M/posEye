"""Approximate disk space a project needs while it runs.

The estimate is built from sizes measured on real runs, so it is approximate and says so:

- Frames: a 3840x2160 JPEG from the Path5 extraction is 1.73 MB (166 frames, 287 MB). That is
  0.21 MB per megapixel, the rate used here.
- Outputs: the Path5 14 s repeat run (30 frames) produced DSM, DTM and orthophoto totalling about
  150 MB, so about 5 MB per frame. The measured outputs were made with the DSM and DTM options; the
  same figure is used for every preset, so low and medium presets are estimated high, not low.
- During a run the frames exist twice (ours, and the engine's copy in its task folder), and the
  outputs twice (the engine's archive and our unpacked copy). After a run both copies of the frames
  are removed.

Every sampled frame is counted as kept (duration times frames per second), which over-estimates.
Blur and movement filters keep 29 to 86 percent of frames in the measured runs.
"""

from __future__ import annotations

from dataclasses import dataclass

MB = 1024**2
GB = 1024**3

FRAME_MB_PER_MEGAPIXEL = 0.21
OUTPUT_MB_PER_FRAME = 5.0
MODEL_RESERVE_MB = 50.0  # the GLB (5 to 6 MB measured), logs and manifest
FLOOR_BYTES = 5 * GB  # the app and CLI refuse below this, as before

OK = "ok"
WARN = "warn"
REFUSE = "refuse"


@dataclass(frozen=True)
class DiskEstimate:
    needed_bytes: int
    free_bytes: int
    verdict: str  # OK, WARN or REFUSE
    message: str


def estimate_bytes(duration_s: float, fps: float, width: int, height: int) -> int:
    """Approximate peak bytes a project needs. Unknown inputs raise ValueError rather than guessing."""
    values = (duration_s, fps, width, height)
    if any(v is None or v <= 0 for v in values):
        raise ValueError("duration, fps and picture size must be known and above zero")
    frames = duration_s * fps
    frame_mb = FRAME_MB_PER_MEGAPIXEL * (width * height) / 1_000_000
    per_frame_mb = 2 * frame_mb + 2 * OUTPUT_MB_PER_FRAME
    return int((frames * per_frame_mb + MODEL_RESERVE_MB) * MB)


def assess(needed_bytes: int, free_bytes: int) -> DiskEstimate:
    """Refuse below the floor, refuse when the disk clearly cannot hold the estimate (less than half of it),
    warn when it may not, and say nothing otherwise."""
    needed_gb, free_gb = needed_bytes / GB, free_bytes / GB
    if free_bytes < FLOOR_BYTES:
        return DiskEstimate(needed_bytes, free_bytes, REFUSE,
                            f"Only {free_gb:.1f} GB is free; {FLOOR_BYTES / GB:.0f} GB is the least posEye will run with.")
    if free_bytes < needed_bytes / 2:
        return DiskEstimate(needed_bytes, free_bytes, REFUSE,
                            f"This project needs roughly {needed_gb:.0f} GB while it runs and only {free_gb:.1f} GB is free. "
                            "Free space or use a shorter clip or a lower frame rate.")
    if free_bytes < needed_bytes:
        return DiskEstimate(needed_bytes, free_bytes, WARN,
                            f"This project may need roughly {needed_gb:.0f} GB while it runs; {free_gb:.1f} GB is free. "
                            "It may stop part way. The estimate is approximate.")
    return DiskEstimate(needed_bytes, free_bytes, OK, "")


def check_project_disk(video, fps: float, folder) -> tuple[str | None, str | None]:
    """(refusal, warning) for a project from this video at this frame rate, on the drive holding ``folder``.
    A video that cannot be probed gives neither: nothing is guessed."""
    import shutil
    from pathlib import Path

    try:
        from pipeline.probe import probe_video

        info = probe_video(Path(video))
        needed = estimate_bytes(info.duration_s or 0, fps, info.width or 0, info.height or 0)
    except Exception:
        return None, None
    result = assess(needed, shutil.disk_usage(folder).free)
    if result.verdict == REFUSE:
        return result.message, None
    if result.verdict == WARN:
        return None, result.message
    return None, None
