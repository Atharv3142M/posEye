"""Notes, lines and areas drawn on a project's map: measured, kept in the project folder, and exported for GIS programs.

What each number means is described in Docs/MAP_VIEW.md, section Measurements.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import secrets
import sqlite3
import struct
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
from rasterio.crs import CRS
from rasterio.errors import RasterioError
from rasterio.warp import transform as reproject

from orchestrator.geomap import GEOGRAPHIC
from orchestrator.terrain import LAYERS, height_files, line_heights, stored_heights, surface_area, surface_volume

ANNOTATIONS_FILE = "annotations.json"
SCHEMA, SCHEMA_VERSION = "poseye.annotations", 1
KINDS = {"note": 1, "line": 2, "area": 3}  # and the fewest points of each
MAX_POINTS = 500
EXPORTS = ("measurements.gpkg", "measurements.geojson", "measurements.csv")
Points = list[tuple[float, float]]

_lock = threading.Lock()  # requests run in several threads, and each change rewrites the file


class AnnotationError(ValueError):
    """The drawing cannot be measured; the text says why."""


class AnnotationsUnusable(RuntimeError):
    """The saved file cannot be used and was left as it is; the text says why."""


def _edges_cross(p: np.ndarray) -> bool:
    """Whether two edges of the closed outline meet anywhere but at the corner they share."""
    q, n = np.roll(p, -1, axis=0), len(p)

    def side(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
        return np.sign((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))

    def within(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
        return ((np.minimum(a, b) <= c) & (c <= np.maximum(a, b))).all(axis=1)

    i, j = np.triu_indices(n, 1)
    beside = (j - i == 1) | ((i == 0) & (j == n - 1))
    # Two edges at one corner only overlap when the outline turns straight back.
    back = np.roll(p, 1, axis=0) - p
    ahead = q - p
    if ((back[:, 0] * ahead[:, 1] == back[:, 1] * ahead[:, 0]) & ((back * ahead).sum(axis=1) > 0)).any():
        return True
    a, b, c, d = p[i[~beside]], q[i[~beside]], p[j[~beside]], q[j[~beside]]
    s1, s2, s3, s4 = side(a, b, c), side(a, b, d), side(c, d, a), side(c, d, b)
    touching = ((s1 == 0) & within(a, b, c)) | ((s2 == 0) & within(a, b, d)) | ((s3 == 0) & within(c, d, a)) | ((s4 == 0) & within(c, d, b))
    return bool((((s1 != s2) & (s3 != s4) & (s1 * s2 * s3 * s4 != 0)) | touching).any())


def _signed_area(points: Points) -> float:
    """In square map units, positive when the corners run anticlockwise."""
    p = np.asarray(points) - points[0]  # coordinates in the millions would otherwise cost the last digits
    q = np.roll(p, -1, axis=0)
    return float((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum() / 2)


def _placed(crs: CRS, points: Points) -> None:
    """Raises AnnotationError unless every point lies where the project's coordinate system can place it."""
    try:
        lon, lat = reproject(crs, GEOGRAPHIC, [p[0] for p in points], [p[1] for p in points])
    except Exception:  # rasterio lets GDAL's own errors through, which have no public class
        lon, lat = [math.inf], [math.inf]
    if not all(map(math.isfinite, (*lon, *lat))):
        raise AnnotationError("A point lies outside the area of the project's coordinate system.")


def _outline_area(crs: CRS, points: Points) -> float:
    """Square metres inside a closed outline on the map. Raises AnnotationError for one that crosses itself or has no area."""
    if _edges_cross(np.asarray(points) - points[0]):
        raise AnnotationError("The outline crosses or touches itself.")
    area = abs(_signed_area(points)) * crs.linear_units_factor[1] ** 2
    if not area:
        raise AnnotationError("The corners lie on one line.")
    return area


def measure(work_dir: Path, crs: CRS, kind: str, points: Points) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The numbers to keep, all in metres, and a line's elevation profile. Raises AnnotationError for a drawing without a clear meaning."""
    if len(points) < KINDS[kind]:
        raise AnnotationError("There are too few points.")
    if len(points) > MAX_POINTS:
        raise AnnotationError(f"There are more than {MAX_POINTS} points.")
    _placed(crs, points)
    ring = points + points[:1] if kind == "area" else points
    if any(a == b for a, b in zip(ring, ring[1:])):
        raise AnnotationError("Two points in a row are at the same place.")

    metres = crs.linear_units_factor[1]
    length = sum(math.dist(a, b) for a, b in zip(ring, ring[1:])) * metres
    files = height_files(work_dir, crs)
    if kind == "note":
        return {layer: {"heightM": stored_heights(files[layer], points)[0]} if layer in files else None for layer in LAYERS}, None
    if kind == "line":
        along, profile = line_heights(files, points)
        return {"lengthM": length, **along}, profile
    area = _outline_area(crs, points)
    return {"areaM2": area, "perimeterM": length, **{layer: surface_area(files[layer], points, area) if layer in files else None for layer in LAYERS}}, None


def volume(work_dir: Path, crs: CRS, points: Points, surface: str, base: float | str) -> dict[str, Any]:
    """Fill and cut in cubic metres between a surface layer and a base inside an outline.

    `base` is one height in metres for a level plane, or the name of the other layer, which is the ground under a stockpile.
    Raises AnnotationError when the outline, a layer or the base cannot give a volume that means something.
    """
    if len(points) < KINDS["area"]:
        raise AnnotationError("An outline needs at least three points.")
    if len(points) > MAX_POINTS:
        raise AnnotationError(f"There are more than {MAX_POINTS} points.")
    _placed(crs, points)
    if any(a == b for a, b in zip(points + points[:1], points[1:] + points[:1])):
        raise AnnotationError("Two points in a row are at the same place.")
    flat = _outline_area(crs, points)
    files = height_files(work_dir, crs)
    if surface not in files:
        raise AnnotationError(f"The {surface.upper()} heights cannot be measured on in this project.")
    if isinstance(base, str):
        if base == surface:
            raise AnnotationError("The base must be a different surface from the one measured.")
        if base not in files:
            raise AnnotationError(f"The {base.upper()} heights cannot be measured on in this project.")
        base_source: float | Path = files[base]
    else:
        if not math.isfinite(base):
            raise AnnotationError("The base height is not a number.")
        base_source = float(base)
    found = surface_volume(files[surface], base_source, points, flat)
    return {"surface": surface, "base": base if isinstance(base, str) else {"heightM": float(base)}, **found}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read(work_dir: Path, crs: CRS) -> dict[str, Any]:
    """The saved file, or an empty one. Raises AnnotationsUnusable rather than guess at a bad file."""
    damaged = "The file with this project's measurements is damaged and was left unchanged."
    try:
        data = json.loads((work_dir / ANNOTATIONS_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "items": []}
    except (OSError, ValueError) as exc:
        raise AnnotationsUnusable(damaged) from exc
    version = data.get("schemaVersion") if isinstance(data, dict) and data.get("schema") == SCHEMA else None
    if type(version) is not int or version < 1:
        raise AnnotationsUnusable(damaged)
    if version > SCHEMA_VERSION:
        raise AnnotationsUnusable("The measurements were saved by a newer version of posEye. Update posEye to use them.")
    try:
        saved_crs = CRS.from_wkt(data["crs"]["wkt"])
        whole = all(item["type"] in KINDS and {"id", "name", "note", "createdAt", "updatedAt"} <= item.keys() and isinstance(item["measured"], dict)
                    and all(len(p) == 2 and all(isinstance(v, (int, float)) for v in p) for p in item["points"]) for item in data["items"])
    except (KeyError, TypeError, AttributeError, RasterioError) as exc:
        raise AnnotationsUnusable(damaged) from exc
    if not whole:
        raise AnnotationsUnusable(damaged)
    if saved_crs != crs:
        raise AnnotationsUnusable("The measurements were drawn in another coordinate system than this project's, so they are not shown.")
    return data


def _change(work_dir: Path, crs: CRS, provenance: dict[str, Any], change: Callable[[list[dict[str, Any]]], Any]) -> Any:
    with _lock:
        data = read(work_dir, crs)
        result = change(data["items"])
        unit, metres = crs.linear_units_factor
        data |= {**provenance, "crs": {"epsg": crs.to_epsg(), "unit": unit, "unitToMetre": metres, "wkt": crs.to_wkt()}}
        path = work_dir / ANNOTATIONS_FILE
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, ensure_ascii=False, allow_nan=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return result


def _index(items: list[dict[str, Any]], item_id: str) -> int:
    """Raises KeyError when it is gone."""
    for i, item in enumerate(items):
        if item["id"] == item_id:
            return i
    raise KeyError(item_id)


MEASURED_AS = {"line": "distance", "area": "area"}  # the eligibility kind that a drawing's numbers belong to


def withhold(item: dict[str, Any], statuses: dict[str, str]) -> dict[str, Any]:
    """The item as it may be shown or exported. Numbers whose eligibility status is "invalid" are taken out, and the item says which."""
    gone = []
    out = dict(item)
    if statuses.get(MEASURED_AS.get(item["type"], "")) == "invalid":
        out["measured"] = {}
        gone.append(MEASURED_AS[item["type"]])
    if "volume" in item and statuses.get("volume") == "invalid":
        out.pop("volume")
        gone.append("volume")
    if gone:
        out["withheld"] = gone
    return out


def withhold_all(data: dict[str, Any], statuses: dict[str, str]) -> dict[str, Any]:
    return {**data, "items": [withhold(item, statuses) for item in data["items"]]}


def add(work_dir: Path, crs: CRS, provenance: dict[str, Any], kind: str, points: Points,
        statuses: dict[str, str] | None = None) -> dict[str, Any]:
    measured, _ = measure(work_dir, crs, kind, points)  # checks the drawing even when its numbers are withheld
    if statuses is not None and withhold({"type": kind, "measured": measured}, statuses)["measured"] == {}:
        measured = {}  # kept as nothing, so the number is not on disk either

    def change(items: list[dict[str, Any]]) -> dict[str, Any]:
        names, number = {item["name"] for item in items}, 1
        while (name := f"{kind.capitalize()} {number}") in names:
            number += 1
        now = _now()
        items.append({"id": secrets.token_hex(6), "type": kind, "name": name, "note": "", "points": [list(p) for p in points],
                      "measured": measured, "createdAt": now, "updatedAt": now})
        return items[-1]
    item = _change(work_dir, crs, provenance, change)
    return item if statuses is None else withhold(item, statuses)


def describe(work_dir: Path, crs: CRS, provenance: dict[str, Any], item_id: str, name: str, note: str) -> dict[str, Any]:
    def change(items: list[dict[str, Any]]) -> dict[str, Any]:
        item = items[_index(items, item_id)]
        item.update(name=name, note=note, updatedAt=_now())
        return item
    return _change(work_dir, crs, provenance, change)


def remove(work_dir: Path, crs: CRS, provenance: dict[str, Any], item_id: str) -> None:
    _change(work_dir, crs, provenance, lambda items: items.pop(_index(items, item_id)))


def save_volume(work_dir: Path, crs: CRS, provenance: dict[str, Any], item_id: str, surface: str, base: float | str) -> dict[str, Any]:
    """Works out the volume of a saved area against a base and keeps it with the area, replacing any volume it had.

    Raises KeyError when the area is gone and AnnotationError when it is not an area or no volume can be given.
    """
    def change(items: list[dict[str, Any]]) -> dict[str, Any]:
        item = items[_index(items, item_id)]
        if item["type"] != "area":
            raise AnnotationError("Only an area can have a volume.")
        found = volume(work_dir, crs, [tuple(p) for p in item["points"]], surface, base)
        item["volume"] = {**found, "savedAt": _now()}
        item["updatedAt"] = _now()
        return item["volume"]
    return _change(work_dir, crs, provenance, change)


def remove_volume(work_dir: Path, crs: CRS, provenance: dict[str, Any], item_id: str) -> None:
    def change(items: list[dict[str, Any]]) -> None:
        item = items[_index(items, item_id)]
        item.pop("volume", None)
        item["updatedAt"] = _now()
    _change(work_dir, crs, provenance, change)


COLUMNS = {
    "id": "TEXT", "name": "TEXT", "note": "TEXT",
    "length_m": "DOUBLE", "surface_length_m": "DOUBLE", "ground_length_m": "DOUBLE",
    "area_m2": "DOUBLE", "surface_area_m2": "DOUBLE", "ground_area_m2": "DOUBLE", "perimeter_m": "DOUBLE",
    "surface_height_m": "DOUBLE", "ground_height_m": "DOUBLE",
    "volume_surface": "TEXT", "volume_base": "TEXT", "fill_m3": "DOUBLE", "cut_m3": "DOUBLE", "net_m3": "DOUBLE", "volume_uncertainty_m3": "DOUBLE",
    "positions_from": "TEXT", "created": "TEXT", "changed": "TEXT",
}


def _row(item: dict[str, Any], positions_from: str | None) -> dict[str, Any]:
    """One export row; "surface" is the DSM and "ground" the DTM, as on the map. None where it does not apply or is not known."""
    m = item["measured"]
    of = lambda layer, key: (m.get(layer) or {}).get(key)
    v = item.get("volume") or {}
    base = v.get("base")
    base_text = None if base is None else (base if isinstance(base, str) else f"plane at {base['heightM']} m")
    return {
        "id": item["id"], "name": item["name"], "note": item["note"],
        "length_m": m.get("lengthM"), "surface_length_m": of("dsm", "lengthM"), "ground_length_m": of("dtm", "lengthM"),
        "area_m2": m.get("areaM2"), "surface_area_m2": of("dsm", "areaM2"), "ground_area_m2": of("dtm", "areaM2"), "perimeter_m": m.get("perimeterM"),
        "surface_height_m": of("dsm", "heightM"), "ground_height_m": of("dtm", "heightM"),
        "volume_surface": v.get("surface"), "volume_base": base_text, "fill_m3": v.get("fillM3"), "cut_m3": v.get("cutM3"), "net_m3": v.get("netM3"),
        "volume_uncertainty_m3": v.get("uncertaintyM3"),
        "positions_from": positions_from, "created": item["createdAt"], "changed": item["updatedAt"],
    }


def _outline(item: dict[str, Any]) -> list[list[float]]:
    """Its points; an area's run anticlockwise and end where they began, as GeoJSON asks."""
    points = item["points"]
    if item["type"] != "area":
        return points
    points = points if _signed_area(points) > 0 else points[::-1]
    return points + points[:1]


def _geojson(data: dict[str, Any], crs: CRS) -> bytes:
    """In longitude and latitude, the only system GeoJSON allows (RFC 7946). Nine decimals are a tenth of a millimetre."""
    features = []
    for item in data["items"]:
        xs, ys = zip(*_outline(item))
        lonlat = [[round(lon, 9), round(lat, 9)] for lon, lat in zip(*reproject(crs, GEOGRAPHIC, xs, ys))]
        shape = {"note": ("Point", lonlat[0]), "line": ("LineString", lonlat), "area": ("Polygon", [lonlat])}[item["type"]]
        features.append({"type": "Feature", "id": item["id"], "geometry": dict(zip(("type", "coordinates"), shape)),
                         "properties": {"kind": item["type"], **_row(item, data.get("positionsFrom"))}})
    about = {key: data.get(key) for key in ("project", "savedBy", "positionsFrom", "heightFiles", "crs")}
    return json.dumps({"type": "FeatureCollection", "features": features, "poseye": about}, ensure_ascii=False, allow_nan=False).encode()


def _csv(data: dict[str, Any], crs: CRS) -> bytes:
    epsg = crs.to_epsg()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["kind", *COLUMNS, "crs", "geometry_wkt"])
    for item in data["items"]:
        places = ", ".join(f"{x:.4f} {y:.4f}" for x, y in _outline(item))
        shape = {"note": "POINT ({})", "line": "LINESTRING ({})", "area": "POLYGON (({}))"}[item["type"]].format(places)
        values = [round(v, 4) if isinstance(v, float) else v for v in _row(item, data.get("positionsFrom")).values()]
        writer.writerow([item["type"], *values, f"EPSG:{epsg}" if epsg else crs.to_wkt(), shape])
    return out.getvalue().encode("utf-8-sig")  # without the mark, Excel garbles accents


def _gpkg(data: dict[str, Any], crs: CRS) -> bytes:
    """A GeoPackage 1.3 in the project's own coordinates, one table for each kind: https://www.geopackage.org/spec130/"""
    epsg = crs.to_epsg()
    srs = epsg or 100000
    con = sqlite3.connect(":memory:")
    con.executescript("""
        PRAGMA application_id = 1196444487; PRAGMA user_version = 10300;
        CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY, organization TEXT NOT NULL,
            organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL, description TEXT);
        CREATE TABLE gpkg_contents (table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT UNIQUE, description TEXT DEFAULT '',
            last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE,
            srs_id INTEGER, CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id));
        CREATE TABLE gpkg_geometry_columns (table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL,
            z TINYINT NOT NULL, m TINYINT NOT NULL, CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name), CONSTRAINT uk_gc_table_name UNIQUE (table_name),
            CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
            CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys (srs_id));
    """)
    con.executemany("INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, NULL)", [
        ("Undefined cartesian SRS", -1, "NONE", -1, "undefined"), ("Undefined geographic SRS", 0, "NONE", 0, "undefined"),
        ("WGS 84", 4326, "EPSG", 4326, GEOGRAPHIC.to_wkt()),
        (f"EPSG:{epsg}" if epsg else "Project", srs, "EPSG" if epsg else "NONE", srs, (CRS.from_epsg(epsg) if epsg else crs).to_wkt()),
    ])
    about = "; ".join(f"{key}: {value}" for key, value in (("Project", (data.get("project") or {}).get("name")), ("positions from", data.get("positionsFrom")),
                                                           ("saved by posEye", data.get("savedBy"))) if value)
    for kind, table, shape in (("note", "notes", "POINT"), ("line", "lines", "LINESTRING"), ("area", "areas", "POLYGON")):
        items = [item for item in data["items"] if item["type"] == kind]
        if not items:
            continue
        xs, ys = zip(*(p for item in items for p in item["points"]))
        con.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier, description, min_x, min_y, max_x, max_y, srs_id) VALUES (?, 'features', ?, ?, ?, ?, ?, ?, ?)",
                    (table, table, about, min(xs), min(ys), max(xs), max(ys), srs))
        con.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', ?, ?, 0, 0)", (table, shape, srs))
        con.execute(f"CREATE TABLE {table} (fid INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, geom {shape}, {', '.join(f'{name} {of}' for name, of in COLUMNS.items())})")
        for item in items:
            places = _outline(item)
            counts = {"note": (1,), "line": (2, len(places)), "area": (3, 1, len(places))}[kind]  # well-known binary: the shape's code, then how many follow
            geometry = b"GP" + struct.pack("<BBi", 0, 1, srs) + struct.pack(f"<B{len(counts)}I", 1, *counts) + b"".join(struct.pack("<2d", *p) for p in places)
            con.execute(f"INSERT INTO {table} VALUES (NULL, ?{', ?' * len(COLUMNS)})", (geometry, *_row(item, data.get("positionsFrom")).values()))
    con.commit()
    try:
        return con.serialize()
    finally:
        con.close()


def export(work_dir: Path, crs: CRS, asset: str, statuses: dict[str, str]) -> bytes | None:
    """The saved drawings as one of EXPORTS, with withheld numbers left out. None when there are none."""
    data = withhold_all(read(work_dir, crs), statuses)
    return {"gpkg": _gpkg, "geojson": _geojson, "csv": _csv}[asset.rsplit(".", 1)[1]](data, crs) if data["items"] else None
