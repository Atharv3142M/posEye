"""Job and app logs, project metadata and diagnostics routes.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
import json
from fastapi import Depends, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import verify_api_token
from orchestrator.api_models import _out

router = APIRouter()


@router.get("/jobs/{job_id}/logs", dependencies=[Depends(verify_api_token)])

def job_logs(job_id: str) -> dict:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    return {"id": job.id, "events": [e.as_dict() for e in job.events]}

@router.get("/jobs/{job_id}/logs/text", dependencies=[Depends(verify_api_token)])

def job_logs_text(job_id: str) -> PlainTextResponse:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    last_events = job.events[-200:]

    lines = [f"[{e.ts}] {e.stage} {e.percent:.0f}% {e.message}" for e in last_events]

    return PlainTextResponse("\n".join(lines))

@router.get("/logs/app", dependencies=[Depends(verify_api_token)])

def app_logs() -> list[dict]:

    return list(_main._APP_LOG)

@router.get("/jobs/{job_id}/metadata", dependencies=[Depends(verify_api_token)])

def job_metadata(job_id: str) -> dict:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    _main.store.persist(job)

    meta_path = job.work_dir / "job.json"

    return json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else _out(job).model_dump()

@router.get("/jobs/{job_id}/diagnostics", dependencies=[Depends(verify_api_token)])

def job_diagnostics(job_id: str) -> dict:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    err_file = job.work_dir / "error.txt"

    return {

        "id": job.id,

        "stage": job.stage,

        "error": job.error,

        "errorCode": job.error_code,

        "traceback": err_file.read_text(encoding="utf-8") if err_file.is_file() else None,

        "system": _main.system_status(),

    }
