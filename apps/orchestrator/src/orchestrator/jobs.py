from __future__ import annotations

import asyncio
import json
import logging
import os
import platform
import re
import shutil
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import httpx
from pipeline.errors import ExtractCanceledError, ExtractError, PipelineError
from pipeline.extract import ExtractConfig, extract_frames
from pipeline.filters import FILTER_VERSION
from pipeline.srt import PARSER_VERSION, parse_srt
from pipeline.ffmpeg import resolve_ffmpeg

from orchestrator import checkpoints
from orchestrator.accuracy import GCP_GEOJSON_PATH, TimestampProvenance, parse_odm_accuracy
from orchestrator.convert import ConvertError, convert_textured_model, extract_all_zip, validate_glb
from orchestrator.gcp import CHECK_FILE_NAME, GCP_FILE_NAME, MANIFEST_NAME, MAX_GCP_BYTES, GcpValidation, read_manifest, validate_gcp_file, verify_frames, write_frame_manifest
from orchestrator.geomap import TELEMETRY_FILE, flight_position
from orchestrator.overrides import overrides
from orchestrator.overrides_apply import apply_overrides
from orchestrator.manifest import (
    MANIFEST_FILE,
    SCHEMA,
    SCHEMA_VERSION,
    file_sha256,
    fingerprint,
    frames_section,
    read_project_manifest,
    without_folders,
    write_project_manifest,
)
from orchestrator.engine import ProcessingEngine, engine_for_url
from orchestrator.nodeodm import NodeODMError, TaskLost, nodeodm_url
from orchestrator.presets import canonical_preset, detect_preset, preset_options
from orchestrator.system import running_engine_image

logger = logging.getLogger("orchestrator.jobs")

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


def point_cloud_file(odm: Path) -> Path | None:
    """The full point cloud. ODM also writes many small preview tiles (entwine_pointcloud) that are LAZ files too."""
    return next((p for p in sorted(odm.rglob("*.laz")) if "entwine_pointcloud" not in p.relative_to(odm).parts), None)


def alignment_record(work_dir: Path, accuracy: dict[str, Any]) -> dict[str, Any]:
    """How well the solved cameras agree with each other and with GPS, and the engine's own control-point errors.

    Nothing is recomputed from images. A camera check that cannot be read is recorded as unknown, never as ok.
    """
    import json

    from orchestrator.cameras import height_agreement

    shots = next(iter(sorted((work_dir / "odm").rglob("shots.geojson"))), None)
    try:
        if shots is not None:
            json.loads(shots.read_text(encoding="utf-8"))["features"]  # a file that is there but unreadable is not "no cameras"
        heights = height_agreement(work_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:  # a damaged file must not stop the record
        heights = {"status": "unknown", "reason": f"The camera heights could not be checked: {type(exc).__name__}."}
    return {
        "heightAgreement": heights,
        "controlPoints": accuracy.get("controlPoints"),
        "checkpoints": accuracy.get("checkpoints"),
    }


def export_files(work_dir: Path) -> dict[str, Path]:
    """Every file the app can export from a finished project, by its export name."""
    odm = work_dir / "odm"
    found = {
        "model.glb": work_dir / "model.glb",
        "all.zip": work_dir / "all.zip",
        "model.laz": point_cloud_file(odm),
        **{name: next(iter(sorted(odm.rglob(pattern))), None) for name, pattern in (
            ("orthophoto.tif", "*orthophoto*.tif"), ("dsm.tif", "*dsm*.tif"), ("dtm.tif", "*dtm*.tif"), ("report.pdf", "*report*.pdf"))},
    }
    return {name: path for name, path in found.items() if path and path.is_file()}


def _inspect_georeferencing(unpacked: Path, geotagged_frames: int) -> tuple[bool, dict[str, Any]]:
    """Determine structured geospatial metadata from actual reconstruction outputs."""
    coords_txt = unpacked / "odm_georeferencing" / "coords.txt"
    proj_txt = unpacked / "odm_georeferencing" / "proj.txt"
    geo_model = (unpacked / "odm_texturing" / "odm_textured_model_geo.obj").is_file() or any(unpacked.rglob("*_geo.obj"))

    crs = None
    if proj_txt.is_file():
        try:
            crs = proj_txt.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            pass

    has_transform = coords_txt.is_file()
    has_geo_output = bool(geo_model or has_transform)
    is_georef = bool(has_geo_output and (crs is not None or has_transform))

    # Only what the output states: an EPSG code alone does not tell us its unit, and ODM never reports a vertical datum.
    proj = (crs or "").lower()
    horiz_units = "meters" if ("+units=m " in proj + " " or "utm" in proj) else ("degrees" if "+proj=longlat" in proj else None)
    metric_scale = "approximate_consumer_gps" if (is_georef and geotagged_frames > 0) else "unreferenced"

    meta = {
        "gpsMetadataAvailable": geotagged_frames > 0,
        "odmGeoreferencingOutputAvailable": has_geo_output,
        "crsIdentified": crs,
        "horizontalUnits": horiz_units,
        "verticalDatum": None,
        "metricScaleStatus": metric_scale,
        "coordinateTransformAvailable": has_transform,
        "checkpointValidationStatus": "unvalidated",
    }
    return is_georef, meta


def _paused_job_problem(work_dir: Path) -> str | None:
    """Why a job saved in awaiting_gcp cannot keep waiting after a restart, or None. Never raises."""
    try:
        manifest, reason = read_manifest(work_dir / "extract" / MANIFEST_NAME)
        if manifest is None:
            return reason
        # shortcut: hashes every staged frame at startup (about 1 s per GB); move to a background check if startup gets slow.
        errors = verify_frames(work_dir / "extract" / "frames", manifest)
    except Exception as exc:  # One bad job must not stop the others from loading.
        return f"staged frames could not be verified ({exc})"
    if errors:
        more = f" (+{len(errors) - 3} more)" if len(errors) > 3 else ""
        return "; ".join(errors[:3]) + more
    return None


class JobStore:
    def __init__(self, root: Path, app_version: str | None = None, *, readonly: bool = False):
        self.root = root
        self.app_version = app_version
        # A read-only store only reports what is on disk: it never reconciles, persists, or retries engine cancels.
        self.readonly = readonly
        self._manifest_lock = threading.Lock()
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self._workers: dict[str, threading.Thread] = {}
        self._deletion_lock = threading.Lock()
        self._gcp_lock = threading.Lock()
        # Jobs in the order they arrived; the first one runs.
        # shortcut: one job at a time, because two reconstructions together exhaust a desktop's memory; add a setting if big machines need more.
        self._line: list[str] = []
        self._pending_cancel_path = self.root / "engine_cancel_pending.json"
        self._cancel_lock = threading.Lock()  # guards the pending file only; never held across a network call
        self._cancel_retry_running = False
        self._load_existing()
        if not readonly:
            self._start_cancel_retry()

    def _load_existing(self) -> None:
        for meta in self.root.glob("*/job.json"):
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Skipped project record %s: it could not be read: %s", meta, exc)
                continue
            job_id = data.get("id") or meta.parent.name
            raw_stage = data.get("stage") or "queued"
            glb = meta.parent / "model.glb"
            has_model = glb.is_file()

            # Validate existing model if present
            valid_model = False
            model_info = {}
            if has_model:
                try:
                    model_info = validate_glb(glb)
                    valid_model = True
                except Exception:
                    valid_model = False

            paused_problem = None
            # Startup recovery: reconcile abandoned or interrupted jobs
            if raw_stage not in TERMINAL_STAGES and not self.readonly:
                paused_problem = _paused_job_problem(meta.parent) if raw_stage == "awaiting_gcp" and not valid_model else None
                # With a checkpoint, the model may be a leftover of an earlier attempt or lack its georeferencing record.
                if valid_model and not data.get("checkpoint"):
                    raw_stage = "ready"
                    percent = 100.0
                    msg = "Model ready"
                elif raw_stage == "awaiting_gcp" and paused_problem is None:
                    # A paused job has no worker to lose; its frames were fully re-hashed, so it keeps waiting.
                    percent = float(data.get("percent") or 0)
                    msg = data.get("message") or "Waiting for a GCP file"
                elif raw_stage == "awaiting_gcp":
                    raw_stage = "interrupted"
                    percent = float(data.get("percent") or 0)
                    msg = (
                        f"Paused GCP job cannot resume: {paused_problem}. The staged frames no longer match what "
                        "was prepared, so a GCP file tagged on them may be wrong. Start a new project from the video."
                    )
                else:
                    raw_stage = "interrupted"
                    percent = float(data.get("percent") or 0)
                    msg = "posEye closed before this project was finished."
            else:
                percent = float(data.get("percent") or 0)
                msg = data.get("message") or ""

            job = Job(
                id=job_id,
                video_path=Path(data.get("videoPath") or ""),
                srt_path=Path(data["srtPath"]) if data.get("srtPath") else None,
                preset=data.get("preset") or "medium",
                generate_masks=bool(data.get("generateMasks")),
                work_dir=meta.parent,
                name=data.get("name") or job_id,
                description=data.get("description") or "",
                stage=raw_stage,
                percent=percent,
                message=msg,
                error=data.get("error"),
                error_code=data.get("errorCode"),
                geotagged=int(data.get("geotagged") or 0),
                frame_count=int(data.get("frameCount") or 0),
                created_at=data.get("createdAt") or "",
                updated_at=data.get("updatedAt") or data.get("createdAt") or "",
                fps=float(data.get("fps") or 3.0),
                blur_threshold=float(data.get("blurThreshold") or 40.0),
                duration_s=float(data.get("durationS") or data.get("durationSeconds") or 0.0),
                duration_seconds=float(data.get("durationSeconds") or data.get("durationS") or 0.0),
                started_at=data.get("startedAt"),
                completed_at=data.get("completedAt") or (data.get("updatedAt") if raw_stage == "ready" else None),
                failed_at=data.get("failedAt") or (data.get("updatedAt") if raw_stage == "error" else None),
                cancelled_at=data.get("cancelledAt") or (data.get("updatedAt") if raw_stage == "cancelled" else None),
                is_georeferenced=bool(data.get("isGeoreferenced", False)),
                georeferencing=data.get("georeferencing") or {},
                model_stats=data.get("modelStats") or model_info,
                capture_start=data.get("captureStart"),
                capture_end=data.get("captureEnd"),
                accuracy=data.get("accuracy") or {},
                provenance=data.get("provenance") or {},
                nodeodm_uuid=data.get("nodeodmUuid"),
                nodeodm_url=data.get("nodeodmUrl") or nodeodm_url(),
                extract_stats=data.get("extract") or {},
                pause_for_gcp=bool(data.get("pauseForGcp", False)),
                gcp=data.get("gcp") or {},
                reproduces=data.get("reproduces") or {},
                gps_accuracy=data.get("gpsAccuracy"),
                height_retry_of=data.get("heightRetryOf"),
                checkpoint={} if paused_problem else data.get("checkpoint") or {},
                resumes=data.get("resumes") or [],
                stage_history=data.get("stageHistory") or [],
            )
            if raw_stage == "awaiting_gcp":
                job.frames_dir = meta.parent / "extract" / "frames"
            if valid_model:
                job.glb_path = glb
            if raw_stage == "interrupted":
                job.error_code = "INTERRUPTED"
                if job.stage != data.get("stage"):
                    job.stage_history.append({"stage": job.stage, "at": datetime.now(timezone.utc).isoformat()})
                self.persist(job)
            self.jobs[job_id] = job

    def is_worker_running(self, job_id: str) -> bool:
        with self.lock:
            worker = self._workers.get(job_id)
            return bool(worker and worker.is_alive())

    def create(
        self,
        video_path: Path,
        srt_path: Path | None = None,
        preset: str | None = None,
        generate_masks: bool = False,
        loop: asyncio.AbstractEventLoop | None = None,
        *,
        name: str = "",
        description: str = "",
        fps: float = 3.0,
        blur_threshold: float = 40.0,
        capture_start: str | None = None,
        capture_end: str | None = None,
        pause_for_gcp: bool = False,
        reproduces: dict[str, Any] | None = None,
        capture_check: dict[str, Any] | None = None,
        gps_accuracy: float | None = None,
        height_retry_of: str | None = None,
    ) -> Job:
        job_id = uuid.uuid4().hex[:12]
        job = Job(
            id=job_id,
            video_path=video_path,
            srt_path=srt_path,
            preset=canonical_preset(preset or detect_preset()),
            generate_masks=generate_masks,
            work_dir=self.root / job_id,
            name=name or video_path.stem,
            description=description,
            loop=loop,
            fps=fps,
            blur_threshold=blur_threshold,
            capture_start=capture_start,
            capture_end=capture_end,
            pause_for_gcp=pause_for_gcp,
            reproduces=reproduces or {},
            gps_accuracy=gps_accuracy,
            height_retry_of=height_retry_of,
        )
        job.work_dir.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.jobs[job_id] = job
        job.stage_history.append({"stage": "queued", "at": job.created_at})
        self._emit(job, "queued", 0, "Queued")
        self._record(job, recordedBy="run", settings=self._settings(job), software=self._software(),
                     **({"captureCheck": capture_check} if capture_check else {}))
        return job

    def _software(self) -> dict[str, Any]:
        return {
            "poseye": self.app_version, "python": platform.python_version(), "opencv": cv2.__version__, "ffmpeg": None,
            "platform": platform.platform(), "telemetryParser": PARSER_VERSION, "frameFilter": FILTER_VERSION,
        }

    @staticmethod
    def _extract_config(job: Job) -> ExtractConfig:
        return ExtractConfig(
            video_path=job.video_path,
            output_dir=job.work_dir / "extract",
            srt_path=job.srt_path,
            generate_masks=job.generate_masks,
            fps=job.fps,
            blur_threshold=job.blur_threshold,
        )

    def _settings(self, job: Job) -> dict[str, Any]:
        config = self._extract_config(job)
        return {
            "preset": job.preset, "fps": config.fps, "blurThreshold": config.blur_threshold, "masks": config.generate_masks,
            "minMovement": config.min_movement, "minRetainedFrames": config.min_retained_frames, "jpegQuality": config.jpeg_quality,
            "pauseForGcp": job.pause_for_gcp,
            **({"gpsAccuracy": job.gps_accuracy} if job.gps_accuracy is not None else {}),
        }

    def _manifest_of_older_project(self, job: Job) -> dict[str, Any]:
        """Only what job.json holds. Hashing the inputs now would not prove they are the files used then."""
        unknown = {"bytes": None, "sha256": None}
        return {
            "recordedBy": "earlier version",
            "inputs": {
                "video": {"fileName": job.video_path.name, **unknown},
                "telemetry": {"fileName": job.srt_path.name, **unknown} if job.srt_path else None,
            },
            "settings": {**self._settings(job), "minMovement": None, "minRetainedFrames": None, "jpegQuality": None},
            "software": {"poseye": None},
        }

    def save_manifest(self, job: Job, **sections: Any) -> dict[str, Any]:
        """Bring the project's manifest up to date and return it. Raises ManifestError or OSError and then changes nothing."""
        path = job.work_dir / MANIFEST_FILE
        with self._manifest_lock:
            saved = read_project_manifest(path)
            if saved is None and sections.get("recordedBy") != "run":
                saved = self._manifest_of_older_project(job)
            geo = job.georeferencing
            manifest = {
                "schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "projectId": job.id,
                "recordedBy": None, "inputs": None, "settings": None, "software": None, "engine": None, "frames": None, "outputs": [],
                **(saved or {}), **sections,
                "name": job.name, "reproduces": job.reproduces.get("projectId"), "resumes": list(job.resumes),
                "groundControl": {k: job.gcp.get(k) for k in ("sha256", "crsHeader", "pointCount", "observationCount")}
                if self._engine_files(job) else None,
                "checkpoints": {k: job.gcp["check"].get(k) for k in ("sha256", "crsHeader", "pointCount", "observationCount")}
                if job.gcp.get("check") else None,
                "status": {
                    "stage": job.stage, "errorCode": job.error_code,
                    "error": without_folders(job.error, job.video_path, job.srt_path, job.work_dir),
                    "createdAt": job.created_at, "startedAt": job.started_at,
                    "endedAt": job.completed_at or job.failed_at or job.cancelled_at,
                    "processingSeconds": job.duration_s, "stages": list(job.stage_history),
                },
                "result": {
                    "georeferenced": job.is_georeferenced, "geotaggedFrames": job.geotagged,
                    "horizontalCrs": geo.get("crsIdentified"), "horizontalUnits": geo.get("horizontalUnits"),
                    "verticalDatum": geo.get("verticalDatum"), "scale": geo.get("metricScaleStatus"),
                    "checkpointError": {k: v for k, v in job.accuracy["checkpoints"].items() if k in ("count", "rmsX", "rmsY", "rmsZ", "rmsXY", "rms3D", "max3D")}
                    if job.accuracy.get("checkpoints") else None,
                    "vertices": job.model_stats.get("vertexCount"), "triangles": job.model_stats.get("triangleCount"),
                },
            }
            retry = self._height_retry_record(job)
            if retry is not None:
                manifest["heightRetry"] = retry
            if manifest != saved:
                write_project_manifest(path, manifest)
            return manifest

    def _height_retry_record(self, job: Job) -> dict[str, Any] | None:
        """Both camera-height checks of a retried project, so the manifest shows what was tried and what it gave.

        The original project keeps its own result. This record only compares the two checks; agreeing with GPS
        does not show that the model is accurate.
        """
        from orchestrator.cameras import height_agreement

        if job.gps_accuracy is None or not job.height_retry_of:
            return None
        parent = self.get(job.height_retry_of)
        if parent is None:
            return None

        def summary(project: Job) -> dict[str, Any]:
            try:
                heights = height_agreement(project.work_dir) or {}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                heights = {"status": "unknown"}
            keys = ("status", "count", "medianM", "spreadM", "thresholdM")
            return {k: heights[k] for k in keys if k in heights} | {"durationSeconds": round(project.duration_s, 1)}

        first, second = summary(parent), summary(job)
        return {
            "retryOf": parent.id,
            "setting": f"gps-accuracy {job.gps_accuracy:g}",
            "firstRun": first,
            "retry": second,
            "outcome": "passed" if second.get("status") == "ok" else "still-warns" if second.get("status") == "warn" else "unknown",
            "guidance": "Agreement with GPS altitude does not prove the model is accurate. Check it against surveyed points before relying on measurements.",
        }

    def _record(self, job: Job, **sections: Any) -> None:
        """save_manifest for a running job: a manifest problem must not cost the user hours of processing."""
        try:
            self.save_manifest(job, **sections)
        except Exception as exc:
            logger.error("Could not update the manifest of job %s: %s", job.id, exc)

    def get(self, job_id: str) -> Job | None:
        with self.lock:
            return self.jobs.get(job_id)

    def list(self) -> list[Job]:
        with self.lock:
            return sorted(self.jobs.values(), key=lambda j: j.created_at, reverse=True)

    def cancel(self, job: Job) -> None:
        with self.lock:
            if job.stage in TERMINAL_STAGES:
                return
            job.canceled = True
            job.error_code = "CANCELLED"

        if job.nodeodm_uuid:
            try:
                engine_for_url(job.nodeodm_url).cancel(job.nodeodm_uuid)
            except Exception as exc:
                logger.debug("Failed to cancel NodeODM task %s: %s", job.nodeodm_uuid, exc)

        worker_active = self.is_worker_running(job.id)
        if worker_active:
            # Transition to cancellation_requested; worker will complete shutdown and transition to cancelled
            self._emit(job, "cancellation_requested", job.percent, "Cancellation requested by operator")
        else:
            self._emit(job, "cancelled", job.percent, "Canceled by operator")

    def delete(self, job: Job) -> bool:
        """Remove a finished project. True when the engine is still stopping its task (it will be retried)."""
        with self._deletion_lock:
            if job.stage not in TERMINAL_STAGES or self.is_worker_running(job.id):
                raise RuntimeError(
                    f"Cannot delete active job '{job.id}' in stage '{job.stage}'. Cancel it first and wait for worker termination."
                )

            with self.lock:
                self.jobs.pop(job.id, None)

            engine_stopping = False
            if job.nodeodm_uuid and job.stage != "ready":
                # Otherwise the engine keeps computing for it, and the next project waits behind that.
                # Recorded first, so a cancel that fails (engine offline) is retried after the folder is gone.
                self._remember_cancel(job.nodeodm_url, job.nodeodm_uuid)
                engine_stopping = not self._try_cancel(job.nodeodm_url, job.nodeodm_uuid)
                if engine_stopping:
                    self._start_cancel_retry()

            # Safe cleanup of workspace
            shutil.rmtree(job.work_dir, ignore_errors=True)
            return engine_stopping

    # Engine tasks of deleted projects whose cancel did not reach the engine. Kept on disk so a restart retries them.
    def _pending_cancels(self) -> list[dict[str, str]]:
        try:
            return json.loads(self._pending_cancel_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save_pending_cancels(self, items: list[dict[str, str]]) -> None:
        tmp = self._pending_cancel_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(items), encoding="utf-8")
        os.replace(tmp, self._pending_cancel_path)

    def _remember_cancel(self, url: str, uuid_task: str) -> None:
        with self._cancel_lock:
            items = self._pending_cancels()
            if not any(i["uuid"] == uuid_task for i in items):
                items.append({"url": url, "uuid": uuid_task})
                self._save_pending_cancels(items)

    @staticmethod
    def _try_cancel(url: str, uuid_task: str) -> bool:
        """True when the engine no longer runs this task. A short timeout: the operator is waiting on the delete.

        Any failure answers False and is logged: an unexpected reply must not kill the retry thread.
        """
        try:
            client = engine_for_url(url, timeout=5.0)
            try:
                info = client.status(uuid_task)
            except TaskLost:
                return True  # the engine no longer knows the task
            except httpx.HTTPError:
                return False
            if info.completed or info.failed or info.canceled:
                return True
            return client.cancel(uuid_task)
        except Exception as exc:
            logger.warning("Engine cancel of task %s is still pending: %s", uuid_task, exc)
            return False

    def retry_pending_cancels(self) -> int:
        """Retry the engine cancels that were left behind. Returns how many are still pending."""
        items = self._pending_cancels()
        done = [i for i in items if self._try_cancel(i["url"], i["uuid"])]
        with self._cancel_lock:
            current = self._pending_cancels()
            left = [i for i in current if i not in done]
            if len(left) != len(current):
                self._save_pending_cancels(left)
        return len(left)

    def _start_cancel_retry(self) -> None:
        """Retry in the background with growing pauses, until every pending cancel has reached the engine."""
        with self.lock:
            if self._cancel_retry_running or not self._pending_cancels():
                return
            self._cancel_retry_running = True

        def run() -> None:
            delay = 30.0
            try:
                while self.retry_pending_cancels():
                    time.sleep(delay)
                    delay = min(delay * 2, 600.0)
            finally:
                with self.lock:
                    self._cancel_retry_running = False

        threading.Thread(target=run, name="engine-cancel-retry", daemon=True).start()

    def subscribe(self, job: Job) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        with self.lock:
            job.subscribers.append(q)
            recent_events = list(job.events[-40:])
        for event in recent_events:
            q.put_nowait(event)
        return q

    def unsubscribe(self, job: Job, q: asyncio.Queue) -> None:
        with self.lock:
            if q in job.subscribers:
                job.subscribers.remove(q)

    def persist(self, job: Job) -> None:
        """Atomic metadata persistence protecting against incomplete writes."""
        odm_dir = job.work_dir / "odm"
        payload = {
            "id": job.id,
            "name": job.name,
            "description": job.description,
            "videoPath": str(job.video_path),
            "srtPath": str(job.srt_path) if job.srt_path else None,
            "preset": job.preset,
            "generateMasks": job.generate_masks,
            "stage": job.stage,
            "percent": job.percent,
            "message": job.message,
            "error": job.error,
            "errorCode": job.error_code,
            "geotagged": job.geotagged,
            "frameCount": job.frame_count,
            "isGeoreferenced": job.is_georeferenced,
            "georeferencing": job.georeferencing,
            "modelStats": job.model_stats,
            "captureStart": job.capture_start,
            "captureEnd": job.capture_end,
            "accuracy": job.accuracy,
            "provenance": job.provenance,
            "pauseForGcp": job.pause_for_gcp,
            "gcp": job.gcp,
            "reproduces": job.reproduces,
            **({"gpsAccuracy": job.gps_accuracy} if job.gps_accuracy is not None else {}),
            **({"heightRetryOf": job.height_retry_of} if job.height_retry_of else {}),
            "checkpoint": job.checkpoint,
            "resumes": job.resumes,
            "stageHistory": job.stage_history,
            "nodeodmUuid": job.nodeodm_uuid,
            "nodeodmUrl": job.nodeodm_url,
            "createdAt": job.created_at,
            "updatedAt": job.updated_at,
            "extract": job.extract_stats,
            "fps": job.fps,
            "blurThreshold": job.blur_threshold,
            "durationS": job.duration_s,
            "durationSeconds": job.duration_seconds,
            "startedAt": job.started_at,
            "completedAt": job.completed_at,
            "failedAt": job.failed_at,
            "cancelledAt": job.cancelled_at,
            "hasModel": bool(job.glb_path and job.glb_path.is_file()),
            "assets": {
                "glb": (job.work_dir / "model.glb").is_file(),
                "laz": point_cloud_file(odm_dir) is not None,
                "orthophoto": odm_dir.exists() and any(odm_dir.rglob("*orthophoto*.tif")),
                "dsm": odm_dir.exists() and any(odm_dir.rglob("*dsm*.tif")),
                "dtm": odm_dir.exists() and any(odm_dir.rglob("*dtm*.tif")),
                "report": odm_dir.exists() and any(odm_dir.rglob("*report*.pdf")),
            },
        }

        tmp_file = job.work_dir / "job.json.tmp"
        final_file = job.work_dir / "job.json"
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, final_file)
        except Exception as exc:
            logger.error("Failed to persist job %s metadata: %s", job.id, exc)

    def _emit(self, job: Job, stage: Stage, percent: float, message: str) -> None:
        with self.lock:
            current_stage = job.stage

            # Rule 1: Terminal stages are immutable. Reject any transition out of a terminal stage.
            if current_stage in TERMINAL_STAGES:
                logger.warning(
                    "Rejected invalid state transition for job %s: cannot transition from terminal stage '%s' to '%s'",
                    job.id,
                    current_stage,
                    stage,
                )
                return

            # Rule 2: Validate state transitions
            if stage != current_stage:
                allowed = VALID_TRANSITIONS.get(current_stage, set())
                if stage not in allowed:
                    logger.warning(
                        "Rejected invalid state transition for job %s: '%s' -> '%s'",
                        job.id,
                        current_stage,
                        stage,
                    )
                    return

            # Rule 3: Enforce monotonic progress (percent never regresses)
            if stage not in TERMINAL_STAGES and stage not in CANCELLATION_STAGES:
                percent = max(job.percent, percent)

            # Rule 4: Duplicate suppression
            if job.events:
                last = job.events[-1]
                if last.stage == stage and abs(last.percent - percent) < 0.1 and last.message == message:
                    return

            event = JobEvent(stage, percent, message)
            if stage != current_stage:
                job.stage_history.append({"stage": stage, "at": event.ts})
            job.stage = stage
            job.percent = percent
            job.message = message
            job.updated_at = event.ts
            job.events.append(event)
            self.persist(job)

            subscribers = list(job.subscribers)
            loop = job.loop

        if loop and subscribers:
            for q in subscribers:
                loop.call_soon_threadsafe(q.put_nowait, event)

    @staticmethod
    def _enrich_error(exc: Exception, error_code: str | None) -> str:
        msg = str(exc)
        if error_code == "NOT_ENOUGH_FRAMES":
            msg += " Try lowering the blur threshold in Settings or use a longer video clip."
        elif isinstance(exc, NodeODMError):
            lower = msg.lower()
            if re.search(r"\b(memory|ram|oom|exit code 137)\b", lower):
                msg += " NodeODM ran out of memory. Try a lower quality preset."
            elif re.search(r"connection (refused|failed)|did not respond", lower):
                msg += " Check that Docker is running, then try again."
        return msg

    def run_job(self, job: Job) -> None:
        self._run_worker(job, self._extract_and_continue)

    def resume_point(self, job: Job) -> str | None:
        """The step a stopped project can continue from, judged without reading large files; the worker verifies it."""
        if job.stage not in TERMINAL_STAGES - {"ready"}:
            return None
        history = [h["stage"] for h in job.stage_history]  # projects of older versions have none, or only its end
        if history[:1] == ["queued"] and set(history) <= {"queued"} | CANCELLATION_STAGES | TERMINAL_STAGES:
            return "queue"
        saved = job.checkpoint
        if saved.get("version") != CHECKPOINT_VERSION or saved.get("madeWith") != self._made_with(job):
            return None
        archive = job.work_dir / "all.zip"
        if saved.get("archive") and archive.is_file() and archive.stat().st_size == saved["archive"]["bytes"]:
            return "archive"
        # A cancelled project also cancelled its engine task.
        if job.nodeodm_uuid and job.stage != "cancelled" and saved.get("engineOptions") == self._engine_options(job):
            return "engine"
        return "frames"

    @staticmethod
    def _engine_options(job: Job) -> list[dict[str, str]]:
        # ODM works out how well the model fits the control points, and lists the cameras that checkpoints are measured with,
        # only when it also makes its report.
        with_points = job.gcp.get("status") == "submitted"
        options = [o for o in preset_options(job.preset) if not (with_points and o["name"] == "skip-report")]
        if job.gps_accuracy is not None:
            options.append({"name": "gps-accuracy", "value": f"{job.gps_accuracy:g}"})
        return options

    def _made_with(self, job: Job) -> dict[str, Any]:
        """Everything besides the input files that decides what the prepared frames look like."""
        return {"settings": self._settings(job), "telemetryParser": PARSER_VERSION, "frameFilter": FILTER_VERSION}

    def claim_resume(self, job: Job) -> None:
        """Put a stopped project back in the line, exactly once. The caller must start run_resumed in a worker."""
        with self.lock:
            worker = self._workers.get(job.id)
        if worker and job.stage in TERMINAL_STAGES:
            worker.join(5)  # it reports the end before it has written the last records
        with self._deletion_lock:
            point = self.resume_point(job)
            if self.get(job.id) is not job or self.is_worker_running(job.id) or point is None:
                raise ResumeConflict("This project cannot be resumed. Start it again from the video.")
            now = datetime.now(timezone.utc).isoformat()
            job.resumes.append({"at": now, "from": point, "poseye": self.app_version})
            job.canceled = False
            job.error = job.error_code = None
            job.started_at = job.failed_at = job.cancelled_at = job.completed_at = None
            job.duration_s = job.duration_seconds = 0.0
            with self.lock:
                # The only way out of a terminal stage: a deliberate request, never a late worker event.
                job.stage, job.percent = "queued", 0
                job.stage_history.append({"stage": "queued", "at": now})
            self._emit(job, "queued", 0, "Resuming")

    def run_resumed(self, job: Job) -> None:
        self._run_worker(job, self._extract_and_continue if job.resumes[-1]["from"] == "queue" else self._continue_from_checkpoint)

    def _continue_from_checkpoint(self, job: Job, _start: float) -> None:
        """Continue from the latest step whose result is proven unchanged. Never falls back to the video by itself."""
        def stop() -> bool:
            return job.canceled

        self._emit(job, "validating", 1.0, "Checking what is already done")
        for kind, path in (("video", job.video_path), ("telemetry", job.srt_path)):
            before = job.checkpoint["inputs"].get(kind)
            # A missing file is fine: the frames made from it are checked below. A different one means the project changed.
            now = fingerprint(path, stop)["sha256"] if path and before else None
            if now and now != before:
                raise PipelineError(
                    f"The {kind} file has changed since this project was started, so it cannot be resumed. "
                    "Restore the original file, or start a new project.", "INPUT_CHANGED")

        archive = job.checkpoint.get("archive")
        if archive:
            if fingerprint(job.work_dir / "all.zip", stop) == archive:
                job.resumes[-1]["from"] = "archive"
                self._emit(job, "postprocessing", 86.0, "The finished reconstruction is intact; no need to compute it again")
                self._finish_model(job, _start)
                return
            job.checkpoint.pop("archive")

        if job.nodeodm_uuid and job.checkpoint.get("engineOptions") == self._engine_options(job):
            try:
                info = engine_for_url(job.nodeodm_url).status(job.nodeodm_uuid)
                usable = not (info.failed or info.canceled)
            except httpx.TransportError as exc:
                if job.nodeodm_url == nodeodm_url():  # The work may still be there, so do not replace it.
                    raise NodeODMError(f"The reconstruction engine did not respond: {exc}") from exc
                usable = False  # posEye was set to use another engine since
            except (TaskLost, httpx.HTTPError):
                usable = False
            if usable:
                job.resumes[-1]["from"] = "engine"
                self._emit(job, "reconstructing", 38.0, "Reconnected to the reconstruction the engine already has")
                self._await_engine(job, _start)
                return
        job.nodeodm_uuid = None

        job.resumes[-1]["from"] = "frames"
        self._emit(job, "validating", 1.0, "Checking the prepared frames")
        extract_dir = job.work_dir / "extract"
        manifest, problem = read_manifest(extract_dir / MANIFEST_NAME)
        if manifest and file_sha256(extract_dir / MANIFEST_NAME) != job.checkpoint["frames"]:
            problem = "the frame list has changed"
        if not problem:
            problem = "; ".join(verify_frames(extract_dir / "frames", manifest)[:3])
        extra = self._engine_files(job)
        if not problem and extra and fingerprint(extra[0])["sha256"] != job.gcp.get("sha256"):
            problem = "the submitted GCP file has changed"
        check = job.gcp.get("check")
        if not problem and check and fingerprint(job.work_dir / CHECK_FILE_NAME)["sha256"] != check["sha256"]:
            problem = "the submitted checkpoint file has changed"
        if problem:
            job.checkpoint = {}
            raise PipelineError(f"The prepared frames cannot be reused: {problem}. Start the project again from the video.", "CHECKPOINT_CHANGED")
        job.frames_dir = extract_dir / "frames"
        if job.pause_for_gcp and job.gcp.get("status") != "submitted":
            self._pause_for_gcp(job, _start)
            return
        self._reconstruct(job, _start, extra)

    @staticmethod
    def _engine_files(job: Job) -> list[Path]:
        """What the engine gets besides the frames: the control points, if any. Never the checkpoints."""
        return [job.work_dir / GCP_FILE_NAME] if job.gcp.get("status") == "submitted" and job.gcp.get("pointCount") else []

    def resume_with_gcp(self, job: Job) -> None:
        """Submit the staged frames plus the accepted gcp_list.txt. Never re-extracts."""
        self._run_worker(job, self._submit_staged_with_gcp)

    def _finish_cancel(self, job: Job, start: float, message: str) -> None:
        job.duration_s = round(time.monotonic() - start, 2)
        job.duration_seconds = job.duration_s
        job.cancelled_at = datetime.now(timezone.utc).isoformat()
        self._emit(job, "cancelled", job.percent, message)

    def _extract_and_continue(self, job: Job, _start: float) -> None:
        if job.canceled:
            self._finish_cancel(job, _start, "Canceled before processing began")
            return

        extract_dir = job.work_dir / "extract"
        self._emit(job, "validating", 1.0, "Checking the input files")
        def stop() -> bool:
            return job.canceled

        inputs = {
            "video": fingerprint(job.video_path, stop),
            "telemetry": fingerprint(job.srt_path, stop) if job.srt_path else None,
        }
        self._record(job, inputs=inputs)
        for kind, before in (job.reproduces.get("inputs") or {}).items():
            if before and inputs[kind] and inputs[kind]["sha256"] and inputs[kind]["sha256"] != before:
                raise PipelineError(
                    f"The {kind} file is not the one the original project used, so this would not repeat it. "
                    "Restore the original file, or start a new project.", "INPUT_CHANGED")
        self._emit(job, "extracting", 2.0, "Extracting frames")

        def on_progress(stage: str, pct: float, message: str) -> None:
            if job.canceled:
                return
            mapped = min(35.0, max(2.0, pct * 0.35))
            # Frame extraction reports its own "validating" step after the job has moved on; keep it in order.
            self._emit(job, "extracting" if stage in (None, "", "validating") else stage, mapped, message)

        record: dict[str, Any] = {}
        try:
            result = extract_frames(self._extract_config(job), progress=on_progress, should_stop=stop, record=record)
            for sample in record.get("samples", []):
                if sample["outcome"] == "kept":
                    sample["sha256"] = file_sha256(extract_dir / "frames" / sample["file"], stop)
        finally:
            inputs["video"].update(record.get("video", {}))
            if inputs["telemetry"]:
                inputs["telemetry"].update(record.get("telemetry", {}))
            self._record(job, inputs=inputs, frames=frames_section(record["samples"], record.get("filter")) if "samples" in record else None, software={
                **self._software(), "ffmpeg": record.get("ffmpeg")})

        if job.canceled:
            self._finish_cancel(job, _start, "Extraction canceled")
            return

        saved = read_project_manifest(job.work_dir / MANIFEST_FILE) or {}
        # A repeat starts with the overrides of the project it repeats, until its own manifest says otherwise.
        active = overrides(saved) if "overrides" in saved else [dict(o) for o in job.reproduces.get("overrides") or []]
        applied = None
        if active:
            applied = apply_overrides(
                frames_dir=extract_dir / "frames", samples=record.get("samples", []), active=active, video=job.video_path,
                telemetry=parse_srt(job.srt_path) if job.srt_path else [], ffmpeg=resolve_ffmpeg(),
                min_frames=self._extract_config(job).min_retained_frames)
        self._record(job, overrides=active, overridesAtRun=active, engineFrames=applied)
        job.frames_dir = extract_dir / "frames"
        job.geotagged = result.geotagged + ((applied["geotaggedAdded"] - applied["geotaggedRemoved"]) if applied else 0)
        job.frame_count = applied["frames"] if applied else len(result.frames)
        job.extract_stats = result.as_dict()
        if not job.capture_start and result.capture_start:
            job.capture_start = result.capture_start
        if not job.capture_end and result.capture_end:
            job.capture_end = result.capture_end
        if job.srt_path:
            try:
                shutil.copyfile(job.srt_path, job.work_dir / TELEMETRY_FILE)
            except OSError as exc:  # only the flight path on the map depends on it
                logger.warning("The telemetry of job %s was not kept: %s", job.id, exc)

        try:
            write_frame_manifest(job.frames_dir, extract_dir / MANIFEST_NAME)
            job.checkpoint = {
                "version": CHECKPOINT_VERSION, "madeWith": self._made_with(job),
                "inputs": {kind: entry["sha256"] for kind, entry in inputs.items() if entry},
                "frames": file_sha256(extract_dir / MANIFEST_NAME),
            }
        except Exception as exc:
            if job.pause_for_gcp:
                raise
            logger.error("Job %s cannot be resumed later, its frames were not recorded: %s", job.id, exc)

        if job.pause_for_gcp:
            self._pause_for_gcp(job, _start)
            return

        self._reconstruct(job, _start, [])

    def _pause_for_gcp(self, job: Job, _start: float) -> None:
        job.gcp = {"status": "awaiting", "framesDir": str(job.frames_dir), "frameCount": job.frame_count}
        if job.canceled:
            self._finish_cancel(job, _start, "Canceled while staging frames for GCPs")
            return
        self._emit(
            job,
            "awaiting_gcp",
            36.0,
            f"Paused: {job.frame_count} frames ready. Mark the surveyed points on them, then submit the points to continue.",
        )

    def _submit_staged_with_gcp(self, job: Job, _start: float) -> None:
        if job.canceled:
            self._finish_cancel(job, _start, "Canceled before GCP submission")
            return
        job.frames_dir = job.work_dir / "extract" / "frames"
        self._reconstruct(job, _start, self._engine_files(job))

    @staticmethod
    def _take_points(job: Job, path: Path, manifest: dict[str, Any], role: str) -> tuple[GcpValidation, Path | None]:
        """Copy an operator's file into the project and validate the copy, so the bytes checked are the bytes used."""
        what = "GCP file" if role == "control" else "Checkpoint file"
        if path.suffix.lower() != ".txt":
            return GcpValidation(errors=[f"{what} must be a .txt file."]), None
        if not path.is_file():
            return GcpValidation(errors=[f"{what} not found: {path}"]), None
        if path.stat().st_size > MAX_GCP_BYTES:
            return GcpValidation(errors=[f"{what} is larger than {MAX_GCP_BYTES // 1024} KiB."]), None
        candidate = job.work_dir / f"{role}_candidate.txt"
        try:
            shutil.copyfile(path, candidate)
        except OSError as exc:
            return GcpValidation(errors=[f"Cannot read {what}: {exc}"]), None
        return validate_gcp_file(candidate, manifest, role), candidate

    def submit_gcp(self, job: Job, gcp_path: Path | None, check_path: Path | None = None) -> GcpValidation:
        """Validate an operator's control points and checkpoints for a paused job and claim it for submission exactly once.

        Either may be missing. Without control points the model is placed by the drone's GPS, and the checkpoints show how far off that is.

        On success the job moves to "uploading" and the caller must start resume_with_gcp in a worker.
        On validation failure the job keeps waiting and the errors are returned.
        """
        with self._gcp_lock:
            if job.stage != "awaiting_gcp" or job.canceled or job.nodeodm_uuid or self.is_worker_running(job.id):
                raise GcpSubmissionConflict(f"Job '{job.id}' is not waiting for a GCP file (stage '{job.stage}').")

            manifest, manifest_problem = read_manifest(job.work_dir / "extract" / MANIFEST_NAME)
            taken: dict[str, tuple[GcpValidation, Path | None]] = {}
            if manifest is None:
                errors = [f"Cannot submit: {manifest_problem}."]
            elif not gcp_path and not check_path:
                errors = ["Choose a file with control points, checkpoints or both."]
            elif not gcp_path and not job.geotagged:
                errors = ["Without control points the model is placed by the drone's GPS, and no frame has a GPS position. Add control points."]
            elif not (errors := verify_frames(job.work_dir / "extract" / "frames", manifest)):
                taken = {role: self._take_points(job, path, manifest, role)
                         for role, path in (("control", gcp_path), ("checkpoint", check_path)) if path}
                errors = [e for v, _ in taken.values() for e in v.errors]
            control = taken["control"][0] if "control" in taken else None
            check = taken["checkpoint"][0] if "checkpoint" in taken else None
            if check and not errors:
                errors = checkpoints.check_independent(control and control.summary["crsHeader"], control.points if control else [],
                                                       check.summary["crsHeader"], check.points, flight_position(job.work_dir / "extract" / "frames"))
            result = GcpValidation(errors=errors, warnings=[w for v, _ in taken.values() for w in v.warnings], summary=(control or check or GcpValidation()).summary)

            now = datetime.now(timezone.utc).isoformat()
            if not result.ok:
                for _, candidate in taken.values():
                    if candidate:
                        candidate.unlink(missing_ok=True)
                job.gcp["lastRejection"] = {"at": now, "errors": result.errors[:50], "warnings": result.warnings[:50]}
                self.persist(job)
                return result

            for role, name in (("control", GCP_FILE_NAME), ("checkpoint", CHECK_FILE_NAME)):
                if role in taken:
                    os.replace(taken[role][1], job.work_dir / name)
            job.gcp = {
                **job.gcp,
                **(control.summary if control else {"pointCount": 0, "observationCount": 0, "framesReferenced": 0}),
                "checkpointCount": check.summary["pointCount"] if check else 0,
                "check": {**check.summary, "sourcePath": str(check_path)} if check else None,
                "status": "submitted",
                "sourcePath": str(gcp_path) if gcp_path else None,
                "submittedAt": now,
                "warnings": result.warnings,
            }
            job.gcp.pop("lastRejection", None)
            counts = " and ".join(f"{v.summary['pointCount']} {kind}" for v, kind in ((control, "control points"), (check, "checkpoints")) if v)
            self._emit(job, "uploading", 36.0, f"Accepted {counts}. Submitting staged frames")
            if job.stage != "uploading":
                # A concurrent cancel won; nothing was submitted.
                raise GcpSubmissionConflict(f"Job '{job.id}' was {job.stage} before submission.")
            return result

    def _stop_orphaned_tasks(self) -> None:
        """The engine keeps computing for a job that posEye abandoned; free it for the next job. Finished work is kept."""
        for old in self.list():
            if old.stage not in TERMINAL_STAGES - {"ready"} or not old.nodeodm_uuid:
                continue
            client = engine_for_url(old.nodeodm_url)
            try:
                if client.status(old.nodeodm_uuid).completed:
                    continue
                client.cancel(old.nodeodm_uuid)
            except httpx.TransportError:
                return  # The upload that follows reports an engine that does not answer.
            except (TaskLost, httpx.HTTPError):
                pass
            old.nodeodm_uuid = None
            self.persist(old)

    def _reconstruct(self, job: Job, _start: float, extra_files: list[Path]) -> None:
        if job.nodeodm_uuid:
            raise NodeODMError(f"Job {job.id} was already submitted to NodeODM as task {job.nodeodm_uuid}")
        frames_dir = job.frames_dir
        self._emit(job, "uploading", 36.0, f"Uploading {job.frame_count} frames to NodeODM")

        job.nodeodm_url = nodeodm_url()
        client = engine_for_url(job.nodeodm_url)
        self._stop_orphaned_tasks()
        options = self._engine_options(job)
        uuid_task = client.submit(
            frames_dir,
            options,
            extra_files=extra_files,
        )
        job.nodeodm_uuid = uuid_task
        if job.checkpoint:
            job.checkpoint["engineOptions"] = options
        self.persist(job)
        self._record_engine(job, client, options)

        if job.canceled:
            client.cancel(uuid_task)
            self._finish_cancel(job, _start, "Task canceled during upload")
            return

        self._emit(job, "reconstructing", 38.0, "NodeODM photogrammetry reconstruction started")
        self._await_engine(job, _start)

    def _await_engine(self, job: Job, _start: float) -> None:
        client, uuid_task = engine_for_url(job.nodeodm_url), job.nodeodm_uuid
        try:
            task_info = client.wait(
                uuid_task,
                progress=lambda s, p, m: self._emit(job, "reconstructing", min(85.0, max(38.0, 38.0 + (p * 0.47))), m),
                should_stop=lambda: job.canceled,
            )
        except TaskLost:
            job.nodeodm_uuid = None  # Nothing to reconnect to; a resume sends the frames again.
            raise

        if task_info and getattr(task_info, "gpu_sift_detected", False):
            job.georeferencing["gpuSiftUsed"] = True
            try:
                from orchestrator.system import set_odm_gpu_confirmed
                set_odm_gpu_confirmed(True)
            except Exception:
                pass

        if job.canceled:
            client.cancel(uuid_task)
            self._finish_cancel(job, _start, "Task canceled during reconstruction")
            return

        self._emit(job, "postprocessing", 86.0, "Downloading reconstruction assets from NodeODM")
        archive = client.fetch_output(uuid_task, "all.zip", job.work_dir / "all.zip")
        if job.checkpoint:
            job.checkpoint["archive"] = fingerprint(archive, lambda: job.canceled)
            self.persist(job)
        self._finish_model(job, _start)

    @staticmethod
    def _check_accuracy(job: Job, unpacked: Path) -> dict[str, Any]:
        """Compare the finished reconstruction with the checkpoints. A failure is reported and never costs the user the model."""
        try:
            manifest, problem = read_manifest(job.work_dir / "extract" / MANIFEST_NAME)
            if manifest is None:
                raise checkpoints.CheckpointError(f"The marks cannot be used: {problem}.")
            points = {}
            for role, name, record in (("checkpoint", CHECK_FILE_NAME, job.gcp["check"]), ("control", GCP_FILE_NAME, job.gcp)):
                if role == "control" and not record.get("pointCount"):
                    continue
                found = validate_gcp_file(job.work_dir / name, manifest, role)
                if not found.ok or found.summary["sha256"] != record["sha256"]:
                    raise checkpoints.CheckpointError(f"{name} is missing or has changed since it was submitted.")
                points[role] = (record["crsHeader"], found.points)
            sizes = {f["name"]: (f["width"], f["height"]) for f in manifest["files"]}
            return checkpoints.compare(unpacked, sizes, *points["checkpoint"], *points.get("control", ()))
        except Exception as exc:
            if not isinstance(exc, checkpoints.CheckpointError):
                logger.exception("The checkpoints of job %s could not be compared", job.id)
            reason = str(exc) if isinstance(exc, checkpoints.CheckpointError) else "The comparison failed. The log has the details."
            return {"checkpoints": None, "checkpointValidation": "failed", "checkpointReport": {
                "submitted": job.gcp["check"]["pointCount"], "points": [], "warnings": [], "problem": reason}}

    def _finish_model(self, job: Job, _start: float) -> None:
        self._emit(job, "postprocessing", 88.0, "Unpacking NodeODM outputs safely")
        shutil.rmtree(job.work_dir / "odm", ignore_errors=True)  # files of an earlier attempt must not mix with these
        unpacked = extract_all_zip(job.work_dir / "all.zip", job.work_dir / "odm")

        self._emit(job, "converting", 90.0, "Validating and converting mesh to GLB")

        # Determine genuine geospatial accuracy and CRS
        is_geo, geo_meta = _inspect_georeferencing(unpacked, job.geotagged)
        job.is_georeferenced = is_geo
        job.georeferencing.update(geo_meta)
        job.accuracy = parse_odm_accuracy(unpacked)
        if job.accuracy.get("source") == GCP_GEOJSON_PATH and job.accuracy.get("controlPoints"):
            # ODM aligned to GCPs, not consumer GPS; checkpointValidationStatus stays "unvalidated".
            job.georeferencing["metricScaleStatus"] = "gcp_control"
        if self._engine_files(job):
            found = job.accuracy.get("source") == GCP_GEOJSON_PATH
            job.gcp["engineResiduals"] = "found" if found else "missing"
            if not found:
                job.gcp["engineResidualsNote"] = (
                    f"A GCP file was submitted but the engine output has no {GCP_GEOJSON_PATH}; "
                    "do not assume the model was aligned to the GCPs. Check the task log."
                )
        if job.gcp.get("check"):
            job.accuracy = {**job.accuracy, **self._check_accuracy(job, unpacked)}
            if job.accuracy["checkpoints"]:
                job.georeferencing["checkpointValidationStatus"] = "evaluated"
        job.provenance = TimestampProvenance(
            video_recording_start=job.extract_stats.get("videoCreationTime") or job.extract_stats.get("telemetryStart") or job.capture_start,
            telemetry_coverage_start=job.extract_stats.get("telemetryStart") or job.capture_start,
            telemetry_coverage_end=job.extract_stats.get("telemetryEnd") or job.capture_end,
            first_extracted_frame_time=job.extract_stats.get("firstFrameTimestamp") or job.capture_start,
            last_extracted_frame_time=job.extract_stats.get("lastFrameTimestamp") or job.capture_end,
            video_creation_time=job.extract_stats.get("videoCreationTime"),
            srt_telemetry_time=job.capture_start,
            capture_start=job.capture_start,
            capture_end=job.capture_end,
            flight_duration_s=job.extract_stats.get("duration"),
            reconstruction_duration_s=round(time.monotonic() - _start, 2),
            report_generation_time=datetime.now(timezone.utc).isoformat(),
            provenance_source="telemetry_srt" if job.srt_path else ("exif" if job.geotagged > 0 else "video_container"),
        ).as_dict()

        textured = unpacked / "odm_texturing" / "odm_textured_model_geo.obj"
        if not textured.is_file():
            textured = next(unpacked.rglob("*.obj"), None) or next(unpacked.rglob("*.glb"), None)
        if textured is None:
            raise ConvertError("NodeODM output did not include a 3D mesh")

        model_transform: dict[str, Any] = {}
        glb = convert_textured_model(textured, job.work_dir / "model.glb", transform_out=model_transform)
        model_info = validate_glb(glb)
        job.glb_path = glb
        job.model_stats = model_info
        job.georeferencing["modelTransform"] = model_transform

        self._emit(job, "converting", 98.0, "Recording what was made")
        self._record(job, outputs=[
            {"name": name, **fingerprint(path, lambda: job.canceled)} for name, path in export_files(job.work_dir).items()])
        self._record(job, alignment=alignment_record(job.work_dir, job.accuracy))

        job.duration_s = round(time.monotonic() - _start, 2)
        job.duration_seconds = job.duration_s
        job.completed_at = datetime.now(timezone.utc).isoformat()
        self._emit(job, "ready", 100.0, "Model ready")

    def _record_engine(self, job: Job, client: ProcessingEngine, options: list[dict[str, str]]) -> None:
        """What the engine says it is and which options it kept; both stay empty if it does not say."""
        try:
            info = client.health()
        except Exception:
            info = {}
        try:
            accepted = client.status(job.nodeodm_uuid).raw.get("options")
        except Exception:
            accepted = None
        self._record(job, engine={
            "name": info.get("engine"), "engineVersion": info.get("engineVersion"), "nodeVersion": info.get("version"),
            "image": running_engine_image(job.nodeodm_url), "requestedOptions": options, "acceptedOptions": accepted,
        })

    def _run_worker(self, job: Job, body) -> None:
        with self.lock:
            if job.id in self._workers and self._workers[job.id].is_alive():
                raise RuntimeError(f"A worker is already running for job {job.id}")
            self._workers[job.id] = threading.current_thread()

        _start = time.monotonic()
        try:
            with self.lock:
                self._line.append(job.id)
            try:
                while ahead := self._line.index(job.id):
                    self._emit(job, job.stage, job.percent, f"Waiting for {ahead} other project{'s' if ahead > 1 else ''} to finish")
                    if job.canceled:
                        self._finish_cancel(job, _start, "Canceled before processing began")
                        return
                    time.sleep(0.25)
                _start = time.monotonic()
                if not job.started_at:
                    job.started_at = datetime.now(timezone.utc).isoformat()
                    self.persist(job)
                body(job, _start)
            finally:
                with self.lock:
                    self._line.remove(job.id)
        except (ExtractCanceledError, ):
            job.duration_s = round(time.monotonic() - _start, 2)
            job.duration_seconds = job.duration_s
            job.cancelled_at = datetime.now(timezone.utc).isoformat()
            self._emit(job, "cancelled", job.percent, "Job canceled by operator")
        except (ExtractError, PipelineError, NodeODMError, ConvertError) as exc:
            job.duration_s = round(time.monotonic() - _start, 2)
            job.duration_seconds = job.duration_s
            if job.canceled:
                job.cancelled_at = datetime.now(timezone.utc).isoformat()
                self._emit(job, "cancelled", job.percent, "Job canceled by operator")
                return
            error_code = getattr(exc, "code", None) or "NODEODM_FAILED"
            job.error = self._enrich_error(exc, error_code)
            job.error_code = error_code
            job.failed_at = datetime.now(timezone.utc).isoformat()
            self._emit(job, "error", job.percent, job.error)
        except Exception as exc:
            job.duration_s = round(time.monotonic() - _start, 2)
            job.duration_seconds = job.duration_s
            if job.canceled:
                job.cancelled_at = datetime.now(timezone.utc).isoformat()
                self._emit(job, "cancelled", job.percent, "Job canceled by operator")
                return
            job.error = str(exc)
            job.error_code = "UNKNOWN"
            job.failed_at = datetime.now(timezone.utc).isoformat()
            try:
                (job.work_dir / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            except OSError as write_exc:
                logger.warning("Could not write the error details of job %s: %s", job.id, write_exc)
            self._emit(job, "error", job.percent, str(exc))
        finally:
            with self.lock:
                self._workers.pop(job.id, None)
                if job.canceled and job.stage not in TERMINAL_STAGES:
                    job.stage = "cancelled"
                    job.message = "Job canceled"
                    job.stage_history.append({"stage": "cancelled", "at": datetime.now(timezone.utc).isoformat()})
                    if not job.cancelled_at:
                        job.cancelled_at = datetime.now(timezone.utc).isoformat()
                    self.persist(job)
            self._record(job)
