"""Flight replay routes: data, video and frames.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from orchestrator.replay import FRAME_NAME, ReplayUnavailable, describe_replay, video_response
from orchestrator.manifest import ManifestError
from orchestrator.import_paths import REGISTRY, ImportNotAllowed
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import verify_api_token

router = APIRouter()


def _replay_job(job_id: str):
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "The replay is available when the project is finished.")
    return job

@router.get("/jobs/{job_id}/replay", dependencies=[Depends(verify_api_token)])
def job_replay(job_id: str) -> dict:
    """Every frame with its outcome and reason, in step with the flight path. Read-only. See Docs/FLIGHT_REPLAY.md."""
    job = _replay_job(job_id)
    try:
        manifest = _main.store.save_manifest(job)
    except (ManifestError, OSError):  # the replay only loses the frame record it cannot read
        manifest = None
    try:
        return describe_replay(job.work_dir, manifest, srt_path=job.srt_path, georeferenced=job.is_georeferenced)
    except ReplayUnavailable as exc:
        raise HTTPException(409, str(exc)) from exc

@router.get("/jobs/{job_id}/replay/video", dependencies=[Depends(verify_api_token)])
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

@router.get("/jobs/{job_id}/replay/frames/{name}", dependencies=[Depends(verify_api_token)])
def replay_frame(job_id: str, name: str) -> FileResponse:
    """A kept frame's picture. Only names extraction gives kept frames are served."""
    job = _replay_job(job_id)
    if not FRAME_NAME.fullmatch(name):
        raise HTTPException(404, "Unknown frame")
    path = job.work_dir / "extract" / "frames" / name
    if not path.is_file():
        raise HTTPException(404, "This frame's picture is no longer kept")
    return FileResponse(path, media_type="image/jpeg")
