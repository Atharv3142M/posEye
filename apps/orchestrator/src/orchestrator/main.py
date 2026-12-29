from __future__ import annotations



import asyncio

import collections

import json

import os

import secrets

import shutil

import sys

import tempfile

import threading
import time

from contextlib import asynccontextmanager

from datetime import datetime, timezone

from pathlib import Path

from typing import Literal



import psutil
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from pydantic import BaseModel, Field, FiniteFloat



from orchestrator import annotations
from orchestrator.cameras import height_agreement
from orchestrator import history
from orchestrator import tagdraft
from orchestrator.checkpoints import check_independent
from orchestrator.gcp import CHECK_FILE_NAME, GCP_FILE_NAME, MANIFEST_NAME, build_gcp_text, read_manifest, validate_gcp_file
from orchestrator.geomap import MapUnavailable, describe_map, flight_position, project_grid, tile
from orchestrator.overrides import OverrideError, clear_override, engine_frames, overrides, pending_changes, set_override, stale_outputs
from orchestrator.replay import FRAME_NAME, ReplayUnavailable, describe_replay, video_response

from orchestrator.jobs import GcpSubmissionConflict, JobStore, ResumeConflict, export_files, point_cloud_file

from orchestrator.manifest import ManifestError, compare

from orchestrator import disk_estimate, projects_lock, quality
from orchestrator.presets import detect_preset

from orchestrator.system import jobs_root, system_diagnostics_report, system_status
from orchestrator.terrain import describe_heights, height_tile, heights_at



ORCHESTRATOR_VERSION = "1.1.0-beta.1"



JOBS_ROOT = jobs_root()

MIN_FREE_BYTES = 5 * 1024**3  # frames, the engine archive and its unpacked copy all land on this drive
MIN_AVAILABLE_RAM_BYTES = 2 * 1024**3  # below this the engine swaps to disk and runs for days; refuse before queueing

# One writer per projects folder: taken before the store reconciles it, so a second copy of the app,
# or posEye-cli on the same folder, fails with a message instead of corrupting project records.
try:
    _PROJECTS_LOCK = projects_lock.acquire(JOBS_ROOT, f"posEye app {ORCHESTRATOR_VERSION}", wait_s=5.0)
except projects_lock.ProjectsFolderBusy as exc:
    # The desktop app shows this line from the backend's output: say what holds the folder and what to close.
    print(f"posEye cannot start: {exc}", file=sys.stderr, flush=True)
    raise SystemExit(5)
store = JobStore(JOBS_ROOT, ORCHESTRATOR_VERSION)



_STATUS_CACHE: dict | None = None

_STATUS_CHECKED = 0.0

_STATUS_LOCK = threading.Lock()

_STATUS_REFRESH = threading.Lock()



# Per-launch API token for local API security (empty string disables auth in dev/tests if env not set)

API_TOKEN = os.environ.get("DT_API_TOKEN", "")
GRANT_TOKEN = os.environ.get("DT_GRANT_TOKEN", "")



# ---------------------------------------------------------------------------

# In-memory circular buffer for orchestrator-level log entries

# ---------------------------------------------------------------------------

_APP_LOG: collections.deque[dict] = collections.deque(maxlen=500)





def _app_log(level: str, message: str) -> None:

    _APP_LOG.append(

        {

            "ts": datetime.now(timezone.utc).isoformat(),

            "level": level,

            "message": message,

        }

    )

    print(message, flush=True)





@asynccontextmanager

async def lifespan(app: FastAPI):

    # Startup diagnostics

    try:

        import fastapi as _fastapi

        import trimesh as _trimesh

        import httpx as _httpx



        fa_ver = getattr(_fastapi, "__version__", "?")

        tm_ver = getattr(_trimesh, "__version__", "?")

        hx_ver = getattr(_httpx, "__version__", "?")

    except Exception:

        fa_ver = tm_ver = hx_ver = "?"



    py_ver = sys.version.split()[0]

    _app_log(

        "INFO",

        f"posEye orchestrator v{ORCHESTRATOR_VERSION} started — Python {py_ver} | "

        f"fastapi={fa_ver} trimesh={tm_ver} httpx={hx_ver}",

    )

    threading.Thread(target=_refresh_status_cache, name="poseye-status", daemon=True).start()

    yield





app = FastAPI(title="posEye Orchestrator", version=ORCHESTRATOR_VERSION, lifespan=lifespan)



# Allowed CORS origins: restricted strictly to desktop Electron origins and local development hosts

DEFAULT_ALLOWED_ORIGINS = [

    "poseye://app",

    "http://127.0.0.1:5173",

    "http://localhost:5173",

]

_env_origins = os.environ.get("DT_ALLOWED_ORIGINS")

allowed_origins = list(DEFAULT_ALLOWED_ORIGINS)

if _env_origins:

    for _o in _env_origins.split(","):

        _o = _o.strip()

        if _o and _o not in allowed_origins:

            allowed_origins.append(_o)



app.add_middleware(

    CORSMiddleware,

    allow_origins=allowed_origins,

    allow_credentials=False,

    allow_methods=["GET", "POST", "DELETE", "OPTIONS", "HEAD"],

    allow_headers=["*"],

)





# Token authentication dependency

bearer_scheme = HTTPBearer(auto_error=False)





def verify_api_token(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> None:

    if not API_TOKEN:

        return

    token = None

    if creds:

        token = creds.credentials

    if not token:

        token = request.headers.get("x-api-token")

    if not secrets.compare_digest((token or "").encode(), API_TOKEN.encode()):

        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing API token")





from orchestrator.import_paths import REGISTRY, ImportNotAllowed


def _known_import_paths() -> list[Path]:

    known: list[Path] = []

    for job in store.jobs.values():

        for attr in ("video_path", "srt_path"):

            value = getattr(job, attr, None)

            if value:

                known.append(Path(value))

    return known


def _import(raw: str | None) -> Path:

    try:

        return REGISTRY.check(raw, _known_import_paths())

    except ImportNotAllowed as exc:

        raise HTTPException(403, str(exc)) from exc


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





@app.exception_handler(Exception)

async def unhandled(_: Request, exc: Exception) -> JSONResponse:

    if isinstance(exc, HTTPException):

        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    return JSONResponse(status_code=500, content={"error": str(exc), "stage": "unknown"})





# ---------------------------------------------------------------------------

# Health endpoint (service identity & version contract)

# ---------------------------------------------------------------------------

def _checking_status() -> dict:

    pending = {"ok": False, "status": "checking", "message": "Checking…", "version": "", "recovery": ""}

    return {

        "docker": dict(pending),

        "nodeodm": {**pending, "url": ""},

        "ffmpeg": {**pending, "detected": False, "path": None},

        "gpuAvailable": False,

        "gpuName": None,

        "nvidiaSmiAvailable": False,

        "cudaAvailable": False,

        "nodeodmAcceleration": "checking",

        "message": "Checking hardware…",

    }





def _refresh_status_cache() -> None:

    if not _STATUS_REFRESH.acquire(blocking=False):

        return  # a check is already running; each one starts several processes

    try:

        _refresh_status()

    finally:

        _STATUS_REFRESH.release()


def _refresh_status() -> None:

    global _STATUS_CACHE, _STATUS_CHECKED

    before = _STATUS_CACHE or {}

    def changed(service: str) -> bool:

        return before.get(service, {}).get("ok") != data.get(service, {}).get("ok")

    try:

        data = system_status()

    except Exception as exc:

        _app_log("ERROR", f"[posEye] system_status() check failed: {exc}")

        data = _checking_status()

        data["docker"]["status"] = "error"

        data["docker"]["message"] = str(exc)

    else:

        ffmpeg = data.get("ffmpeg", {})

        if not changed("ffmpeg"):

            pass

        elif ffmpeg.get("ok"):

            _app_log("INFO", f"[posEye] ffmpeg: detected at {ffmpeg.get('path')}")

        else:

            _app_log("WARNING", f"[posEye] ffmpeg: NOT detected — {ffmpeg.get('error', 'not found')}")

        docker = data.get("docker", {})

        if not changed("docker"):

            pass

        elif docker.get("ok"):

            _app_log("INFO", f"[posEye] Docker: Running {docker.get('version', '')}")

        else:

            _app_log("WARNING", "[posEye] Docker: not available or not running")

        nodeodm = data.get("nodeodm", {})

        if not changed("nodeodm"):

            pass

        elif nodeodm.get("ok"):

            _app_log("INFO", f"[posEye] NodeODM: Connected at {nodeodm.get('url')}")

        else:

            _app_log("WARNING", f"[posEye] NodeODM: not reachable at {nodeodm.get('url')} — is Docker running?")

    with _STATUS_LOCK:

        _STATUS_CACHE = data

        _STATUS_CHECKED = time.monotonic()





def _status_snapshot() -> dict:

    with _STATUS_LOCK:

        if _STATUS_CACHE is not None:

            return _STATUS_CACHE

    return _checking_status()





@app.get("/health")

def health() -> dict:

    status = _status_snapshot()

    # The app polls only this endpoint, so it has to notice an engine that starts or stops later.
    if time.monotonic() - _STATUS_CHECKED > (30 if status.get("nodeodm", {}).get("ok") else 4):

        threading.Thread(target=_refresh_status_cache, name="poseye-status", daemon=True).start()

    not_running = {"ready", "error", "cancelled", "interrupted", "awaiting_gcp"}

    active_jobs = sum(1 for j in store.jobs.values() if j.stage not in not_running)

    return {

        "serviceId": "poseye-orchestrator",

        "product": "posEye",

        "component": "Orchestrator",

        "orchestratorVersion": ORCHESTRATOR_VERSION,

        "ok": True,

        "defaultPreset": detect_preset(),

        "ffmpeg": status.get("ffmpeg"),

        "nodeodm": status.get("nodeodm"),

        "docker": status.get("docker"),

        "gpu": {

            "available": status.get("gpuAvailable", False),

            "name": status.get("gpuName"),

            "nvidiaSmi": status.get("nvidiaSmiAvailable", False),

            "cuda": status.get("cudaAvailable", False),

            "acceleration": status.get("nodeodmAcceleration"),

            "message": status.get("message"),

        },

        "pythonVersion": sys.version.split()[0],

        "activeJobs": active_jobs,

    }





def _store_status(data: dict) -> None:

    global _STATUS_CACHE

    with _STATUS_LOCK:

        _STATUS_CACHE = data





@app.get("/system/status", dependencies=[Depends(verify_api_token)])

def get_system() -> dict:

    with _STATUS_LOCK:

        cached = _STATUS_CACHE

    if cached is not None and cached.get("docker", {}).get("status") != "checking":

        threading.Thread(target=_refresh_status_cache, name="poseye-status", daemon=True).start()

        return cached

    data = system_status()

    _store_status(data)

    return data





class ProbeBody(BaseModel):

    videoPath: str





class ImportGrants(BaseModel):

    paths: list[str]


@app.post("/import-grants")
def grant_imports(body: ImportGrants, request: Request) -> dict:

    """Record files the user chose in the app's dialog or dropped on the window.

    Needs DT_GRANT_TOKEN in the X-Grant-Token header. The desktop main process holds
    that secret and the renderer does not, so the ordinary API token cannot grant files.
    """

    if not GRANT_TOKEN or not secrets.compare_digest(
        (request.headers.get("x-grant-token") or "").encode(), GRANT_TOKEN.encode()
    ):
        raise HTTPException(403, "Granting files needs the grant token from the app")

    granted = 0

    for raw in body.paths[:100]:

        try:

            REGISTRY.grant(raw)

        except FileNotFoundError as exc:

            raise HTTPException(400, str(exc)) from exc

        granted += 1

    return {"granted": granted}


@app.post("/probe/video", dependencies=[Depends(verify_api_token)])

def probe_video_endpoint(body: ProbeBody) -> dict:

    from pipeline.probe import probe_video



    video = _import(body.videoPath)

    try:

        info = probe_video(video)

    except Exception as exc:

        raise HTTPException(400, str(exc)) from exc



    default_fps = 3.0

    estimated_frames = int((info.duration_s or 0) * default_fps) if info.duration_s else None



    dur_s = info.duration_s or 0

    minutes = int(dur_s // 60)

    seconds = int(dur_s % 60)

    dur_str = f"{minutes}m {seconds}s" if minutes else f"{seconds}s"

    res_str = f"{info.width}×{info.height}" if info.width and info.height else "?"

    fps_str = f"{info.fps:.0f}fps" if info.fps else "?"

    size_mb = round((info.size_bytes or 0) / 1024 / 1024, 0)

    size_str = f"{int(size_mb)}MB"

    summary = f"{dur_str} · {res_str} · {fps_str} · {size_str}"



    return {

        "path": str(info.path),

        "durationS": info.duration_s,

        "estimatedDuration": info.duration_s,

        "width": info.width,

        "height": info.height,

        "fps": info.fps,

        "sizeBytes": info.size_bytes,

        "name": info.path.name,

        "estimatedFrames": estimated_frames,

        "summary": summary,

    }





class TelemetryProbeBody(BaseModel):

    srtPath: str


@app.post("/probe/telemetry", dependencies=[Depends(verify_api_token)])

def probe_telemetry(body: TelemetryProbeBody) -> dict:

    """Say before processing whether an SRT really holds positions; without them the model has no metric scale."""

    from pipeline.srt import describe, parse_srt

    srt = _import(body.srtPath)

    try:

        samples = parse_srt(srt)

    except OSError as exc:

        raise HTTPException(400, f"Could not read the telemetry file: {exc.strerror}") from exc

    return describe(samples)


class CaptureProbeBody(BaseModel):

    videoPath: str

    srtPath: str | None = None

    blurThreshold: float | None = None


@app.post("/probe/capture", dependencies=[Depends(verify_api_token)])

def probe_capture(body: CaptureProbeBody) -> dict:
    """Capture warnings measured on a sample of frames, before processing starts. Heuristics, not a prediction."""

    from pipeline import coverage_estimate
    from pipeline.capture_check import assess
    from pipeline.capture_sample import SampleError, sample_flight
    from pipeline.probe import probe_video, video_timing
    from pipeline.srt import describe, parse_srt

    video = _import(body.videoPath)
    try:
        info = probe_video(video)
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        timing = video_timing(video)
    except Exception:
        timing = None  # the packet read can fail on a damaged file; the other checks still run
    telemetry = None
    coverage = None
    if body.srtPath:
        try:
            srt_samples = parse_srt(_import(body.srtPath))
        except OSError as exc:
            raise HTTPException(400, f"Could not read the telemetry file: {exc.strerror}") from exc
        telemetry = describe(srt_samples)
        coverage = coverage_estimate.estimate(srt_samples)
    threshold = body.blurThreshold if body.blurThreshold and body.blurThreshold > 0 else 40.0
    try:
        sample = sample_flight(video, info.duration_s or 0.0)
    except SampleError as exc:
        raise HTTPException(400, str(exc)) from exc
    result = assess(video={"durationS": info.duration_s}, timing=timing, telemetry=telemetry,
                    sharpness=sample["sharpness"], blur_threshold=threshold, movement=sample["movement"],
                    texture=sample["texture"], repeats=sample["repeats"])
    return {**result, "sampledFrames": len(sample["sharpness"]), "blurThreshold": threshold, "coverageEstimate": coverage}


class DiskCheckBody(BaseModel):
    videoPath: str
    fps: float = 3.0


@app.post("/probe/disk", dependencies=[Depends(verify_api_token)])
def probe_disk_endpoint(body: DiskCheckBody) -> dict:
    """Approximate disk space a project from this video needs, against the free space on the projects drive.
    Returns null as the estimate when the video cannot be probed, so the screen says so rather than guessing."""
    video = _import(body.videoPath)
    if not video.is_file():
        raise HTTPException(400, f"Video not found: {video}")
    fps = body.fps if body.fps and body.fps > 0 else 3.0
    plan = disk_estimate.project_disk(video, fps, JOBS_ROOT)
    return {"estimate": plan}


@app.get("/presets/default", dependencies=[Depends(verify_api_token)])

def default_preset() -> dict:

    return {"preset": detect_preset()}





@app.post("/jobs", response_model=JobOut, dependencies=[Depends(verify_api_token)])

async def create_job(body: CreateJob) -> JobOut:

    return _start_job(body)


@app.post("/jobs/{job_id}/reproduce", response_model=JobOut, dependencies=[Depends(verify_api_token)])
async def reproduce_job(job_id: str) -> JobOut:
    """Run a project again from the same files and settings, as a new project."""
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    inputs = _manifest(job).get("inputs") or {}
    return _start_job(
        CreateJob(
            videoPath=str(job.video_path), srtPath=str(job.srt_path) if job.srt_path else None, preset=job.preset,
            generateMasks=job.generate_masks, name=f"{job.name} (repeat)", description=job.description, fps=job.fps,
            blurThreshold=job.blur_threshold, captureStart=job.capture_start, captureEnd=job.capture_end, pauseForGcp=job.pause_for_gcp,
        ),
        # The worker checks these before it extracts anything; hashing a long video here would block the request.
        # The repeat applies the same frame overrides, so it uses the same frames as the project it repeats.
        {"projectId": job.id, "inputs": {kind: (inputs.get(kind) or {}).get("sha256") for kind in ("video", "telemetry")},
         "overrides": overrides(_manifest(job))},
    )


@app.post("/jobs/{job_id}/retry-heights", response_model=JobOut, dependencies=[Depends(verify_api_token)])
async def retry_heights(job_id: str) -> JobOut:
    """Run a finished project again with the engine's GPS prior at 1 m, when its camera heights warned.

    The original project is not changed. The retry is a new project, linked to the first one, and the manifest of
    the retry records both height checks. Nothing starts unless the person asks for it.
    """
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "Finish the project before retrying it.")
    if job.gps_accuracy is not None or job.height_retry_of:
        raise HTTPException(409, "This project is already a height retry.")
    try:
        heights = height_agreement(job.work_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        heights = None
    if not heights or heights.get("status") != "warn":
        raise HTTPException(409, "The camera heights agree with GPS, so there is nothing to retry.")
    # One retry at a time: a second click or request must not start a second linked project.
    if any(j.height_retry_of == job.id and j.stage not in ("error", "cancelled", "interrupted") for j in store.jobs.values()):
        raise HTTPException(409, "A GPS-accuracy retry of this project already exists.")
    return _start_job(
        CreateJob(
            videoPath=str(job.video_path), srtPath=str(job.srt_path) if job.srt_path else None, preset=job.preset,
            generateMasks=job.generate_masks, name=f"{job.name} (GPS accuracy 1)", description=job.description, fps=job.fps,
            blurThreshold=job.blur_threshold, captureStart=job.capture_start, captureEnd=job.capture_end, pauseForGcp=job.pause_for_gcp,
        ),
        gps_accuracy=1.0,
        height_retry_of=job.id,
    )


def _manifest(job) -> dict:
    try:
        return store.save_manifest(job)
    except ManifestError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/jobs/{job_id}/compare/{other_id}", dependencies=[Depends(verify_api_token)])
def compare_jobs(job_id: str, other_id: str) -> dict:
    """What two runs share and where they differ, from their manifests."""
    first, second = store.get(job_id), store.get(other_id)
    if not first or not second:
        raise HTTPException(404, "Unknown job")
    return compare(_manifest(first), _manifest(second))


def _quality(job) -> dict:
    """The quality summary of a finished project. Frame positions are used only when the project has a position on Earth."""
    manifest = _manifest(job)
    frames = None
    if job.is_georeferenced:
        try:
            frames = describe_map(job.work_dir, srt_path=job.srt_path, manifest=manifest)["frames"]
        except MapUnavailable:
            frames = None
    return quality.build(job, manifest, frames)


@app.get("/jobs/{job_id}/quality", dependencies=[Depends(verify_api_token)])
def job_quality(job_id: str) -> dict:
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "The quality summary is available when the project is finished.")
    return _quality(job)


def _require_free_space() -> None:
    free = shutil.disk_usage(JOBS_ROOT).free
    if free < MIN_FREE_BYTES:
        raise HTTPException(507, f"Only {free / 1e9:.1f} GB is free on the projects drive. Free at least {MIN_FREE_BYTES / 1e9:.0f} GB and try again.")
    # A check of what is free right now: other programs may take memory, so a project may still fail later.
    available = psutil.virtual_memory().available
    if available < MIN_AVAILABLE_RAM_BYTES:
        raise HTTPException(507, f"Only {available / 1e9:.1f} GB of memory is free. Close other programs, free at least {MIN_AVAILABLE_RAM_BYTES / 1e9:.0f} GB and try again.")


@app.post("/jobs/{job_id}/resume", response_model=JobOut, dependencies=[Depends(verify_api_token)])
def resume_job(job_id: str) -> JobOut:
    """Continue a stopped project from its last finished step, in the same project. /reproduce and POST /jobs start over."""
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    _require_free_space()
    manifest = _manifest(job)
    if "overridesAtRun" in manifest and stale_outputs(manifest) is not None:
        # The frames were made before the overrides changed; resuming would keep the old frames under the new overrides.
        raise HTTPException(409, "Frame overrides changed after this run's frames were made, so it cannot be resumed. Run the project again from the video.")
    try:
        store.claim_resume(job)
    except ResumeConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    threading.Thread(target=store.run_resumed, args=(job,), name=f"poseye-worker-{job.id}", daemon=True).start()
    return _out(job)


def _start_job(body: CreateJob, reproduces: dict | None = None, *, gps_accuracy: float | None = None, height_retry_of: str | None = None) -> JobOut:

    video = _import(body.videoPath)

    if not video.is_file():

        raise HTTPException(400, f"Video not found: {video}")

    srt = _import(body.srtPath) if body.srtPath else None

    if srt and not srt.is_file():

        raise HTTPException(400, f"SRT not found: {srt}")



    _require_free_space()
    disk_problem, disk_warning = disk_estimate.check_project_disk(video, body.fps if body.fps and body.fps > 0 else 3.0, JOBS_ROOT)
    if disk_problem:
        raise HTTPException(507, disk_problem)
    if disk_warning:
        _app_log("WARNING", disk_warning)

    if body.captureStart and body.captureEnd:

        try:

            dt_s = datetime.fromisoformat(body.captureStart.replace("Z", "+00:00"))

            dt_e = datetime.fromisoformat(body.captureEnd.replace("Z", "+00:00"))

            if dt_e < dt_s:

                raise HTTPException(400, "captureEnd cannot be earlier than captureStart")

        except ValueError as ve:

            raise HTTPException(400, f"Invalid capture timestamp format: {ve}")



    capture_check = None
    if body.captureCheck is not None:
        from pipeline.capture_check import CHECK_VERSION as CAPTURE_CHECK_VERSION

        warned = int(body.captureCheck.get("warnings") or 0)
        reason = str(body.captureCheck.get("reason") or "").strip()
        if warned and not reason:
            raise HTTPException(400, "Say why you are starting despite the capture warnings.")
        capture_check = {"checkVersion": CAPTURE_CHECK_VERSION, "warnings": warned, "reason": reason[:500]}

    job = store.create(

        video,

        srt,

        body.preset,

        body.generateMasks,

        asyncio.get_running_loop(),

        name=body.name or "",

        description=body.description or "",

        fps=body.fps if body.fps and body.fps > 0 else 3.0,

        blur_threshold=body.blurThreshold if body.blurThreshold and body.blurThreshold > 0 else 40.0,

        capture_start=body.captureStart,

        capture_end=body.captureEnd,

        pause_for_gcp=body.pauseForGcp,

        reproduces=reproduces,

        capture_check=capture_check,

        gps_accuracy=gps_accuracy,

        height_retry_of=height_retry_of,

    )

    # Track worker thread

    worker = threading.Thread(target=store.run_job, args=(job,), name=f"poseye-worker-{job.id}", daemon=True)

    worker.start()

    return _out(job)





@app.get("/jobs", response_model=list[JobOut], dependencies=[Depends(verify_api_token)])

def list_jobs() -> list[JobOut]:

    return [_out(j) for j in store.list()]





@app.get("/jobs/{job_id}", response_model=JobOut, dependencies=[Depends(verify_api_token)])

def get_job(job_id: str) -> JobOut:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    return _out(job)





@app.post("/jobs/{job_id}/cancel", response_model=JobOut, dependencies=[Depends(verify_api_token)])

def cancel_job(job_id: str) -> JobOut:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    store.cancel(job)

    return _out(job)





@app.get("/jobs/{job_id}/frames", dependencies=[Depends(verify_api_token)])

def job_frames(job_id: str) -> dict:

    """Staged frame list for preparing gcp_list.txt outside posEye; names are exactly what the engine receives."""

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    if not job.pause_for_gcp:

        raise HTTPException(409, "No staged frames: this job was not paused for GCPs")

    manifest, problem = read_manifest(job.work_dir / "extract" / MANIFEST_NAME)

    if manifest is None:

        raise HTTPException(409, f"No usable staged frames: {problem}")

    return {

        "id": job.id,

        "framesDir": str(job.work_dir / "extract" / "frames"),

        "frames": [

            {k: f[k] for k in ("name", "width", "height", "sha256")}

            for f in manifest["files"]

            if f.get("role") == "frame"

        ],

    }





def _paused_manifest(job_id: str):
    """Job and manifest for the in-app tagger; only a job paused for GCPs exposes its staged frames."""
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "awaiting_gcp":
        raise HTTPException(409, "The frame tagger is only available while the job waits for GCPs")
    manifest, problem = read_manifest(job.work_dir / "extract" / MANIFEST_NAME)
    if manifest is None:
        raise HTTPException(409, f"No usable staged frames: {problem}")
    return job, manifest


@app.get("/jobs/{job_id}/frames/{name}", dependencies=[Depends(verify_api_token)])
def job_frame(job_id: str, name: str) -> FileResponse:
    """One staged frame for the tagger. Only exact manifest frame names are served: no masks, no paths."""
    job, manifest = _paused_manifest(job_id)
    if not any(f["role"] == "frame" and f["name"] == name for f in manifest["files"]):
        raise HTTPException(404, "Not a staged frame of this job")
    path = job.work_dir / "extract" / "frames" / name
    if not path.is_file():
        raise HTTPException(404, "Staged frame is missing")
    return FileResponse(path)


@app.post("/jobs/{job_id}/gcp/export", dependencies=[Depends(verify_api_token)])
def export_gcp_tags(job_id: str, body: ExportGcpTags) -> dict:
    """Write in-app tags as gcp_list.txt and checkpoints.txt and check them like files made elsewhere. Submits nothing."""
    job, manifest = _paused_manifest(job_id)
    out_dir = job.work_dir / "gcp_tagger"
    out_dir.mkdir(exist_ok=True)
    marked = {o.pointId for o in body.observations}
    errors: list[str] = []
    warnings = [f"{p.id}: not marked in any frame, so it was left out." for p in body.points if p.id not in marked]
    made = {}
    # Each attempt gets its own temp files beside the targets; the last valid export is only replaced once this one passes.
    with tempfile.TemporaryDirectory(prefix="export.", dir=out_dir) as tmp_dir:
        for role, name in (("control", GCP_FILE_NAME), ("checkpoint", CHECK_FILE_NAME)):
            points = [p for p in body.points if p.role == role]
            ids = {p.id for p in points}
            marks = [o for o in body.observations if o.pointId in ids]
            if role == "control":  # marks of points that do not exist are reported once
                known = {p.id for p in body.points}
                marks += [o for o in body.observations if o.pointId not in known]
            if not marks:
                continue
            text, problems = build_gcp_text(body.crsHeader, [p.model_dump() for p in points], [o.model_dump() for o in marks])
            if not problems:
                tmp = Path(tmp_dir) / name
                tmp.write_text(text, encoding="utf-8", newline="\n")
                made[role] = validate_gcp_file(tmp, manifest, role)
                problems = made[role].errors
                warnings += made[role].warnings
            errors += [e for e in problems if e not in errors]
        if not errors and not made:
            errors = ["Mark at least one point on a frame before exporting."]
        if not errors and "checkpoint" in made:
            errors = check_independent(body.crsHeader.strip(), made["control"].points if "control" in made else [], body.crsHeader.strip(), made["checkpoint"].points,
                                       flight_position(job.work_dir / "extract" / "frames"))
        if errors:
            return {"ok": False, "errors": errors, "warnings": warnings, "summary": {}, "path": None, "checkPath": None, "checkSummary": None}
        for role, name in (("control", GCP_FILE_NAME), ("checkpoint", CHECK_FILE_NAME)):
            if role in made:
                os.replace(Path(tmp_dir) / name, out_dir / name)  # Atomic: readers see the old valid file or the new one, never a partial write.
            else:
                (out_dir / name).unlink(missing_ok=True)  # an earlier export's points no longer have this role
    return {
        "ok": True, "errors": [], "warnings": warnings, "summary": made["control"].summary if "control" in made else {},
        "path": str(out_dir / GCP_FILE_NAME) if "control" in made else None,
        "checkSummary": made["checkpoint"].summary if "checkpoint" in made else None,
        "checkPath": str(out_dir / CHECK_FILE_NAME) if "checkpoint" in made else None,
    }


@app.get("/jobs/{job_id}/gcp/draft", dependencies=[Depends(verify_api_token)])
def read_tag_draft(job_id: str) -> dict:
    """The tagger's unfinished marks, and a note when a saved file could not be used."""
    job, _ = _paused_manifest(job_id)
    draft, note = tagdraft.load(job.work_dir / "gcp_tagger")
    return {"draft": draft.model_dump() if draft else None, "note": note}


@app.post("/jobs/{job_id}/gcp/draft", dependencies=[Depends(verify_api_token)])
def save_tag_draft(job_id: str, body: tagdraft.Draft) -> dict:
    job, _ = _paused_manifest(job_id)
    tagdraft.save(job.work_dir / "gcp_tagger", body)
    return {"ok": True}


@app.post("/jobs/{job_id}/gcp", response_model=JobOut, dependencies=[Depends(verify_api_token)])

def submit_gcp(job_id: str, body: SubmitGcp) -> JobOut:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    gcp = _import(body.gcpPath) if body.gcpPath else None

    check = _import(body.checkPath) if body.checkPath else None

    try:

        result = store.submit_gcp(job, gcp, check)

    except GcpSubmissionConflict as exc:

        raise HTTPException(409, str(exc)) from exc

    if not result.ok:

        raise HTTPException(400, {"message": "Points rejected", "errors": result.errors, "warnings": result.warnings})

    worker = threading.Thread(target=store.resume_with_gcp, args=(job,), name=f"poseye-worker-{job.id}", daemon=True)

    worker.start()

    return _out(job)





@app.delete("/jobs/{job_id}", dependencies=[Depends(verify_api_token)])

def delete_job(job_id: str) -> dict:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    try:

        engine_stopping = store.delete(job)

    except RuntimeError as exc:

        raise HTTPException(409, str(exc)) from exc

    return {"ok": True, "engineStopping": engine_stopping}





@app.get("/jobs/{job_id}/cloud/hierarchy", dependencies=[Depends(verify_api_token)])
def cloud_hierarchy(job_id: str) -> JSONResponse:
    from orchestrator.copc import copc_file, hierarchy

    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    path = copc_file(job.work_dir, job.work_dir / "odm")
    if path is None:
        raise HTTPException(404, "No point cloud in this project")
    return JSONResponse(hierarchy(path))


@app.get("/jobs/{job_id}/cloud/{d}/{x}/{y}/{z}", dependencies=[Depends(verify_api_token)])
def cloud_node(job_id: str, d: int, x: int, y: int, z: int) -> Response:
    from orchestrator.copc import MAX_DEPTH, copc_file, node_bytes

    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if not (0 <= d <= MAX_DEPTH and all(0 <= v < 2**d for v in (x, y, z))):
        raise HTTPException(404, "No such node")
    path = copc_file(job.work_dir, job.work_dir / "odm")
    blob = node_bytes(path, (d, x, y, z)) if path else None
    if blob is None:
        raise HTTPException(404, "No points in this node")
    return Response(blob, media_type="application/octet-stream")


def _kept(raw: str | None) -> set[str]:
    """The details the person chose to keep in a shared record. Unknown names are refused, not ignored."""
    from orchestrator.bundle import CATEGORIES

    kept = {p for p in (raw or "").split(",") if p}
    unknown = kept - set(CATEGORIES)
    if unknown:
        raise HTTPException(400, f"Unknown detail: {', '.join(sorted(unknown))}")
    return kept


@app.get("/jobs/{job_id}/record/preview", dependencies=[Depends(verify_api_token)])
def record_preview(job_id: str, keep: str | None = Query(default=None, max_length=200)) -> dict:
    """What a shared record would hold for these choices. Everything is removed unless the person keeps it."""
    from orchestrator.bundle import CATEGORIES, preview

    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    remove = set(CATEGORIES) - _kept(keep)
    return preview(_manifest(job), remove)


@app.get("/jobs/{job_id}/assets/{asset}", dependencies=[Depends(verify_api_token)])

def job_asset(job_id: str, asset: str) -> Response:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    if asset in ("quality.json", "quality-report.html"):
        if job.stage != "ready":
            raise HTTPException(409, "The quality summary is available when the project is finished.")
        report = _quality(job)
        if asset == "quality.json":
            return JSONResponse(report)
        return Response(quality.render_html(report), media_type="text/html; charset=utf-8")

    if asset == "manifest.json":

        return JSONResponse(_manifest(job))

    if asset.startswith("record") and asset.endswith(".zip"):
        from orchestrator.bundle import CATEGORIES, clear_old_records, new_record_path, write_bundle

        kept_part = asset[len("record"):-len(".zip")]
        keep = set()
        if kept_part:
            if not kept_part.startswith("-keep-"):
                raise HTTPException(404, "Unknown asset")
            keep = _kept(",".join(kept_part[len("-keep-"):].split("-")))
        if job.stage != "ready":
            raise HTTPException(409, "The record can be shared when the project is finished.")
        if not (job.work_dir / "project_manifest.json").is_file():
            raise HTTPException(404, "This project has no record to share.")
        shared = job.work_dir / "shared"
        # Each export gets its own file, so a download still reading an earlier one is never replaced.
        out = new_record_path(shared)
        try:
            write_bundle(job.work_dir, out, set(CATEGORIES) - keep)
        except OSError as exc:
            raise HTTPException(500, f"The record could not be written: {exc.strerror}") from exc
        clear_old_records(shared, keep=out)
        return FileResponse(out, media_type="application/zip", filename=f"{job.name}_record.zip")

    if asset in annotations.EXPORTS:
        work_dir, crs, _ = _drawings(job_id)
        content = annotations.export(work_dir, crs, asset, _statuses_of(job_id))
        if content is None:
            raise HTTPException(404, "Nothing has been measured in this project")
        return Response(content, media_type="application/octet-stream")

    odm = job.work_dir / "odm"

    if asset == "cloud.json":

        from orchestrator.preview import cloud_preview



        path = cloud_preview(job.work_dir, odm)

    elif asset == "orthophoto.jpg":

        from orchestrator.preview import orthophoto_preview



        path = orthophoto_preview(job.work_dir, odm)

    else:

        path = export_files(job.work_dir).get(asset)

    if path is None or not path.is_file():

        raise HTTPException(404, f"Asset not available: {asset}")



    media_types = {

        ".glb": "model/gltf-binary",

        ".gltf": "model/gltf+json",

        ".tif": "image/tiff",

        ".tiff": "image/tiff",

        ".laz": "application/octet-stream",

        ".las": "application/octet-stream",

        ".pdf": "application/pdf",

        ".jpg": "image/jpeg",

        ".jpeg": "image/jpeg",

        ".zip": "application/zip",

        ".json": "application/json",

    }

    media_type = media_types.get(path.suffix.lower(), "application/octet-stream")

    return FileResponse(path, media_type=media_type, filename=path.name)





def _map_job(job_id: str):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "The map is available when the project is finished.")
    # The engine gives a project without positions made-up coordinates, so its files alone cannot be trusted here.
    if not job.is_georeferenced:
        raise HTTPException(409, "This project has no position on Earth, so it cannot be drawn on a map.")
    return job


@app.get("/jobs/{job_id}/map", dependencies=[Depends(verify_api_token)])
def job_map(job_id: str) -> dict:
    """Coordinate system, orthophoto grid, flight path and frame positions. See Docs/MAP_VIEW.md."""
    job = _map_job(job_id)
    try:
        manifest = store.save_manifest(job)
    except (ManifestError, OSError):  # the map only loses the frame times
        manifest = None
    try:
        return {**describe_map(job.work_dir, srt_path=job.srt_path, manifest=manifest),
                "heights": describe_heights(job.work_dir, project_grid(job.work_dir)[0], manifest),
                "heightAgreement": height_agreement(job.work_dir)}
    except MapUnavailable as exc:
        raise HTTPException(409, str(exc)) from exc


def _replay_job(job_id: str):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "The replay is available when the project is finished.")
    return job


@app.get("/jobs/{job_id}/replay", dependencies=[Depends(verify_api_token)])
def job_replay(job_id: str) -> dict:
    """Every frame with its outcome and reason, in step with the flight path. Read-only. See Docs/FLIGHT_REPLAY.md."""
    job = _replay_job(job_id)
    try:
        manifest = store.save_manifest(job)
    except (ManifestError, OSError):  # the replay only loses the frame record it cannot read
        manifest = None
    try:
        return describe_replay(job.work_dir, manifest, srt_path=job.srt_path, georeferenced=job.is_georeferenced)
    except ReplayUnavailable as exc:
        raise HTTPException(409, str(exc)) from exc


class OverrideBody(BaseModel):
    index: int
    reason: str
    action: str = "exclude"


def _overrides_view(job) -> dict:
    try:
        manifest = store.save_manifest(job)
    except (ManifestError, OSError) as exc:
        raise HTTPException(409, "The project manifest cannot be read, so frame overrides cannot be recorded.") from exc
    return {"overrides": overrides(manifest), "staleOutputs": stale_outputs(manifest), "engineFrames": len(engine_frames(manifest)),
            "pendingChanges": pending_changes(manifest),
            "minFrames": store._extract_config(job).min_retained_frames}


def _override_job(job_id: str):
    """Any project that has stopped can take overrides for its next run; one that is still running cannot."""
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if store.is_worker_running(job.id):
        raise HTTPException(409, "Overrides can be changed once this project has stopped running.")
    return job


@app.get("/jobs/{job_id}/overrides", dependencies=[Depends(verify_api_token)])
def job_overrides(job_id: str) -> dict:
    """Frames left out of the next run, and whether the outputs are out of date. The frame record is never changed."""
    return _overrides_view(_override_job(job_id))


@app.post("/jobs/{job_id}/overrides", dependencies=[Depends(verify_api_token)])
def add_override(job_id: str, body: OverrideBody) -> dict:
    job = _override_job(job_id)
    _overrides_view(job)  # refuses an unreadable manifest before anything is written
    if body.action == "include" and not job.video_path.is_file():
        raise HTTPException(409, f"The video {job.video_path.name} is no longer where the project was made, so this frame cannot be taken again.")
    try:
        items = set_override(store.save_manifest(job), body.index, body.reason, body.action)
    except OverrideError as exc:
        raise HTTPException(409, str(exc)) from exc
    store.save_manifest(job, overrides=items)
    return _overrides_view(job)


@app.delete("/jobs/{job_id}/overrides/{index}", dependencies=[Depends(verify_api_token)])
def remove_override(job_id: str, index: int) -> dict:
    job = _override_job(job_id)
    _overrides_view(job)
    try:
        items = clear_override(store.save_manifest(job), index)
    except OverrideError as exc:
        raise HTTPException(409, str(exc)) from exc
    store.save_manifest(job, overrides=items)
    return _overrides_view(job)


@app.get("/jobs/{job_id}/replay/video", dependencies=[Depends(verify_api_token)])
def replay_video(job_id: str, request: Request) -> Response:
    """The video the project was made from, read in place with byte ranges. Refused when it has moved or is not allowed."""
    job = _replay_job(job_id)
    try:
        path = REGISTRY.check(str(job.video_path), known=[job.video_path])
    except ImportNotAllowed as exc:
        raise HTTPException(403, str(exc)) from exc
    if not path.is_file():
        raise HTTPException(409, f"The video {job.video_path.name} is no longer where the project was made, so the replay shows frame pictures only.")
    return video_response(path, request.headers.get("range"))


@app.get("/jobs/{job_id}/replay/frames/{name}", dependencies=[Depends(verify_api_token)])
def replay_frame(job_id: str, name: str) -> FileResponse:
    """A kept frame's picture. Only names extraction gives kept frames are served."""
    job = _replay_job(job_id)
    if not FRAME_NAME.fullmatch(name):
        raise HTTPException(404, "Unknown frame")
    path = job.work_dir / "extract" / "frames" / name
    if not path.is_file():
        raise HTTPException(404, "This frame's picture is no longer kept")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/jobs/{job_id}/map/tiles/{level}/{column}/{row}", dependencies=[Depends(verify_api_token)])
def map_tile(job_id: str, level: int, column: int, row: int) -> Response:
    png = tile(_map_job(job_id).work_dir, level, column, row)
    if png is None:
        raise HTTPException(404, "No such tile")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/jobs/{job_id}/map/heights", dependencies=[Depends(verify_api_token)])
def map_heights_at(job_id: str, x: float = Query(allow_inf_nan=False), y: float = Query(allow_inf_nan=False)) -> dict:
    return heights_at(_map_job(job_id).work_dir, x, y)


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


def _drawings(job_id: str):
    """The folder and coordinate system of a project's drawings, and what a saved file says about where their numbers come from."""
    job = _map_job(job_id)
    try:
        crs = project_grid(job.work_dir)[0]
    except MapUnavailable as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        outputs = {o["name"]: o["sha256"] for o in store.save_manifest(job)["outputs"]}
    except (ManifestError, OSError):  # then only the hashes are not recorded
        outputs = {}
    return job.work_dir, crs, {
        "savedBy": ORCHESTRATOR_VERSION, "project": {"id": job.id, "name": job.name},
        "positionsFrom": "ground control points" if job.georeferencing.get("metricScaleStatus") == "gcp_control" else "drone GPS",
        "heightFiles": {layer: outputs.get(f"{layer}.tif") for layer in ("dsm", "dtm")},
    }


@app.exception_handler(annotations.AnnotationError)
def _drawing_without_meaning(_request: Request, exc: annotations.AnnotationError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(history.HistoryError)
def _pair_not_comparable(_request: Request, exc: history.HistoryError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 409)


@app.exception_handler(annotations.AnnotationsUnusable)
def _drawings_unusable(_request: Request, exc: annotations.AnnotationsUnusable) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 409)


def _statuses_of(job_id: str) -> dict[str, str]:
    """Each measurement kind's eligibility status for a finished project. See orchestrator/eligibility.py."""
    return _quality(_map_job(job_id))["measurementEligibility"]["measurements"]


def _not_withheld(statuses: dict[str, str], measurement: str, what: str) -> None:
    """Refuses a precise number the project cannot back up. Relative numbers are not refused."""
    if statuses.get(measurement) == "invalid":
        raise HTTPException(409, f"The {what} is withheld: this project's {measurement} numbers are not reliable enough to show or export. "
                                 "The quality report says why.")


@app.post("/jobs/{job_id}/map/measure", dependencies=[Depends(verify_api_token)])
def measure_drawing(job_id: str, body: Drawing) -> dict:
    """Measure without saving."""
    work_dir, crs, _ = _drawings(job_id)
    if body.type in annotations.MEASURED_AS:
        _not_withheld(_statuses_of(job_id), annotations.MEASURED_AS[body.type], "measurement")
    measured, profile = annotations.measure(work_dir, crs, body.type, body.points)
    return {"measured": measured, "profile": profile}


def _base_of(base: VolumeBase) -> float | str:
    """The height of a level plane, or the name of the other layer. Raises 422 when the choice is incomplete."""
    if base.type == "plane":
        if base.heightM is None:
            raise HTTPException(422, "The base plane needs a height in metres")
        return base.heightM
    if base.layer is None:
        raise HTTPException(422, "The base layer needs a name")
    return base.layer


@app.post("/jobs/{job_id}/map/volume", dependencies=[Depends(verify_api_token)])
def volume_of_drawing(job_id: str, body: Volume) -> dict:
    """Fill and cut of an outline against a level plane or the other layer. Nothing is saved."""
    work_dir, crs, _ = _drawings(job_id)
    _not_withheld(_statuses_of(job_id), "volume", "volume")
    return annotations.volume(work_dir, crs, body.points, body.surface, _base_of(body.base))


@app.get("/jobs/{job_id}/map/annotations", dependencies=[Depends(verify_api_token)])
def list_drawings(job_id: str) -> list[dict]:
    work_dir, crs, _ = _drawings(job_id)
    return annotations.withhold_all(annotations.read(work_dir, crs), _statuses_of(job_id))["items"]


@app.post("/jobs/{job_id}/map/annotations", dependencies=[Depends(verify_api_token)])
def add_drawing(job_id: str, body: Drawing) -> dict:
    return annotations.add(*_drawings(job_id), body.type, body.points, statuses=_statuses_of(job_id))


@app.post("/jobs/{job_id}/map/annotations/{item_id}", dependencies=[Depends(verify_api_token)])
def describe_drawing(job_id: str, item_id: str, body: DrawingText) -> dict:
    try:
        item = annotations.describe(*_drawings(job_id), item_id, body.name, body.note)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc
    return annotations.withhold(item, _statuses_of(job_id))


class VolumeSettings(BaseModel):
    surface: Literal["dsm", "dtm"]
    base: VolumeBase


@app.post("/jobs/{job_id}/map/annotations/{item_id}/volume", dependencies=[Depends(verify_api_token)])
def save_volume(job_id: str, item_id: str, body: VolumeSettings) -> dict:
    """Works out and keeps the volume of a saved area, against the chosen base. Replaces an earlier one."""
    base = _base_of(body.base)
    _not_withheld(_statuses_of(job_id), "volume", "volume")
    try:
        return annotations.save_volume(*_drawings(job_id), item_id, body.surface, base)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc


@app.delete("/jobs/{job_id}/map/annotations/{item_id}/volume", dependencies=[Depends(verify_api_token)])
def remove_volume(job_id: str, item_id: str) -> dict:
    try:
        annotations.remove_volume(*_drawings(job_id), item_id)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc
    return {"ok": True}


@app.delete("/jobs/{job_id}/map/annotations/{item_id}", dependencies=[Depends(verify_api_token)])
def remove_drawing(job_id: str, item_id: str) -> dict:
    try:
        annotations.remove(*_drawings(job_id), item_id)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc
    return {"ok": True}


def _pair_dirs(job_id: str, other_id: str) -> tuple[Path, Path]:
    """The earlier and later project of one site, both finished and georeferenced."""
    return _map_job(job_id).work_dir, _map_job(other_id).work_dir


@app.post("/jobs/{job_id}/compare/{other_id}", dependencies=[Depends(verify_api_token)])
def compare_projects(job_id: str, other_id: str, threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False),
                     showUnchecked: bool = Query(False)) -> dict:
    """Change in surface heights from this earlier project to the later one, and the volume of each area saved here. Nothing is saved."""
    return history.compare(*_pair_dirs(job_id, other_id), threshold, show_unchecked=showUnchecked)


@app.get("/jobs/{job_id}/compare/{other_id}/change.png", dependencies=[Depends(verify_api_token)])
def compare_heatmap(job_id: str, other_id: str, threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False)) -> Response:
    return Response(history.heatmap(*_pair_dirs(job_id, other_id), threshold), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/series", dependencies=[Depends(verify_api_token)])
def change_series(jobs: list[str] = Query(...), threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False),
                  showUnchecked: bool = Query(False)) -> dict:
    """The change through several finished projects of one site, in the order given (earliest first). Nothing is saved."""
    return history.series([_map_job(job_id).work_dir for job_id in jobs], threshold, show_unchecked=showUnchecked)


@app.get("/jobs/{job_id}/compare/{other_id}/change.tif", dependencies=[Depends(verify_api_token)])
def compare_change_raster(job_id: str, other_id: str, threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False),
                          showUnchecked: bool = Query(False)) -> Response:
    """The change as a GeoTIFF for GIS. Refused with the volumes while a check fails, unless the person asks to see them anyway."""
    return Response(history.change_raster(*_pair_dirs(job_id, other_id), threshold, show_unchecked=showUnchecked), media_type="image/tiff",
                    headers={"Cache-Control": "private, no-store"})


@app.get("/jobs/{job_id}/map/heights/{layer}/{style}", dependencies=[Depends(verify_api_token)])
def map_height_tile(
    job_id: str, layer: str, style: str,
    left: float = Query(allow_inf_nan=False), top: float = Query(allow_inf_nan=False),
    width: float = Query(gt=0, allow_inf_nan=False), height: float = Query(gt=0, allow_inf_nan=False),
    low: float = Query(allow_inf_nan=False), high: float = Query(allow_inf_nan=False),
    interval: float = Query(1, gt=0, allow_inf_nan=False),
) -> Response:
    if high <= low:
        raise HTTPException(422, "high must be above low")
    png = height_tile(_map_job(job_id).work_dir, layer, style, left=left, top=top, width=width, height=height, low=low, high=high, interval=interval)
    if png is None:
        raise HTTPException(404, "This project has no such heights")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/jobs/{job_id}/logs", dependencies=[Depends(verify_api_token)])

def job_logs(job_id: str) -> dict:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    return {"id": job.id, "events": [e.as_dict() for e in job.events]}





@app.get("/jobs/{job_id}/logs/text", dependencies=[Depends(verify_api_token)])

def job_logs_text(job_id: str) -> PlainTextResponse:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    last_events = job.events[-200:]

    lines = [f"[{e.ts}] {e.stage} {e.percent:.0f}% {e.message}" for e in last_events]

    return PlainTextResponse("\n".join(lines))





@app.get("/logs/app", dependencies=[Depends(verify_api_token)])

def app_logs() -> list[dict]:

    return list(_APP_LOG)





@app.get("/jobs/{job_id}/metadata", dependencies=[Depends(verify_api_token)])

def job_metadata(job_id: str) -> dict:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    store.persist(job)

    meta_path = job.work_dir / "job.json"

    return json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else _out(job).model_dump()





@app.get("/jobs/{job_id}/diagnostics", dependencies=[Depends(verify_api_token)])

def job_diagnostics(job_id: str) -> dict:

    job = store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    err_file = job.work_dir / "error.txt"

    return {

        "id": job.id,

        "stage": job.stage,

        "error": job.error,

        "errorCode": job.error_code,

        "traceback": err_file.read_text(encoding="utf-8") if err_file.is_file() else None,

        "system": system_status(),

    }





@app.get("/system/diagnostics", dependencies=[Depends(verify_api_token)])

def system_diagnostics() -> dict:

    return system_diagnostics_report()





@app.websocket("/jobs/{job_id}/events")

async def job_events(websocket: WebSocket, job_id: str) -> None:

    token_val = ""

    auth_header = websocket.headers.get("authorization", "")

    if " " in auth_header:

        token_val = auth_header.split(" ", 1)[1]

    elif websocket.headers.get("x-api-token"):

        token_val = websocket.headers.get("x-api-token")



    proto_header = websocket.headers.get("sec-websocket-protocol", "")

    selected_subprotocol = None

    if proto_header:

        parts = [p.strip() for p in proto_header.split(",") if p.strip()]

        for idx, part in enumerate(parts):

            if part.startswith("poseye-auth."):

                token_val = part[len("poseye-auth."):]

                selected_subprotocol = part

                break

            elif part == "poseye-auth" and idx + 1 < len(parts):

                token_val = parts[idx + 1]

                selected_subprotocol = "poseye-auth"

                break



    job = store.get(job_id)

    if not job:

        await websocket.close(code=4404)

        return



    # Check authentication

    if not API_TOKEN or secrets.compare_digest((token_val or "").encode(), API_TOKEN.encode()):

        await websocket.accept(subprotocol=selected_subprotocol)

    else:

        # In-band fallback: accept and wait briefly for an auth JSON frame

        await websocket.accept()

        try:

            msg = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)

            if isinstance(msg, dict) and msg.get("type") == "auth" and msg.get("token") == API_TOKEN:

                pass

            else:

                await websocket.close(code=4401)

                return

        except Exception:

            await websocket.close(code=4401)

            return



    job.loop = asyncio.get_running_loop()  # a project loaded from disk has none yet, and would send no live events
    queue = store.subscribe(job)

    try:

        while True:

            event = await queue.get()

            await websocket.send_json(event.as_dict())

            # A resumed job replays the end of its earlier attempt too; only the newest event ends the stream.
            if event.stage in {"ready", "error", "cancelled", "interrupted"} and event is job.events[-1]:

                # Without this the connection drops, and the page connects again every second for the same events.

                await websocket.close()

                break

    except WebSocketDisconnect:

        return

    except Exception:

        return

    finally:

        store.unsubscribe(job, queue)





def _height_retry_available(job) -> bool:
    """True when a finished project's camera heights warned and no GPS-accuracy retry exists for it yet."""
    if job.stage != "ready" or job.gps_accuracy is not None or job.height_retry_of:
        return False
    try:
        heights = height_agreement(job.work_dir)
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

        resumeFrom=store.resume_point(job),

    )





LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def check_startup_auth(token: str, host: str, allow_unauthenticated: bool) -> None:
    """Refuse to start an API that anyone on the machine could call.

    The desktop app always sets DT_API_TOKEN. Running the orchestrator on its own
    needs a token too. The only way to run without one is an explicit
    DT_ALLOW_UNAUTHENTICATED=1, and that is refused for any non-loopback host.
    """
    if token:
        return
    if not allow_unauthenticated:
        raise SystemExit(
            "DT_API_TOKEN is not set, so the local API would accept requests without a token. "
            "Set DT_API_TOKEN, or set DT_ALLOW_UNAUTHENTICATED=1 for local development only."
        )
    if host not in LOOPBACK_HOSTS:
        raise SystemExit(
            f"DT_ALLOW_UNAUTHENTICATED=1 is only allowed with a loopback DT_HOST, not {host!r}."
        )


def run() -> None:

    import uvicorn

    host = os.environ.get("DT_HOST", "127.0.0.1")
    check_startup_auth(
        API_TOKEN,
        host,
        os.environ.get("DT_ALLOW_UNAUTHENTICATED", "") == "1",
    )

    port = int(os.environ.get("DT_PORT", "8765"))

    uvicorn.run(app, host=host, port=port, reload=False)





if __name__ == "__main__":

    run()

