"""Job routes: create, repeat, retry, resume, cancel, list, read, delete and quality.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
import asyncio
import threading
from datetime import datetime
from fastapi import Depends, HTTPException
from orchestrator.geomap import MapUnavailable, describe_map
from orchestrator.jobs import ResumeConflict
from orchestrator import disk_estimate, quality
from orchestrator.manifest import ManifestError
from orchestrator.overrides import OverrideError, clear_override, engine_frames, overrides, pending_changes, set_override, stale_outputs
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import _import, verify_api_token
from orchestrator.api_models import CreateJob, JobOut, OverrideBody, _out

router = APIRouter()


@router.post("/jobs", response_model=JobOut, dependencies=[Depends(verify_api_token)])

async def create_job(body: CreateJob) -> JobOut:

    return _start_job(body)

@router.post("/jobs/{job_id}/reproduce", response_model=JobOut, dependencies=[Depends(verify_api_token)])
async def reproduce_job(job_id: str) -> JobOut:
    """Run a project again from the same files and settings, as a new project."""
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    inputs = _main._manifest(job).get("inputs") or {}
    return _start_job(
        CreateJob(
            videoPath=str(job.video_path), srtPath=str(job.srt_path) if job.srt_path else None, preset=job.preset,
            generateMasks=job.generate_masks, name=f"{job.name} (repeat)", description=job.description, fps=job.fps,
            blurThreshold=job.blur_threshold, captureStart=job.capture_start, captureEnd=job.capture_end, pauseForGcp=job.pause_for_gcp,
        ),
        # The worker checks these before it extracts anything; hashing a long video here would block the request.
        # The repeat applies the same frame overrides, so it uses the same frames as the project it repeats.
        {"projectId": job.id, "inputs": {kind: (inputs.get(kind) or {}).get("sha256") for kind in ("video", "telemetry")},
         "overrides": overrides(_main._manifest(job))},
    )

@router.post("/jobs/{job_id}/retry-heights", response_model=JobOut, dependencies=[Depends(verify_api_token)])
async def retry_heights(job_id: str) -> JobOut:
    """Run a finished project again with the engine's GPS prior at 1 m, when its camera heights warned.

    The original project is not changed. The retry is a new project, linked to the first one, and the manifest of
    the retry records both height checks. Nothing starts unless the person asks for it.
    """
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "Finish the project before retrying it.")
    if job.gps_accuracy is not None or job.height_retry_of:
        raise HTTPException(409, "This project is already a height retry.")
    try:
        heights = _main.height_agreement(job.work_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        heights = None
    if not heights or heights.get("status") != "warn":
        raise HTTPException(409, "The camera heights agree with GPS, so there is nothing to retry.")
    # One retry at a time: a second click or request must not start a second linked project.
    if any(j.height_retry_of == job.id and j.stage not in ("error", "cancelled", "interrupted") for j in _main.store.jobs.values()):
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

def _quality(job) -> dict:
    """The quality summary of a finished project. Frame positions are used only when the project has a position on Earth."""
    manifest = _main._manifest(job)
    frames = None
    if job.is_georeferenced:
        try:
            frames = describe_map(job.work_dir, srt_path=job.srt_path, manifest=manifest)["frames"]
        except MapUnavailable:
            frames = None
    return quality.build(job, manifest, frames)

@router.get("/jobs/{job_id}/quality", dependencies=[Depends(verify_api_token)])
def job_quality(job_id: str) -> dict:
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "The quality summary is available when the project is finished.")
    return _quality(job)

@router.post("/jobs/{job_id}/resume", response_model=JobOut, dependencies=[Depends(verify_api_token)])
def resume_job(job_id: str) -> JobOut:
    """Continue a stopped project from its last finished step, in the same project. /reproduce and POST /jobs start over."""
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    _main._require_free_space()
    manifest = _main._manifest(job)
    if "overridesAtRun" in manifest and stale_outputs(manifest) is not None:
        # The frames were made before the overrides changed; resuming would keep the old frames under the new overrides.
        raise HTTPException(409, "Frame overrides changed after this run's frames were made, so it cannot be resumed. Run the project again from the video.")
    try:
        _main.store.claim_resume(job)
    except ResumeConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    threading.Thread(target=_main.store.run_resumed, args=(job,), name=f"poseye-worker-{job.id}", daemon=True).start()
    return _out(job)

def _overrides_view(job) -> dict:
    try:
        manifest = _main.store.save_manifest(job)
    except (ManifestError, OSError) as exc:
        raise HTTPException(409, "The project manifest cannot be read, so frame overrides cannot be recorded.") from exc
    return {"overrides": overrides(manifest), "staleOutputs": stale_outputs(manifest), "engineFrames": len(engine_frames(manifest)),
            "pendingChanges": pending_changes(manifest),
            "minFrames": _main.store._extract_config(job).min_retained_frames}


def _override_job(job_id: str):
    """Any project that has stopped can take overrides for its next run; one that is still running cannot."""
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if _main.store.is_worker_running(job.id):
        raise HTTPException(409, "Overrides can be changed once this project has stopped running.")
    return job


@router.get("/jobs/{job_id}/overrides", dependencies=[Depends(verify_api_token)])
def job_overrides(job_id: str) -> dict:
    """Frames left out of the next run, and whether the outputs are out of date. The frame record is never changed."""
    return _overrides_view(_override_job(job_id))


@router.post("/jobs/{job_id}/overrides", dependencies=[Depends(verify_api_token)])
def add_override(job_id: str, body: OverrideBody) -> dict:
    job = _override_job(job_id)
    _overrides_view(job)  # refuses an unreadable manifest before anything is written
    if body.action == "include" and not job.video_path.is_file():
        raise HTTPException(409, f"The video {job.video_path.name} is no longer where the project was made, so this frame cannot be taken again.")
    try:
        items = set_override(_main.store.save_manifest(job), body.index, body.reason, body.action)
    except OverrideError as exc:
        raise HTTPException(409, str(exc)) from exc
    _main.store.save_manifest(job, overrides=items)
    return _overrides_view(job)


@router.delete("/jobs/{job_id}/overrides/{index}", dependencies=[Depends(verify_api_token)])
def remove_override(job_id: str, index: int) -> dict:
    job = _override_job(job_id)
    _overrides_view(job)
    try:
        items = clear_override(_main.store.save_manifest(job), index)
    except OverrideError as exc:
        raise HTTPException(409, str(exc)) from exc
    _main.store.save_manifest(job, overrides=items)
    return _overrides_view(job)


def _start_job(body: CreateJob, reproduces: dict | None = None, *, gps_accuracy: float | None = None, height_retry_of: str | None = None) -> JobOut:

    video = _import(body.videoPath)

    if not video.is_file():

        raise HTTPException(400, f"Video not found: {video}")

    srt = _import(body.srtPath) if body.srtPath else None

    if srt and not srt.is_file():

        raise HTTPException(400, f"SRT not found: {srt}")



    _main._require_free_space()
    disk_problem, disk_warning = disk_estimate.check_project_disk(video, body.fps if body.fps and body.fps > 0 else 3.0, _main.JOBS_ROOT)
    if disk_problem:
        raise HTTPException(507, disk_problem)
    if disk_warning:
        _main._app_log("WARNING", disk_warning)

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

    job = _main.store.create(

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

    worker = threading.Thread(target=_main.store.run_job, args=(job,), name=f"poseye-worker-{job.id}", daemon=True)

    worker.start()

    return _out(job)

@router.get("/jobs", response_model=list[JobOut], dependencies=[Depends(verify_api_token)])

def list_jobs() -> list[JobOut]:

    return [_out(j) for j in _main.store.list()]

@router.get("/jobs/{job_id}", response_model=JobOut, dependencies=[Depends(verify_api_token)])

def get_job(job_id: str) -> JobOut:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    return _out(job)

@router.post("/jobs/{job_id}/cancel", response_model=JobOut, dependencies=[Depends(verify_api_token)])

def cancel_job(job_id: str) -> JobOut:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    _main.store.cancel(job)

    return _out(job)

@router.delete("/jobs/{job_id}", dependencies=[Depends(verify_api_token)])

def delete_job(job_id: str) -> dict:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    try:

        engine_stopping = _main.store.delete(job)

    except RuntimeError as exc:

        raise HTTPException(409, str(exc)) from exc

    return {"ok": True, "engineStopping": engine_stopping}
