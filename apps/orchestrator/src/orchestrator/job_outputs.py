from __future__ import annotations

from pathlib import Path
from typing import Any



def point_cloud_file(odm: Path) -> Path | None:
    """The full point cloud. ODM also writes many small preview tiles (entwine_pointcloud) that are LAZ files too."""
    return next((p for p in sorted(odm.rglob("*.laz")) if "entwine_pointcloud" not in p.relative_to(odm).parts), None)


def alignment_record(work_dir: Path, accuracy: dict[str, Any]) -> dict[str, Any]:
    """How well the solved cameras agree with each other and with GPS, and the engine's own control-point errors.

    Nothing is recomputed from images. A camera check that cannot be read is recorded as unknown, never as ok.
    """
    import json

    from orchestrator.cameras import height_agreement

    shots = next(iter(sorted((work_dir / "odm").rglob("shots.geojson"))), None)
    try:
        if shots is not None:
            json.loads(shots.read_text(encoding="utf-8"))["features"]  # a file that is there but unreadable is not "no cameras"
        heights = height_agreement(work_dir)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:  # a damaged file must not stop the record
        heights = {"status": "unknown", "reason": f"The camera heights could not be checked: {type(exc).__name__}."}
    return {
        "heightAgreement": heights,
        "controlPoints": accuracy.get("controlPoints"),
        "checkpoints": accuracy.get("checkpoints"),
    }


def export_files(work_dir: Path) -> dict[str, Path]:
    """Every file the app can export from a finished project, by its export name."""
    odm = work_dir / "odm"
    found = {
        "model.glb": work_dir / "model.glb",
        "all.zip": work_dir / "all.zip",
        "model.laz": point_cloud_file(odm),
        **{name: next(iter(sorted(odm.rglob(pattern))), None) for name, pattern in (
            ("orthophoto.tif", "*orthophoto*.tif"), ("dsm.tif", "*dsm*.tif"), ("dtm.tif", "*dtm*.tif"), ("report.pdf", "*report*.pdf"))},
    }
    return {name: path for name, path in found.items() if path and path.is_file()}


def _inspect_georeferencing(unpacked: Path, geotagged_frames: int) -> tuple[bool, dict[str, Any]]:
    """Determine structured geospatial metadata from actual reconstruction outputs."""
    coords_txt = unpacked / "odm_georeferencing" / "coords.txt"
    proj_txt = unpacked / "odm_georeferencing" / "proj.txt"
    geo_model = (unpacked / "odm_texturing" / "odm_textured_model_geo.obj").is_file() or any(unpacked.rglob("*_geo.obj"))

    crs = None
    if proj_txt.is_file():
        try:
            crs = proj_txt.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            pass

    has_transform = coords_txt.is_file()
    has_geo_output = bool(geo_model or has_transform)
    is_georef = bool(has_geo_output and (crs is not None or has_transform))

    # Only what the output states: an EPSG code alone does not tell us its unit, and ODM never reports a vertical datum.
    proj = (crs or "").lower()
    horiz_units = "meters" if ("+units=m " in proj + " " or "utm" in proj) else ("degrees" if "+proj=longlat" in proj else None)
    metric_scale = "approximate_consumer_gps" if (is_georef and geotagged_frames > 0) else "unreferenced"

    meta = {
        "gpsMetadataAvailable": geotagged_frames > 0,
        "odmGeoreferencingOutputAvailable": has_geo_output,
        "crsIdentified": crs,
        "horizontalUnits": horiz_units,
        "verticalDatum": None,
        "metricScaleStatus": metric_scale,
        "coordinateTransformAvailable": has_transform,
        "checkpointValidationStatus": "unvalidated",
    }
    return is_georef, meta
