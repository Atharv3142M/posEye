"""Project record preview, output assets and point cloud routes.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
from fastapi import Depends, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from orchestrator import annotations
from orchestrator.jobs import export_files
from orchestrator import quality
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import verify_api_token
from orchestrator.api_jobs import _quality
from orchestrator.api_map import _drawings

router = APIRouter()


@router.get("/jobs/{job_id}/cloud/hierarchy", dependencies=[Depends(verify_api_token)])
def cloud_hierarchy(job_id: str) -> JSONResponse:
    from orchestrator.copc import copc_file, hierarchy

    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    path = copc_file(job.work_dir, job.work_dir / "odm")
    if path is None:
        raise HTTPException(404, "No point cloud in this project")
    return JSONResponse(hierarchy(path))

@router.get("/jobs/{job_id}/cloud/{d}/{x}/{y}/{z}", dependencies=[Depends(verify_api_token)])
def cloud_node(job_id: str, d: int, x: int, y: int, z: int) -> Response:
    from orchestrator.copc import MAX_DEPTH, copc_file, node_bytes

    job = _main.store.get(job_id)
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

@router.get("/jobs/{job_id}/record/preview", dependencies=[Depends(verify_api_token)])
def record_preview(job_id: str, keep: str | None = Query(default=None, max_length=200)) -> dict:
    """What a shared record would hold for these choices. Everything is removed unless the person keeps it."""
    from orchestrator.bundle import CATEGORIES, preview

    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    remove = set(CATEGORIES) - _kept(keep)
    return preview(_main._manifest(job), remove)

@router.get("/jobs/{job_id}/assets/{asset}", dependencies=[Depends(verify_api_token)])

def job_asset(job_id: str, asset: str) -> Response:

    job = _main.store.get(job_id)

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

        return JSONResponse(_main._manifest(job))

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
        content = annotations.export(work_dir, crs, asset, _main._statuses_of(job_id))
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
