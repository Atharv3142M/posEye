"""Applies frame overrides to the frames of a run, before the frame record is written and the engine is called.

Everything is checked before anything is changed: a run that would have too few frames, or a dropped frame whose source
video has moved, stops with a message and leaves the frames as extraction made them.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.errors import PipelineError
from pipeline.forced import MAX_OFFSET_S, SourceMoved, extract_frame_at, geotag
from pipeline.srt import TelemetrySample, sample_at

from orchestrator.overrides import ACTIONS


def forced_name(index: int) -> str:
    return f"forced_{index:06d}.jpg"


def _has_position(telemetry: list[TelemetrySample], seconds: Any) -> bool:
    """Whether extraction geotagged the kept frame at this time, by the same lookup."""
    if seconds is None:
        return False
    sample = sample_at(telemetry, float(seconds), max_offset_s=MAX_OFFSET_S)
    return sample is not None and sample.latitude is not None and sample.longitude is not None


def apply_overrides(
    *, frames_dir: Path, samples: list[dict[str, Any]], active: list[dict[str, Any]], video: Path,
    telemetry: list[TelemetrySample], ffmpeg: str, min_frames: int,
) -> dict[str, Any]:
    by_index = {s.get("index"): s for s in samples}
    plan_remove: list[tuple[Path, dict[str, Any]]] = []
    plan_add: list[tuple[int, dict[str, Any]]] = []
    for item in active:
        if item.get("action") not in ACTIONS:
            raise PipelineError(f"Frame override {item.get('index')} has an unknown action.", "OVERRIDE_INVALID")
        sample = by_index.get(item.get("index"))
        if sample is None:
            raise PipelineError(f"Frame {item.get('index')} is not in the frame record, so its override cannot be applied.", "OVERRIDE_INVALID")
        if item["action"] == "exclude":
            if sample.get("outcome") != "kept" or not sample.get("file"):
                raise PipelineError(f"Frame {item['index']} was not kept, so it cannot be left out.", "OVERRIDE_INVALID")
            plan_remove.append((frames_dir / sample["file"], sample))
        else:
            if sample.get("outcome") == "kept" or sample.get("timeS") is None:
                raise PipelineError(f"Frame {item['index']} cannot be put back.", "OVERRIDE_INVALID")
            plan_add.append((item["index"], sample))

    kept_now = sum(1 for s in samples if s.get("outcome") == "kept")
    remaining = kept_now - len(plan_remove) + len(plan_add)
    if remaining < min_frames:
        raise PipelineError(
            f"With these overrides only {remaining} frames would remain, and at least {min_frames} are needed. "
            "Remove some overrides, or put frames back.", "TOO_FEW_FRAMES")
    if plan_add and not video.is_file():
        raise SourceMoved(f"The video {video.name} is no longer where the project was made, so dropped frames cannot be taken from it again.")

    geotagged_removed = 0
    for path, sample in plan_remove:
        if _has_position(telemetry, sample.get("timeS")):
            geotagged_removed += 1
        path.unlink(missing_ok=True)
    added: list[str] = []
    geotagged = 0
    for index, sample in plan_add:
        dest = frames_dir / forced_name(index)
        extract_frame_at(ffmpeg, video, float(sample["timeS"]), dest)
        if geotag(dest, telemetry, float(sample["timeS"])):
            geotagged += 1
        added.append(dest.name)
    return {
        "removed": [p.name for p, _ in plan_remove], "added": added, "geotaggedAdded": geotagged,
        "geotaggedRemoved": geotagged_removed,
        "frames": remaining,
    }
