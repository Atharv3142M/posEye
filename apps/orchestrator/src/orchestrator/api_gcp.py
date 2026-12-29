"""Frames for the in-app tagger, GCP export, tag drafts and GCP submission routes.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
import os
import tempfile
import threading
from pathlib import Path
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from orchestrator import tagdraft
from orchestrator.checkpoints import check_independent
from orchestrator.gcp import CHECK_FILE_NAME, GCP_FILE_NAME, MANIFEST_NAME, build_gcp_text, read_manifest, validate_gcp_file
from orchestrator.geomap import flight_position
from orchestrator.jobs import GcpSubmissionConflict
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import _import, verify_api_token
from orchestrator.api_models import ExportGcpTags, JobOut, SubmitGcp, _out

router = APIRouter()


@router.get("/jobs/{job_id}/frames", dependencies=[Depends(verify_api_token)])

def job_frames(job_id: str) -> dict:

    """Staged frame list for preparing gcp_list.txt outside posEye; names are exactly what the engine receives."""

    job = _main.store.get(job_id)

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
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "awaiting_gcp":
        raise HTTPException(409, "The frame tagger is only available while the job waits for GCPs")
    manifest, problem = read_manifest(job.work_dir / "extract" / MANIFEST_NAME)
    if manifest is None:
        raise HTTPException(409, f"No usable staged frames: {problem}")
    return job, manifest

@router.get("/jobs/{job_id}/frames/{name}", dependencies=[Depends(verify_api_token)])
def job_frame(job_id: str, name: str) -> FileResponse:
    """One staged frame for the tagger. Only exact manifest frame names are served: no masks, no paths."""
    job, manifest = _paused_manifest(job_id)
    if not any(f["role"] == "frame" and f["name"] == name for f in manifest["files"]):
        raise HTTPException(404, "Not a staged frame of this job")
    path = job.work_dir / "extract" / "frames" / name
    if not path.is_file():
        raise HTTPException(404, "Staged frame is missing")
    return FileResponse(path)

@router.post("/jobs/{job_id}/gcp/export", dependencies=[Depends(verify_api_token)])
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

@router.get("/jobs/{job_id}/gcp/draft", dependencies=[Depends(verify_api_token)])
def read_tag_draft(job_id: str) -> dict:
    """The tagger's unfinished marks, and a note when a saved file could not be used."""
    job, _ = _paused_manifest(job_id)
    draft, note = tagdraft.load(job.work_dir / "gcp_tagger")
    return {"draft": draft.model_dump() if draft else None, "note": note}

@router.post("/jobs/{job_id}/gcp/draft", dependencies=[Depends(verify_api_token)])
def save_tag_draft(job_id: str, body: tagdraft.Draft) -> dict:
    job, _ = _paused_manifest(job_id)
    tagdraft.save(job.work_dir / "gcp_tagger", body)
    return {"ok": True}

@router.post("/jobs/{job_id}/gcp", response_model=JobOut, dependencies=[Depends(verify_api_token)])

def submit_gcp(job_id: str, body: SubmitGcp) -> JobOut:

    job = _main.store.get(job_id)

    if not job:

        raise HTTPException(404, "Unknown job")

    gcp = _import(body.gcpPath) if body.gcpPath else None

    check = _import(body.checkPath) if body.checkPath else None

    try:

        result = _main.store.submit_gcp(job, gcp, check)

    except GcpSubmissionConflict as exc:

        raise HTTPException(409, str(exc)) from exc

    if not result.ok:

        raise HTTPException(400, {"message": "Points rejected", "errors": result.errors, "warnings": result.warnings})

    worker = threading.Thread(target=_main.store.resume_with_gcp, args=(job,), name=f"poseye-worker-{job.id}", daemon=True)

    worker.start()

    return _out(job)
