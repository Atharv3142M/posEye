"""The 2D map of a finished project: orthophoto tiles, flight path and camera positions, all in the project's own CRS.

Nothing here uses the network. Which file each layer comes from is described in Docs/MAP_VIEW.md.
"""
from __future__ import annotations

import io
import json
import logging
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from pipeline.exif import read_gps_exif
from pipeline.srt import MAX_GAP_S, parse_srt
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.warp import transform as reproject
from rasterio.windows import Window

from orchestrator.manifest import file_sha256

logger = logging.getLogger("orchestrator.geomap")

TILE = 256
TELEMETRY_FILE = "telemetry.srt"  # the copy a run keeps, so the map still has the flight path without the SD card
TRACK_STEP_M = 0.25  # telemetry repeats positions many times a second; closer ones add nothing to a drawn line
GEOGRAPHIC = CRS.from_epsg(4326)
# GDAL may only open what the engine makes, never formats that point to other files or addresses.
DRIVER = "GTiff"


class MapUnavailable(RuntimeError):
    """The project cannot be shown on a map; the text says why."""


def _orthophoto_file(work_dir: Path) -> Path | None:
    from orchestrator.jobs import export_files

    return export_files(work_dir).get("orthophoto.tif")


def _describe_orthophoto(path: Path) -> tuple[CRS, dict[str, Any]]:
    """Its CRS and pixel grid. Raises MapUnavailable for a picture that cannot be placed exactly as it is stored."""
    try:
        with rasterio.open(path, driver=DRIVER) as src:
            t, crs = src.transform, src.crs
            if not crs or t.is_identity:
                raise MapUnavailable("The orthophoto has no position.")
            if src.count < 3 or src.dtypes[0] != "uint8":
                raise MapUnavailable("The orthophoto is not an ordinary colour picture.")
            if t.b or t.d or t.a <= 0 or not math.isclose(t.a, -t.e, rel_tol=0.01):  # ODM fits whole pixels into the area, so they are off by a hair
                raise MapUnavailable("The orthophoto is rotated or has uneven pixels.")
            return crs, {
                "width": src.width, "height": src.height, "pixelWidth": t.a, "pixelHeight": -t.e, "left": t.c, "top": t.f, "tileSize": TILE,
                "levels": max(0, math.ceil(math.log2(max(src.width, src.height) / TILE))),
            }
    except RasterioError as exc:
        raise MapUnavailable("The orthophoto could not be read.") from exc


def _describe_crs(crs: CRS, x: float, y: float) -> dict[str, Any]:
    if not crs.is_projected:
        raise MapUnavailable("The project's coordinate system is not a flat one, so distances cannot be drawn.")
    unit, metres = crs.linear_units_factor
    wkt = crs.to_wkt()
    epsg = crs.to_epsg()
    name = re.match(r'\w+\["([^"]+)"', CRS.from_epsg(epsg).to_wkt() if epsg else wkt)  # a PROJ string carries no name
    (lon,), (lat,) = reproject(crs, GEOGRAPHIC, [x], [y])
    (x0, x1), (y0, y1) = reproject(GEOGRAPHIC, crs, [lon, lon], [lat, lat + 1e-4])
    return {
        "name": name.group(1) if name else None, "epsg": epsg, "unit": unit, "unitToMetre": metres,
        # Clockwise angle from grid north, which is up on this map, to true north.
        "trueNorthDeg": round(math.degrees(math.atan2(x1 - x0, y1 - y0)), 3),
        "gpsDatum": bool(re.search(r"WGS[ _]?(19)?84", wkt)),
    }


def _telemetry(work_dir: Path, srt_path: Path | None, recorded_sha256: str | None) -> Path | None:
    kept = work_dir / TELEMETRY_FILE
    if kept.is_file():
        return kept
    # Projects of earlier versions kept no copy. The original counts only while it is provably the file that was used.
    try:
        if srt_path and recorded_sha256 and file_sha256(srt_path) == recorded_sha256:
            return srt_path
    except OSError:
        pass
    return None


def _track(path: Path, crs: CRS, metres: float) -> list[list[list[float]]]:
    """The recorded path as lines; a line ends where positions are missing for longer than MAX_GAP_S."""
    placed = [s for s in parse_srt(path) if s.latitude is not None and s.longitude is not None]
    if not placed:
        return []
    xs, ys = reproject(GEOGRAPHIC, crs, [s.longitude for s in placed], [s.latitude for s in placed])
    lines: list[list[list[float]]] = []
    for i, (sample, x, y) in enumerate(zip(placed, xs, ys)):
        if not i or sample.t_start - placed[i - 1].t_end > MAX_GAP_S:
            lines.append([[x, y]])
        elif math.dist((x, y), lines[-1][-1]) * metres >= TRACK_STEP_M:
            lines[-1].append([x, y])
    return [line for line in lines if len(line) > 1]


def rotation_matrix(rotation: list[float]) -> np.ndarray:
    """OpenSfM's rotation, an axis times an angle, as the matrix that turns the project's axes into the camera's (x right, y down, z ahead)."""
    angle = np.linalg.norm(rotation)
    x, y, z = np.asarray(rotation) / (angle or 1.0)
    cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * cross + (1 - math.cos(angle)) * cross @ cross


def _looking(rotation: list[float]) -> tuple[float, float]:
    """Where a camera points: degrees clockwise from grid north, and degrees above the horizon (negative is down)."""
    turn = rotation_matrix(rotation)
    ahead, up = turn[2], -turn[1]
    # Straight down, only the top edge of the picture says which way the camera is turned.
    east, north = (ahead + up)[:2] if ahead[2] < 0 else ahead[:2]
    return round(math.degrees(math.atan2(east, north)) % 360, 2), round(math.degrees(math.asin(max(-1.0, min(1.0, ahead[2])))), 2)


def _solved_cameras(work_dir: Path) -> dict[str, dict[str, Any]]:
    """Where the engine placed each camera and where it looks. ODM writes both in the project's CRS."""
    path = next(iter(sorted((work_dir / "odm").rglob("shots.geojson"))), None)
    if path is None:
        return {}
    try:
        found = {}
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
            shot = feature["properties"]
            x, y, z = (float(v) for v in shot["translation"])
            rotation = [float(v) for v in shot.get("rotation") or []]
            if not all(map(math.isfinite, (x, y, z, *rotation))):
                continue
            heading, pitch = _looking(rotation) if len(rotation) == 3 else (None, None)
            found[str(shot["filename"])] = {"solved": [x, y], "height": z, "headingDeg": heading, "pitchDeg": pitch}
        return found
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Camera positions in %s could not be read: %s", path, exc)
        return {}


def _model_offset(work_dir: Path) -> list[float] | None:
    """What ODM subtracted from the model's coordinates: the second line of coords.txt."""
    try:
        x, y = (float(v) for v in (work_dir / "odm" / "odm_georeferencing" / "coords.txt").read_text(encoding="utf-8").splitlines()[1].split()[:2])
    except (OSError, ValueError, IndexError):
        return None
    return [x, y] if math.isfinite(x) and math.isfinite(y) else None


def flight_position(frames_dir: Path) -> tuple[float, float] | None:
    """Longitude and latitude of the first frame that has them."""
    for path in sorted(frames_dir.glob("*.jpg")):
        try:
            lat, lon, _ = read_gps_exif(path)
        except Exception:  # a frame without readable EXIF says nothing about the others
            continue
        if lat is not None and lon is not None:
            return lon, lat
    return None


def _frames(work_dir: Path, crs: CRS, metres: float, times: dict[str, float]) -> list[dict[str, Any]]:
    cameras = _solved_cameras(work_dir)
    solved = {name: camera["solved"] for name, camera in cameras.items()}
    # Masks are stored beside the frames as PNG.
    files = {p.name: p for p in (work_dir / "extract" / "frames").glob("*.jpg")}
    names = sorted(files.keys() | solved.keys())
    gps: dict[str, list[float]] = {}
    tagged = []
    for name in names:
        try:
            lat, lon, _ = read_gps_exif(files[name])
        except Exception:  # deleted or damaged since the run; the engine's position can still be shown
            continue
        if lat is not None and lon is not None:
            tagged.append((name, lon, lat))
    if tagged:
        xs, ys = reproject(GEOGRAPHIC, crs, [t[1] for t in tagged], [t[2] for t in tagged])
        gps = {t[0]: [x, y] for t, x, y in zip(tagged, xs, ys) if math.isfinite(x) and math.isfinite(y)}
    return [{
        "name": name, "timeS": times.get(name), "gps": gps.get(name), "solved": solved.get(name),
        "offsetM": round(math.dist(gps[name], solved[name]) * metres, 3) if name in gps and name in solved else None,
        **{key: cameras.get(name, {}).get(key) for key in ("height", "headingDeg", "pitchDeg")},
    } for name in names]


def project_grid(work_dir: Path) -> tuple[CRS, dict[str, Any] | None, str | None]:
    """The project's CRS, its orthophoto's pixels, and why the orthophoto cannot be drawn."""
    ortho_path, ortho, problem = _orthophoto_file(work_dir), None, None
    crs = None
    if ortho_path:
        try:
            crs, ortho = _describe_orthophoto(ortho_path)
        except MapUnavailable as exc:
            problem = str(exc)
    if crs is None:
        try:
            crs = CRS.from_string((work_dir / "odm" / "odm_georeferencing" / "proj.txt").read_text(encoding="utf-8").strip())
        except (OSError, ValueError, RasterioError) as exc:
            raise MapUnavailable("The engine did not say which coordinate system this project uses.") from exc
    if not crs.is_projected:
        raise MapUnavailable("The project's coordinate system is not a flat one, so distances cannot be drawn.")
    return crs, ortho, problem


def describe_map(work_dir: Path, *, srt_path: Path | None = None, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Everything the map draws except the picture itself. Positions are [x, y] in the project's CRS."""
    crs, ortho, problem = project_grid(work_dir)
    metres = crs.linear_units_factor[1]

    manifest = manifest or {}
    times = {s["file"]: s.get("timeS") for s in (manifest.get("frames") or {}).get("samples") or [] if s.get("file")}
    frames = _frames(work_dir, crs, metres, times)
    recorded = ((manifest.get("inputs") or {}).get("telemetry") or {}).get("sha256")
    telemetry = _telemetry(work_dir, srt_path, recorded)
    track = _track(telemetry, crs, metres) if telemetry else []

    if ortho:
        centre = (ortho["left"] + ortho["width"] * ortho["pixelWidth"] / 2, ortho["top"] - ortho["height"] * ortho["pixelHeight"] / 2)
    else:
        centre = next((f["solved"] or f["gps"] for f in frames if f["solved"] or f["gps"]), None) or (track and track[0][0])
        if not centre:
            raise MapUnavailable("This project has no orthophoto and no positions to draw.")
    offsets = [f["offsetM"] for f in frames if f["offsetM"] is not None]
    return {
        "crs": _describe_crs(crs, *centre),
        "orthophoto": ortho, "orthophotoProblem": problem,
        "modelOffset": _model_offset(work_dir),
        "track": track,
        "frames": frames,
        "offsets": {"count": len(offsets), "medianM": round(float(np.median(offsets)), 3), "maxM": max(offsets)} if offsets else None,
    }


def _blank_tile() -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0)).save(out, "PNG")
    return out.getvalue()


def tile(work_dir: Path, level: int, column: int, row: int) -> bytes | None:
    """One PNG tile. Level 0 has the orthophoto's own pixels; each further level halves them.

    A tile outside the picture is an empty PNG, not an error: the map asks for the edge tiles, and a browser refuses an
    error body where it expects an image (ERR_BLOCKED_BY_ORB), which the map then shows as an unreadable picture.
    None only for a level or file that does not exist.
    """
    path = _orthophoto_file(work_dir)
    if path is None or level < 0 or level > 30:
        return None
    if min(column, row) < 0:
        return _blank_tile()
    # shortcut: NodeODM always asks ODM for a Cloud Optimized GeoTIFF, which holds smaller versions of the picture; an engine
    # that does not would make the low zoom levels of a large picture slow, and then needs a prepared copy.
    span = TILE << level
    with rasterio.open(path, driver=DRIVER) as src:
        x, y = column * span, row * span
        if x >= src.width or y >= src.height:
            return _blank_tile()
        window = Window(x, y, min(span, src.width - x), min(span, src.height - y))
        shape = (max(1, round(window.height / (1 << level))), max(1, round(window.width / (1 << level))))
        pixels = np.zeros((TILE, TILE, 4), np.uint8)
        area = pixels[:shape[0], :shape[1]]
        area[..., :3] = np.moveaxis(src.read((1, 2, 3), window=window, out_shape=(3, *shape), resampling=Resampling.average), 0, -1)
        area[..., 3] = src.dataset_mask(window=window, out_shape=shape, resampling=Resampling.average)
    out = io.BytesIO()
    Image.fromarray(pixels, "RGBA").save(out, "PNG", compress_level=1)
    return out.getvalue()
