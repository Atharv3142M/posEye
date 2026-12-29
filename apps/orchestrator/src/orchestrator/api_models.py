"""Request and response models shared by the API route modules, and the job serializer.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field, FiniteFloat
from orchestrator.jobs import point_cloud_file
from fastapi import APIRouter
from orchestrator import main as _main

router = APIRouter()


class CreateJob(BaseModel):

    videoPath: str

    srtPath: str | None = None

    preset: str | None = None

    generateMasks: bool = False

    name: str | None = None

    description: str | None = None

    fps: float | None = None

    blurThreshold: float | None = None

    captureStart: str | None = None

    captureEnd: str | None = None

    pauseForGcp: bool = False

    captureCheck: dict | None = None  # {"warnings": int, "reason": str}: what the person saw and why they went on anyway

class SubmitGcp(BaseModel):

    gcpPath: str = ""  # control points, which the engine aligns the model to

    checkPath: str = ""  # checkpoints, which the engine never gets

class TaggedPoint(BaseModel):
    id: str
    x: float
    y: float
    z: float
    role: Literal["control", "checkpoint"] = "control"

class TaggedObservation(BaseModel):
    pointId: str
    frame: str
    px: float
    py: float

class ExportGcpTags(BaseModel):
    crsHeader: str
    points: list[TaggedPoint]
    observations: list[TaggedObservation]

class JobOut(BaseModel):

    id: str

    name: str = ""

    description: str = ""

    stage: str

    percent: float

    message: str

    error: str | None = None

    geotagged: int = 0

    frameCount: int = 0

    preset: str

    hasModel: bool = False

    isGeoreferenced: bool = False

    georeferencing: dict = {}

    modelStats: dict = {}

    captureStart: str | None = None

    captureEnd: str | None = None

    accuracy: dict = {}

    provenance: dict = {}

    createdAt: str = ""

    updatedAt: str = ""

    videoPath: str = ""

    srtPath: str | None = None

    fps: float = 3.0

    blurThreshold: float = 40.0

    errorCode: str | None = None

    extract: dict = {}

    assets: dict = {}

    durationS: float = 0.0

    durationSeconds: float = 0.0

    heightRetryAvailable: bool = False  # the camera heights warned on a finished project that has not been retried yet

    startedAt: str | None = None

    completedAt: str | None = None

    failedAt: str | None = None

    cancelledAt: str | None = None

    pauseForGcp: bool = False

    gcp: dict = {}

    reproduces: str | None = None

    resumeFrom: str | None = None  # "queue", "frames", "engine" or "archive"; None when it can only start again

class ProbeBody(BaseModel):

    videoPath: str

class ImportGrants(BaseModel):

    paths: list[str]

class TelemetryProbeBody(BaseModel):

    srtPath: str

class CaptureProbeBody(BaseModel):

    videoPath: str

    srtPath: str | None = None

    blurThreshold: float | None = None


class DiskCheckBody(BaseModel):
    videoPath: str
    fps: float = 3.0


class OverrideBody(BaseModel):
    index: int
    reason: str
    action: str = "exclude"


class Drawing(BaseModel):
    type: Literal["note", "line", "area"]
    points: list[tuple[FiniteFloat, FiniteFloat]]

class DrawingText(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    note: str = Field(max_length=10_000)

class VolumeBase(BaseModel):
    """A level plane at `heightM` metres, or the other height layer."""
    type: Literal["plane", "layer"]
    heightM: FiniteFloat | None = None
    layer: Literal["dsm", "dtm"] | None = None

class Volume(BaseModel):
    surface: Literal["dsm", "dtm"]
    base: VolumeBase
    points: list[tuple[FiniteFloat, FiniteFloat]]

class VolumeSettings(BaseModel):
    surface: Literal["dsm", "dtm"]
    base: VolumeBase

def _height_retry_available(job) -> bool:
    """True when a finished project's camera heights warned and no GPS-accuracy retry exists for it yet."""
    if job.stage != "ready" or job.gps_accuracy is not None or job.height_retry_of:
        return False
    try:
        heights = _main.height_agreement(job.work_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return bool(heights and heights.get("status") == "warn")

def _out(job) -> JobOut:

    odm_dir = job.work_dir / "odm"

    return JobOut(

        id=job.id,

        name=job.name,

        description=job.description,

        stage=job.stage,

        percent=job.percent,

        message=job.message,

        error=job.error,

        geotagged=job.geotagged,

        frameCount=job.frame_count,

        preset=job.preset,

        hasModel=bool(job.glb_path and job.glb_path.is_file()),

        isGeoreferenced=bool(getattr(job, "is_georeferenced", False)),

        georeferencing=getattr(job, "georeferencing", {}),

        modelStats=getattr(job, "model_stats", {}),

        captureStart=getattr(job, "capture_start", None),

        captureEnd=getattr(job, "capture_end", None),

        accuracy=getattr(job, "accuracy", {}),

        provenance=getattr(job, "provenance", {}),

        createdAt=job.created_at,

        updatedAt=job.updated_at,

        videoPath=str(job.video_path),

        srtPath=str(job.srt_path) if job.srt_path else None,

        fps=job.fps,

        blurThreshold=job.blur_threshold,

        errorCode=job.error_code,

        extract=job.extract_stats,

        assets={

            "glb": bool(job.glb_path and job.glb_path.is_file()),

            "laz": point_cloud_file(odm_dir) is not None,

            "orthophoto": odm_dir.exists() and any(odm_dir.rglob("*orthophoto*.tif")),

            "dsm": odm_dir.exists() and any(odm_dir.rglob("*dsm*.tif")),

            "dtm": odm_dir.exists() and any(odm_dir.rglob("*dtm*.tif")),

            "report": odm_dir.exists() and any(odm_dir.rglob("*report*.pdf")),

        },

        durationS=getattr(job, "duration_s", 0.0),

        durationSeconds=getattr(job, "duration_seconds", getattr(job, "duration_s", 0.0)),

        heightRetryAvailable=_height_retry_available(job),

        startedAt=getattr(job, "started_at", None),

        completedAt=getattr(job, "completed_at", None),

        failedAt=getattr(job, "failed_at", None),

        cancelledAt=getattr(job, "cancelled_at", None),

        pauseForGcp=job.pause_for_gcp,

        gcp=job.gcp,

        reproduces=job.reproduces.get("projectId"),

        resumeFrom=_main.store.resume_point(job),

    )
