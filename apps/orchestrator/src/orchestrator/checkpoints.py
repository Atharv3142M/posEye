"""Independent checkpoints: surveyed points the engine never gets, compared with where the finished reconstruction puts them.

Each point is triangulated from its marks and the cameras in the engine's result, then its surveyed position is subtracted.
What the numbers include and leave out is described in Docs/GEOREFERENCING_AND_ACCURACY.md, section 5.4.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from rasterio.crs import CRS
from rasterio.errors import RasterioError
from rasterio.warp import transform as reproject

from orchestrator.accuracy import GCP_GEOJSON_PATH, calculate_rms, compute_residuals
from orchestrator.gcp import _UTM_HEADER
from orchestrator.geomap import GEOGRAPHIC, rotation_matrix

SAME_PLACE_M = 0.1  # closer than this, a checkpoint and a control point are one target
MIN_ANGLE_DEG = 1.0  # OpenSfM's own limit for triangulating a control point
MIN_NOISE_PX = 1.0  # a mark set by hand is hardly better than this, however well a few of them agree
MISMARKED_PX = 10.0
CONVERSION_TOLERANCE_M = 0.02
MAX_FROM_FLIGHT_M = 10_000


class CheckpointError(RuntimeError):
    """The checkpoints cannot be compared; the text says why."""


def _survey_crs(header: str) -> CRS:
    utm = _UTM_HEADER.match(header)
    try:
        return CRS.from_epsg((32600 if utm[2].upper() == "N" else 32700) + int(utm[1])) if utm else CRS.from_string(header)
    except (RasterioError, ValueError) as exc:
        raise CheckpointError(f"The coordinate system '{header}' is not known to posEye.") from exc


def _convert(source: CRS, target: CRS, places: list[Any]) -> np.ndarray:
    try:
        found = np.array(reproject(source, target, *(list(c) for c in zip(*places)))).T
    except (RasterioError, ValueError) as exc:
        raise CheckpointError("The surveyed positions could not be converted to the project's coordinate system.") from exc
    if not np.isfinite(found).all():
        raise CheckpointError("The surveyed positions do not fit their coordinate system. Check its code and the order of X and Y.")
    return found


def check_independent(control_header: str | None, control: list[dict[str, Any]], check_header: str, check: list[dict[str, Any]],
                      flight: tuple[float, float] | None = None) -> list[str]:
    """Errors for checkpoints that are also control points, or that could not be compared after hours of reconstruction.

    flight: longitude and latitude of one frame, when it has them.
    """
    try:
        there = _convert(_survey_crs(check_header), GEOGRAPHIC, [p["xyz"] for p in check])
        if (np.abs(there[:, :2]) > (180, 90)).any():
            raise CheckpointError("The checkpoints do not fit their coordinate system. Check its code and the order of X and Y.")
        lon, lat = flight or there[0][:2]
        flat = CRS.from_epsg((32700 if lat < 0 else 32600) + int((lon + 180) // 6) % 60 + 1)
        mine = _convert(_survey_crs(check_header), flat, [p["xyz"] for p in check])
        theirs = _convert(_survey_crs(control_header), flat, [p["xyz"] for p in control]) if control else []
        here = _convert(GEOGRAPHIC, flat, [(*flight, 0.0)])[0] if flight else None
    except CheckpointError as exc:
        return [str(exc)]
    errors = []
    for p, at in zip(check, mine):
        if here is not None and math.dist(at[:2], here[:2]) > MAX_FROM_FLIGHT_M:
            errors.append(f"Checkpoint '{p['name'] or 'unnamed'}' is {math.dist(at[:2], here[:2]) / 1000:,.0f} km from the flight. Check the coordinate system and the order of X and Y.")
        for other, place in zip(control, theirs):
            if p["name"] and p["name"] == other["name"]:
                errors.append(f"'{p['name']}' is both a control point and a checkpoint. A point the model was aligned to cannot check it.")
            elif math.dist(at[:2], place[:2]) < SAME_PLACE_M:
                errors.append(f"Checkpoint '{p['name'] or 'unnamed'}' is at the same place as control point '{other['name'] or 'unnamed'}'.")
    return errors


class _Camera:
    """One solved frame. Follows OpenSfM's perspective and Brown models, the ones ODM uses for drone cameras."""

    def __init__(self, shot: dict[str, Any], lens: dict[str, Any], size: tuple[int, int], origin: np.ndarray):
        self.centre = np.array(shot["translation"], float) - origin
        self.turn = rotation_matrix([float(v) for v in shot["rotation"]])
        kind = lens.get("projection_type")
        if kind == "brown":
            self.focal = np.array([lens["focal_x"], lens["focal_y"]], float)
            self.middle = np.array([lens["c_x"], lens["c_y"]], float)
        elif kind == "perspective":
            self.focal, self.middle = np.full(2, float(lens["focal"])), np.zeros(2)
        else:
            raise CheckpointError(f"The engine used a camera model posEye cannot measure with ({kind}).")
        self.k1, self.k2, self.k3, self.p1, self.p2 = (float(lens.get(k, 0.0)) for k in ("k1", "k2", "k3", "p1", "p2"))
        self.size = np.array(size, float)
        if not all(np.isfinite(v).all() for v in (self.centre, self.turn, self.focal, self.middle)) or not self.focal.all():
            raise CheckpointError("The engine's cameras are incomplete.")

    def _bend(self, p: np.ndarray) -> tuple[float, np.ndarray]:
        x, y = p
        r2 = x * x + y * y
        return (1 + r2 * (self.k1 + r2 * (self.k2 + r2 * self.k3)),
                np.array([2 * self.p1 * x * y + self.p2 * (r2 + 2 * x * x), 2 * self.p2 * x * y + self.p1 * (r2 + 2 * y * y)]))

    def depth(self, point: np.ndarray) -> float:
        return float(self.turn[2] @ (point - self.centre))

    def pixel(self, point: np.ndarray) -> np.ndarray:
        x, y, z = self.turn @ (point - self.centre)
        p = np.array([x / z, y / z])
        radial, tangential = self._bend(p)
        return ((p * radial + tangential) * self.focal + self.middle) * self.size.max() - 0.5 + self.size / 2

    def ray(self, pixel: np.ndarray) -> np.ndarray:
        """Direction to a pixel. Only a starting value, so a few rounds against the lens distortion are enough."""
        bent = ((pixel + 0.5 - self.size / 2) / self.size.max() - self.middle) / self.focal
        p = bent
        for _ in range(20):
            radial, tangential = self._bend(p)
            p = (bent - tangential) / radial
        ahead = self.turn.T @ np.array([*p, 1.0])
        return ahead / np.linalg.norm(ahead)


def _triangulate(views: list[tuple[_Camera, np.ndarray]]) -> dict[str, Any]:
    """Where the marks of one point meet: the place that is closest to them in the pictures."""
    rays = np.array([camera.ray(mark) for camera, mark in views])
    angle = math.degrees(math.acos(float(np.clip(rays @ rays.T, -1, 1).min())))
    if not angle >= MIN_ANGLE_DEG:  # also when it is not a number
        raise CheckpointError("The frames it is marked in see it from almost the same direction.")
    across = np.eye(3) - rays[:, :, None] * rays[:, None, :]
    point = np.linalg.solve(across.sum(0), sum(a @ camera.centre for a, (camera, _) in zip(across, views)))
    step = 1e-3 * np.eye(3)
    for _ in range(50):
        if any(camera.depth(point) <= 0 for camera, _ in views):
            raise CheckpointError("Its marks do not meet in front of the cameras. Check that they are on the same target.")
        off = np.concatenate([camera.pixel(point) - mark for camera, mark in views])
        slope = np.array([np.concatenate([camera.pixel(point + d) - camera.pixel(point - d) for camera, _ in views]) / 2e-3 for d in step]).T
        move = np.linalg.lstsq(slope, -off, rcond=None)[0]
        point = point + move
        if np.linalg.norm(move) < 1e-6:
            break
    else:
        raise CheckpointError("Its marks do not agree on one place.")
    apart = off.reshape(-1, 2)
    noise = max(MIN_NOISE_PX, math.sqrt(float(off @ off) / (len(off) - 3)))
    return {
        "at": point, "angleDeg": round(angle, 1), "pixelRms": round(math.sqrt(float((apart ** 2).sum(1).mean())), 2),
        "worstPixels": round(float(np.linalg.norm(apart, axis=1).max()), 2),
        "marking": noise * np.sqrt(np.diag(np.linalg.inv(slope.T @ slope))),
    }


def _solved(odm: Path) -> tuple[CRS, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """The project's CRS, the solved frames and the lenses, as the engine wrote them."""
    try:
        crs = CRS.from_string((odm / "odm_georeferencing" / "proj.txt").read_text(encoding="utf-8").strip())
        shots = {str(f["properties"]["filename"]): f["properties"]
                 for f in json.loads((odm / "odm_report" / "shots.geojson").read_text(encoding="utf-8"))["features"]}
        lenses = json.loads((odm / "cameras.json").read_text(encoding="utf-8"))
        if not isinstance(lenses, dict):
            raise ValueError("cameras.json is not an object")
    except (OSError, ValueError, KeyError, TypeError, RasterioError) as exc:
        raise CheckpointError("The engine's result has no camera positions in a known coordinate system.") from exc
    if not crs.is_projected or not math.isclose(crs.linear_units_factor[1], 1.0):
        raise CheckpointError("The project's coordinate system is not in metres.")
    return crs, shots, lenses


def _conversion_gap(odm: Path, crs: CRS, control_header: str | None, control: list[dict[str, Any]]) -> float | None:
    """How far posEye and the engine place the same surveyed control points apart. None when there is nothing to compare."""
    try:
        engine = {str(f["properties"]["id"]): f["geometry"]["coordinates"]
                  for f in json.loads((odm / GCP_GEOJSON_PATH).read_text(encoding="utf-8"))["features"]}
        both = [(p["xyz"], engine[p["name"]]) for p in control if p["name"] in engine]
        if not both:
            return None
        ours, theirs = (list(side) for side in zip(*both))
        return float(np.linalg.norm(_convert(_survey_crs(control_header or ""), crs, ours) - _convert(GEOGRAPHIC, crs, theirs), axis=1).max())
    except (OSError, ValueError, KeyError, TypeError):
        return None


def compare(odm: Path, sizes: dict[str, tuple[int, int]], header: str, points: list[dict[str, Any]],
            control_header: str | None = None, control: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The checkpoint part of a project's accuracy record. Raises CheckpointError when the engine's result cannot be used at all.

    sizes: width and height of every frame, in the pixels the marks were set in.
    """
    crs, shots, lenses = _solved(odm)
    surveyed = _convert(_survey_crs(header), crs, [p["xyz"] for p in points])
    origin = surveyed.mean(axis=0)
    rows, residuals = [], []
    for number, (p, truth) in enumerate(zip(points, surveyed), start=1):
        name = p["name"] or f"point {number}"
        row: dict[str, Any] = {"id": name, "framesMarked": len({image for image, _, _ in p["marks"]}), "framesUsed": 0, "problem": None}
        rows.append(row)
        try:
            marks = [m for m in p["marks"] if m[0] in shots]
            row["framesUsed"] = len({image for image, _, _ in marks})
            if row["framesUsed"] < 2:
                raise CheckpointError("The engine placed fewer than two of the frames it is marked in.")
            try:
                views = [(_Camera(shots[image], lenses[shots[image]["camera"].removeprefix("v2 ")], sizes[image], origin), np.array([px, py]))
                         for image, px, py in marks]
            except (KeyError, TypeError, ValueError) as exc:
                raise CheckpointError("The engine's cameras are incomplete.") from exc
            with np.errstate(all="ignore"):  # what fails becomes "not a number" and is refused below
                found = _triangulate(views)
            off = found.pop("at") + origin - truth
            marking = found.pop("marking")
            if not np.isfinite([*off, *marking]).all():
                raise CheckpointError("Its marks do not agree on one place.")
        except (CheckpointError, np.linalg.LinAlgError) as exc:
            row["problem"] = str(exc) if isinstance(exc, CheckpointError) else "Its marks do not agree on one place."
            continue
        residual, = compute_residuals([{"id": name, "type": "checkpoint", "dx": off[0], "dy": off[1], "dz": off[2]}])
        residuals.append(residual)
        # Where the checkpoint is, in the project's coordinates, so its spread can be judged.
        row.update(residual.as_dict(), **found, marking3D=round(float(np.linalg.norm(marking)), 3), x=round(float(truth[0]), 3), y=round(float(truth[1]), 3))

    warnings = [f"{r['id']}: its marks lie up to {r['worstPixels']:.0f} pixels from where they should meet. Either one is on the wrong spot, or the cameras are bent there."
                for r in rows if r.get("worstPixels", 0) > MISMARKED_PX]
    gap = _conversion_gap(odm, crs, control_header, control or [])
    if gap is not None and gap > CONVERSION_TOLERANCE_M:
        warnings.append(f"posEye and the engine convert the survey's coordinate system up to {gap:.2f} m apart, and the errors include that.")
    stats = calculate_rms(residuals, "checkpoint")
    return {
        "checkpoints": stats.as_dict() if stats else None,
        "checkpointValidation": "evaluated" if stats else "failed",
        "checkpointReport": {
            "method": "Triangulated from the marks and the engine's solved cameras; the engine did not get these points",
            "residualFrame": "project coordinate system (x=east, y=north, z=up)", "units": "meters", "signConvention": "reconstructed_minus_surveyed",
            "surveyCrs": header, "projectCrs": crs.to_string(), "conversionGapM": None if gap is None else round(gap, 4),
            "submitted": len(points), "points": rows, "warnings": warnings,
            "problem": None if stats else "None of the checkpoints could be measured.",
        },
    }
