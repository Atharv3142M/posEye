"""Map, tile, height, drawing, measurement and volume routes.

Import the API through orchestrator.main: these modules read shared state from it.
"""
from __future__ import annotations
from fastapi import Depends, HTTPException, Query
from fastapi.responses import Response
from orchestrator import annotations
from orchestrator.geomap import MapUnavailable, describe_map, project_grid, tile
from orchestrator.manifest import ManifestError
from orchestrator.terrain import describe_heights, height_tile, heights_at
from fastapi import APIRouter
from orchestrator import main as _main
from orchestrator.main import ORCHESTRATOR_VERSION, verify_api_token
from orchestrator.api_models import Drawing, DrawingText, Volume, VolumeBase, VolumeSettings

router = APIRouter()


def _map_job(job_id: str):
    job = _main.store.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    if job.stage != "ready":
        raise HTTPException(409, "The map is available when the project is finished.")
    # The engine gives a project without positions made-up coordinates, so its files alone cannot be trusted here.
    if not job.is_georeferenced:
        raise HTTPException(409, "This project has no position on Earth, so it cannot be drawn on a map.")
    return job

@router.get("/jobs/{job_id}/map", dependencies=[Depends(verify_api_token)])
def job_map(job_id: str) -> dict:
    """Coordinate system, orthophoto grid, flight path and frame positions. See Docs/MAP_VIEW.md."""
    job = _map_job(job_id)
    try:
        manifest = _main.store.save_manifest(job)
    except (ManifestError, OSError):  # the map only loses the frame times
        manifest = None
    try:
        return {**describe_map(job.work_dir, srt_path=job.srt_path, manifest=manifest),
                "heights": describe_heights(job.work_dir, project_grid(job.work_dir)[0], manifest),
                "heightAgreement": _main.height_agreement(job.work_dir)}
    except MapUnavailable as exc:
        raise HTTPException(409, str(exc)) from exc

@router.get("/jobs/{job_id}/map/tiles/{level}/{column}/{row}", dependencies=[Depends(verify_api_token)])
def map_tile(job_id: str, level: int, column: int, row: int) -> Response:
    png = tile(_map_job(job_id).work_dir, level, column, row)
    if png is None:
        raise HTTPException(404, "No such tile")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

@router.get("/jobs/{job_id}/map/heights", dependencies=[Depends(verify_api_token)])
def map_heights_at(job_id: str, x: float = Query(allow_inf_nan=False), y: float = Query(allow_inf_nan=False)) -> dict:
    return heights_at(_map_job(job_id).work_dir, x, y)

def _drawings(job_id: str):
    """The folder and coordinate system of a project's drawings, and what a saved file says about where their numbers come from."""
    job = _map_job(job_id)
    try:
        crs = project_grid(job.work_dir)[0]
    except MapUnavailable as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        outputs = {o["name"]: o["sha256"] for o in _main.store.save_manifest(job)["outputs"]}
    except (ManifestError, OSError):  # then only the hashes are not recorded
        outputs = {}
    return job.work_dir, crs, {
        "savedBy": ORCHESTRATOR_VERSION, "project": {"id": job.id, "name": job.name},
        "positionsFrom": "ground control points" if job.georeferencing.get("metricScaleStatus") == "gcp_control" else "drone GPS",
        "heightFiles": {layer: outputs.get(f"{layer}.tif") for layer in ("dsm", "dtm")},
    }

def _not_withheld(statuses: dict[str, str], measurement: str, what: str) -> None:
    """Refuses a precise number the project cannot back up. Relative numbers are not refused."""
    if statuses.get(measurement) == "invalid":
        raise HTTPException(409, f"The {what} is withheld: this project's {measurement} numbers are not reliable enough to show or export. "
                                 "The quality report says why.")

@router.post("/jobs/{job_id}/map/measure", dependencies=[Depends(verify_api_token)])
def measure_drawing(job_id: str, body: Drawing) -> dict:
    """Measure without saving."""
    work_dir, crs, _ = _drawings(job_id)
    if body.type in annotations.MEASURED_AS:
        _not_withheld(_main._statuses_of(job_id), annotations.MEASURED_AS[body.type], "measurement")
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

@router.post("/jobs/{job_id}/map/volume", dependencies=[Depends(verify_api_token)])
def volume_of_drawing(job_id: str, body: Volume) -> dict:
    """Fill and cut of an outline against a level plane or the other layer. Nothing is saved."""
    work_dir, crs, _ = _drawings(job_id)
    _not_withheld(_main._statuses_of(job_id), "volume", "volume")
    return annotations.volume(work_dir, crs, body.points, body.surface, _base_of(body.base))

@router.get("/jobs/{job_id}/map/annotations", dependencies=[Depends(verify_api_token)])
def list_drawings(job_id: str) -> list[dict]:
    work_dir, crs, _ = _drawings(job_id)
    return annotations.withhold_all(annotations.read(work_dir, crs), _main._statuses_of(job_id))["items"]

@router.post("/jobs/{job_id}/map/annotations", dependencies=[Depends(verify_api_token)])
def add_drawing(job_id: str, body: Drawing) -> dict:
    return annotations.add(*_drawings(job_id), body.type, body.points, statuses=_main._statuses_of(job_id))

@router.post("/jobs/{job_id}/map/annotations/{item_id}", dependencies=[Depends(verify_api_token)])
def describe_drawing(job_id: str, item_id: str, body: DrawingText) -> dict:
    try:
        item = annotations.describe(*_drawings(job_id), item_id, body.name, body.note)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc
    return annotations.withhold(item, _main._statuses_of(job_id))

@router.post("/jobs/{job_id}/map/annotations/{item_id}/volume", dependencies=[Depends(verify_api_token)])
def save_volume(job_id: str, item_id: str, body: VolumeSettings) -> dict:
    """Works out and keeps the volume of a saved area, against the chosen base. Replaces an earlier one."""
    base = _base_of(body.base)
    _not_withheld(_main._statuses_of(job_id), "volume", "volume")
    try:
        return annotations.save_volume(*_drawings(job_id), item_id, body.surface, base)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc

@router.delete("/jobs/{job_id}/map/annotations/{item_id}/volume", dependencies=[Depends(verify_api_token)])
def remove_volume(job_id: str, item_id: str) -> dict:
    try:
        annotations.remove_volume(*_drawings(job_id), item_id)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc
    return {"ok": True}

@router.delete("/jobs/{job_id}/map/annotations/{item_id}", dependencies=[Depends(verify_api_token)])
def remove_drawing(job_id: str, item_id: str) -> dict:
    try:
        annotations.remove(*_drawings(job_id), item_id)
    except KeyError as exc:
        raise HTTPException(404, "This measurement no longer exists") from exc
    return {"ok": True}

@router.get("/jobs/{job_id}/map/heights/{layer}/{style}", dependencies=[Depends(verify_api_token)])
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
