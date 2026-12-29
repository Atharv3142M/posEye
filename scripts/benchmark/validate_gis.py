"""Check GIS artifacts: CRS present, unit stated and metric where the CRS is projected, finite bounds.

    python validate_gis.py <file> [<file> ...] [--json] [--cog]

Rasters are read with rasterio, which bundles GDAL. GeoJSON is checked against RFC 7946
(WGS84 longitude and latitude). Exit status 0 when every file passes, 1 otherwise.
--cog also requires tiling and at least one overview.
"""
import argparse
import json
import math
import sys
from pathlib import Path

METRE_NAMES = {"metre", "meter", "m"}


def check_raster(path: Path, cog: bool = False) -> dict:
    import rasterio  # bundles GDAL; imported here so the vector checks need no GDAL

    problems = []
    with rasterio.open(path) as ds:
        crs = ds.crs
        if crs is None:
            problems.append("no CRS")
            epsg, units, projected = None, None, False
        else:
            epsg = crs.to_epsg()
            projected = crs.is_projected
            units = crs.linear_units if projected else "degree"
            if projected and (units or "").lower() not in METRE_NAMES:
                problems.append(f"projected CRS with unit {units!r}, expected metres")
        b = ds.bounds
        values = [b.left, b.bottom, b.right, b.top]
        if not all(math.isfinite(v) for v in values):
            problems.append("bounds are not finite")
        elif b.right <= b.left or b.top <= b.bottom:
            problems.append("bounds are empty")
        if not crs is None and not projected:
            if not (-180 <= b.left <= 180 and -180 <= b.right <= 180 and -90 <= b.bottom <= 90 and -90 <= b.top <= 90):
                problems.append("geographic CRS with coordinates outside lon/lat range")
        tr = ds.transform
        if tr.a == 0 or tr.e == 0:
            problems.append("degenerate pixel size")
        if cog:
            if not ds.profile.get("tiled"):
                problems.append("not tiled (COG needs tiles)")
            if not ds.overviews(1):
                problems.append("no overviews (COG needs them)")
        report = {"file": path.name, "kind": "raster", "driver": ds.driver, "epsg": epsg,
                  "units": units, "projected": projected, "width": ds.width, "height": ds.height,
                  "bounds": [b.left, b.bottom, b.right, b.top], "dtype": ds.dtypes[0], "bands": ds.count}
    report["problems"] = problems
    report["valid"] = not problems
    return report


def check_geojson(path: Path) -> dict:
    problems = []
    data = json.loads(path.read_text(encoding="utf-8"))
    features = data.get("features") if data.get("type") == "FeatureCollection" else None
    if features is None:
        problems.append("not a FeatureCollection")
        features = []
    lo, hi = [180.0, 90.0], [-180.0, -90.0]
    for f in features:
        for x, y in _coords(f.get("geometry")):
            if not (-180 <= x <= 180 and -90 <= y <= 90):
                problems.append(f"coordinate {x},{y} outside WGS84 lon/lat (RFC 7946)")
                break
            lo, hi = [min(lo[0], x), min(lo[1], y)], [max(hi[0], x), max(hi[1], y)]
    problems = problems[:10]
    return {"file": path.name, "kind": "vector", "driver": "GeoJSON", "epsg": 4326, "units": "degree",
            "features": len(features), "bounds": lo + hi if features else None,
            "problems": problems, "valid": not problems}


def _coords(geom):
    if not geom:
        return []
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "Point":
        return [tuple(c[:2])]
    if t in ("MultiPoint", "LineString"):
        return [tuple(p[:2]) for p in c]
    if t in ("Polygon", "MultiLineString"):
        return [tuple(p[:2]) for ring in c for p in ring]
    if t == "MultiPolygon":
        return [tuple(p[:2]) for poly in c for ring in poly for p in ring]
    return []


def report(path: Path, cog: bool = False) -> dict:
    if path.suffix.lower() in (".tif", ".tiff"):
        return check_raster(path, cog=cog)
    if path.suffix.lower() in (".geojson", ".json"):
        return check_geojson(path)
    return {"file": path.name, "kind": "unknown", "problems": [f"no checker for {path.suffix}"], "valid": False}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--cog", action="store_true")
    a = ap.parse_args(argv)
    reports = [report(p, cog=a.cog) for p in a.files]
    if a.json:
        print(json.dumps(reports, indent=1))
    else:
        for r in reports:
            state = "ok" if r["valid"] else "FAIL: " + "; ".join(r["problems"])
            print(f"{r['file']}: {state}")
    return 0 if all(r["valid"] for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
