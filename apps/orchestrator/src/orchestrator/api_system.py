"""System status, grants for files the user chose, media probes, the default preset and diagnostics routes.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
import secrets
import threading
from fastapi import Depends, HTTPException, Request
from orchestrator.presets import detect_preset
from orchestrator.system import system_diagnostics_report
from orchestrator.import_paths import REGISTRY
from fastapi import APIRouter
from orchestrator import disk_estimate
from orchestrator import main as _main
from orchestrator.main import _STATUS_LOCK, _import, _store_status, verify_api_token
from orchestrator.api_models import CaptureProbeBody, DiskCheckBody, ImportGrants, ProbeBody, TelemetryProbeBody

router = APIRouter()


@router.get("/system/status", dependencies=[Depends(verify_api_token)])

def get_system() -> dict:

    with _STATUS_LOCK:

        cached = _main._STATUS_CACHE

    if cached is not None and cached.get("docker", {}).get("status") != "checking":

        threading.Thread(target=_main._refresh_status_cache, name="poseye-status", daemon=True).start()

        return cached

    data = _main.system_status()

    _store_status(data)

    return data

@router.post("/import-grants")
def grant_imports(body: ImportGrants, request: Request) -> dict:

    """Record files the user chose in the app's dialog or dropped on the window.

    Needs DT_GRANT_TOKEN in the X-Grant-Token header. The desktop main process holds
    that secret and the renderer does not, so the ordinary API token cannot grant files.
    """

    if not _main.GRANT_TOKEN or not secrets.compare_digest(
        (request.headers.get("x-grant-token") or "").encode(), _main.GRANT_TOKEN.encode()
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

@router.post("/probe/video", dependencies=[Depends(verify_api_token)])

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

@router.post("/probe/telemetry", dependencies=[Depends(verify_api_token)])

def probe_telemetry(body: TelemetryProbeBody) -> dict:

    """Say before processing whether an SRT really holds positions; without them the model has no metric scale."""

    from pipeline.srt import describe, parse_srt

    srt = _import(body.srtPath)

    try:

        samples = parse_srt(srt)

    except OSError as exc:

        raise HTTPException(400, f"Could not read the telemetry file: {exc.strerror}") from exc

    return describe(samples)

@router.post("/probe/capture", dependencies=[Depends(verify_api_token)])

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


@router.post("/probe/disk", dependencies=[Depends(verify_api_token)])
def probe_disk_endpoint(body: DiskCheckBody) -> dict:
    """Approximate disk space a project from this video needs, against the free space on the projects drive.
    Returns null as the estimate when the video cannot be probed, so the screen says so rather than guessing."""
    video = _import(body.videoPath)
    if not video.is_file():
        raise HTTPException(400, f"Video not found: {video}")
    fps = body.fps if body.fps and body.fps > 0 else 3.0
    plan = disk_estimate.project_disk(video, fps, _main.JOBS_ROOT)
    return {"estimate": plan}

@router.get("/presets/default", dependencies=[Depends(verify_api_token)])

def default_preset() -> dict:

    return {"preset": detect_preset()}

@router.get("/system/diagnostics", dependencies=[Depends(verify_api_token)])

def system_diagnostics() -> dict:

    return system_diagnostics_report()
