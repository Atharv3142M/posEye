from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orchestrator.nodeodm import nodeodm_url

Stage = str


ACTIVE_STAGES = {
    "queued",
    "validating",
    "extracting",
    "filtering",
    "geotagging",
    "masking",
    "awaiting_gcp",
    "uploading",
    "reconstructing",
    "postprocessing",
    "converting",
}


CANCELLATION_STAGES = {"cancellation_requested", "cancelling"}


TERMINAL_STAGES = {"ready", "cancelled", "error", "interrupted"}


ALL_STAGES = ACTIVE_STAGES | CANCELLATION_STAGES | TERMINAL_STAGES


LIFECYCLE_ORDER = [
    "queued",
    "validating",
    "extracting",
    "filtering",
    "geotagging",
    "masking",
    "awaiting_gcp",  # Opt-in pause after final frame preparation; automatic jobs skip straight past it.
    "uploading",
    "reconstructing",
    "postprocessing",
    "converting",
    "ready",
]


# Build state transition model
VALID_TRANSITIONS: dict[str, set[str]] = {}


for idx, stage in enumerate(LIFECYCLE_ORDER[:-1]):
    # Any active stage can transition forward in lifecycle or to cancellation/failure
    VALID_TRANSITIONS[stage] = set(LIFECYCLE_ORDER[idx + 1:]) | {
        "cancellation_requested",
        "cancelling",
        "cancelled",
        "error",
        "interrupted",
    }


VALID_TRANSITIONS["cancellation_requested"] = {"cancelling", "cancelled", "error", "interrupted"}


VALID_TRANSITIONS["cancelling"] = {"cancelled", "error", "interrupted"}


# Terminal states are strictly immutable
VALID_TRANSITIONS["ready"] = set()


VALID_TRANSITIONS["cancelled"] = set()


VALID_TRANSITIONS["error"] = set()


VALID_TRANSITIONS["interrupted"] = set()


# Raise when a checkpoint of an earlier version can no longer be trusted; such projects then start again from the video.
CHECKPOINT_VERSION = 1


class InvalidStateTransitionError(RuntimeError):
    pass


class GcpSubmissionConflict(RuntimeError):
    """The job is not (or no longer) waiting for a GCP file."""


class ResumeConflict(RuntimeError):
    """The project is running, finished, or has no finished step to continue from."""


@dataclass


class JobEvent:
    stage: Stage
    percent: float
    message: str
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def as_dict(self) -> dict[str, Any]:
        return {"stage": self.stage, "percent": self.percent, "message": self.message, "ts": self.ts}


@dataclass


class Job:
    id: str
    video_path: Path
    srt_path: Path | None
    preset: str
    generate_masks: bool
    work_dir: Path
    name: str = ""
    description: str = ""
    stage: Stage = "queued"
    percent: float = 0
    message: str = "Queued"
    error: str | None = None
    glb_path: Path | None = None
    frames_dir: Path | None = None
    geotagged: int = 0
    frame_count: int = 0
    nodeodm_uuid: str | None = None
    nodeodm_url: str = field(default_factory=nodeodm_url)  # the engine that has, or will get, this project's task
    canceled: bool = False
    error_code: str | None = None
    extract_stats: dict[str, Any] = field(default_factory=dict)
    fps: float = 3.0
    blur_threshold: float = 40.0
    duration_s: float = 0.0
    duration_seconds: float = 0.0
    started_at: str | None = None
    completed_at: str | None = None
    failed_at: str | None = None
    cancelled_at: str | None = None
    is_georeferenced: bool = False
    georeferencing: dict[str, Any] = field(default_factory=dict)
    model_stats: dict[str, Any] = field(default_factory=dict)
    capture_start: str | None = None
    capture_end: str | None = None
    accuracy: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    pause_for_gcp: bool = False
    gcp: dict[str, Any] = field(default_factory=dict)
    reproduces: dict[str, Any] = field(default_factory=dict)  # the project this one repeats, and the inputs it must have
    gps_accuracy: float | None = None  # the engine's GPS prior in metres; None keeps the engine default
    height_retry_of: str | None = None  # the project whose camera heights warned, when this one is the retry
    # What finished steps left behind, with what is needed to prove it is still the same (see resume_point).
    checkpoint: dict[str, Any] = field(default_factory=dict)
    resumes: list[dict[str, Any]] = field(default_factory=list)
    stage_history: list[dict[str, str]] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    events: list[JobEvent] = field(default_factory=list)
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    loop: asyncio.AbstractEventLoop | None = None
