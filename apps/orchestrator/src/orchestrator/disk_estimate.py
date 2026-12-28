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

The high estimate counts every sampled frame as kept (duration times frames per second), which over-estimates.
Blur and movement filters keep 29 to 86 percent of frames in the measured runs, so the low estimate uses 29 percent.
A refusal is given only when free space is below the low estimate, so an ordinary video that fits after filtering
is never refused; free space between the low and high estimates gives a warning.
"""

from __future__ import annotations

from dataclasses import dataclass

MB = 1024**2
GB = 1024**3

FRAME_MB_PER_MEGAPIXEL = 0.21
OUTPUT_MB_PER_FRAME = 5.0
MODEL_RESERVE_MB = 50.0  # the GLB (5 to 6 MB measured), logs and manifest
FLOOR_BYTES = 5 * GB  # the app and CLI refuse below this, as before
KEEP_LOW = 0.29  # the lowest share of sampled frames kept in the measured runs (29 percent)

OK = "ok"
WARN = "warn"
REFUSE = "refuse"


@dataclass(frozen=True)
class DiskEstimate:
    needed_bytes: int
    free_bytes: int
    verdict: str  # OK, WARN or REFUSE
    message: str


def estimate_bytes(duration_s: float, fps: float, width: int, height: int, keep: float = 1.0) -> int:
    """Approximate peak bytes a project needs. ``keep`` is the share of sampled frames that survive the
    filters (1.0 is the high end, KEEP_LOW the low end). Unknown inputs raise ValueError rather than guessing."""
    values = (duration_s, fps, width, height)
    if any(v is None or v <= 0 for v in values):
        raise ValueError("duration, fps and picture size must be known and above zero")
    frames = duration_s * fps * keep
    frame_mb = FRAME_MB_PER_MEGAPIXEL * (width * height) / 1_000_000
    per_frame_mb = 2 * frame_mb + 2 * OUTPUT_MB_PER_FRAME
    return int((frames * per_frame_mb + MODEL_RESERVE_MB) * MB)


def estimate_range(duration_s: float, fps: float, width: int, height: int) -> tuple[int, int]:
    """(low, high) estimates. The high end counts every sampled frame as kept; the low end uses KEEP_LOW."""
    return (estimate_bytes(duration_s, fps, width, height, keep=KEEP_LOW),
            estimate_bytes(duration_s, fps, width, height))


def assess(needed_bytes: int, free_bytes: int, low_bytes: int | None = None) -> DiskEstimate:
    """Refuse below the floor, and refuse when free space is below the low-end estimate, because the
    high end is known to over-estimate. Warn when free space is below the high end, and say nothing otherwise.
    ``low_bytes`` defaults to the high end, so callers that have only one figure get the stricter rule."""
    low = needed_bytes if low_bytes is None else low_bytes
    needed_gb, low_gb, free_gb = needed_bytes / GB, low / GB, free_bytes / GB
    if free_bytes < FLOOR_BYTES:
        return DiskEstimate(needed_bytes, free_bytes, REFUSE,
                            f"Only {free_gb:.1f} GB is free. posEye needs at least {FLOOR_BYTES / GB:.0f} GB free to run.")
    need_text = f"about {needed_gb:.0f} GB" if round(low_gb) == round(needed_gb) else f"about {low_gb:.0f} to {needed_gb:.0f} GB"
    if free_bytes < low:
        return DiskEstimate(needed_bytes, free_bytes, REFUSE,
                            f"This project needs {need_text} while it runs, and only "
                            f"{free_gb:.1f} GB is free. Free up space, or use a shorter clip or a lower frame rate.")
    if free_bytes < needed_bytes:
        return DiskEstimate(needed_bytes, free_bytes, WARN,
                            f"This project may need up to {needed_gb:.0f} GB while it runs; {free_gb:.1f} GB is free. "
                            "It may stop part way. The estimate is approximate, so you can go on.")
    return DiskEstimate(needed_bytes, free_bytes, OK, "")


def project_disk(video, fps: float, folder) -> dict | None:
    """The disk plan for a project from this video at this frame rate, on the drive holding ``folder``, or None
    when the video cannot be probed (nothing is guessed). Sizes are bytes; ``message`` is plain words or empty."""
    import shutil
    from pathlib import Path

    try:
        from pipeline.probe import probe_video

        info = probe_video(Path(video))
        low, high = estimate_range(info.duration_s or 0, fps, info.width or 0, info.height or 0)
    except Exception:
        return None
    free = shutil.disk_usage(folder).free
    result = assess(high, free, low)
    return {
        "lowBytes": low,
        "highBytes": high,
        "freeBytes": free,
        "verdict": result.verdict,
        "message": result.message,
    }


def check_project_disk(video, fps: float, folder) -> tuple[str | None, str | None]:
    """(refusal, warning) for a project from this video at this frame rate."""
    plan = project_disk(video, fps, folder)
    if plan is None:
        return None, None
    if plan["verdict"] == REFUSE:
        return plan["message"], None
    if plan["verdict"] == WARN:
        return None, plan["message"]
    return None, None
