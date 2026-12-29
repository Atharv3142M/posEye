"""Project comparison routes: pair summary, change heatmap, change series and change raster.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
from pathlib import Path
from fastapi import Depends, HTTPException, Query
from fastapi.responses import Response
from orchestrator import history
from orchestrator.manifest import compare
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import verify_api_token
from orchestrator.api_map import _map_job

router = APIRouter()


@router.get("/jobs/{job_id}/compare/{other_id}", dependencies=[Depends(verify_api_token)])
def compare_jobs(job_id: str, other_id: str) -> dict:
    """What two runs share and where they differ, from their manifests."""
    first, second = _main.store.get(job_id), _main.store.get(other_id)
    if not first or not second:
        raise HTTPException(404, "Unknown job")
    return compare(_main._manifest(first), _main._manifest(second))

def _pair_dirs(job_id: str, other_id: str) -> tuple[Path, Path]:
    """The earlier and later project of one site, both finished and georeferenced."""
    return _map_job(job_id).work_dir, _map_job(other_id).work_dir

@router.post("/jobs/{job_id}/compare/{other_id}", dependencies=[Depends(verify_api_token)])
def compare_projects(job_id: str, other_id: str, threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False),
                     showUnchecked: bool = Query(False)) -> dict:
    """Change in surface heights from this earlier project to the later one, and the volume of each area saved here. Nothing is saved."""
    return history.compare(*_pair_dirs(job_id, other_id), threshold, show_unchecked=showUnchecked)

@router.get("/jobs/{job_id}/compare/{other_id}/change.png", dependencies=[Depends(verify_api_token)])
def compare_heatmap(job_id: str, other_id: str, threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False)) -> Response:
    return Response(history.heatmap(*_pair_dirs(job_id, other_id), threshold), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

@router.get("/series", dependencies=[Depends(verify_api_token)])
def change_series(jobs: list[str] = Query(...), threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False),
                  showUnchecked: bool = Query(False)) -> dict:
    """The change through several finished projects of one site, in the order given (earliest first). Nothing is saved."""
    return history.series([_map_job(job_id).work_dir for job_id in jobs], threshold, show_unchecked=showUnchecked)

@router.get("/jobs/{job_id}/compare/{other_id}/change.tif", dependencies=[Depends(verify_api_token)])
def compare_change_raster(job_id: str, other_id: str, threshold: float = Query(history.THRESHOLD_M, gt=0, le=2, allow_inf_nan=False),
                          showUnchecked: bool = Query(False)) -> Response:
    """The change as a GeoTIFF for GIS. Refused with the volumes while a check fails, unless the person asks to see them anyway."""
    return Response(history.change_raster(*_pair_dirs(job_id, other_id), threshold, show_unchecked=showUnchecked), media_type="image/tiff",
                    headers={"Cache-Control": "private, no-store"})
