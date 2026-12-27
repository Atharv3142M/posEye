"""Heights on the 2D map: the engine's DSM and DTM as coloured, shaded tiles, and their exact values at one place.

The files are only read. What each of them means is described in Docs/MAP_VIEW.md.
"""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT

from orchestrator.geomap import DRIVER, TILE, MapUnavailable

LAYERS = ("dsm", "dtm")
# Viridis, low to high. Its hue changes with height as well as its brightness, so shading is not mistaken for height.
COLORS = ("#440154", "#472d7b", "#3b528b", "#2c728e", "#21918c", "#28ae80", "#5ec962", "#addc30", "#fde725")
_RGB = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in COLORS], float)
_SUN = math.radians(45)  # light from the north-west, 45 degrees up, as gdaldem and QGIS do by default


def _file(work_dir: Path, layer: str) -> Path | None:
    from orchestrator.jobs import export_files

    return export_files(work_dir).get(f"{layer}.tif")


def _describe(path: Path, crs: CRS) -> tuple[dict[str, Any], np.ndarray]:
    """Its cells, and a sample of its heights. Raises MapUnavailable where a height or its place would be a guess."""
    try:
        with rasterio.open(path, driver=DRIVER) as src:
            t = src.transform
            if not src.crs or t.is_identity:
                raise MapUnavailable("The file has no position.")
            if src.crs != crs:
                raise MapUnavailable("The file uses another coordinate system than the project.")
            if t.b or t.d or t.a <= 0 or t.e >= 0:
                raise MapUnavailable("The file is rotated.")
            if src.count != 1 or not src.dtypes[0].startswith("float"):
                raise MapUnavailable("The file does not hold heights.")
            if src.nodata is None:
                raise MapUnavailable("The file does not say which cells are empty.")
            shrink = max(1.0, max(src.shape) / 1024)
            shape = (max(1, round(src.height / shrink)), max(1, round(src.width / shrink)))
            sample = np.ma.masked_invalid(src.read(1, masked=True, out_shape=shape)).compressed()
            if not sample.size:
                raise MapUnavailable("The file has no heights in it.")
            left, bottom, right, top = src.bounds
            return {"cell": max(t.a, -t.e), "left": left, "bottom": bottom, "right": right, "top": top}, sample
    except RasterioError as exc:
        raise MapUnavailable("The file could not be read.") from exc


def describe_heights(work_dir: Path, crs: CRS, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Which height layers the map can draw, and the one colour range they share, so that colours compare between them."""
    layers: dict[str, Any] = dict.fromkeys(LAYERS)
    problems: dict[str, str] = {}
    samples = []
    for layer in LAYERS:
        path = _file(work_dir, layer)
        if path is None:
            continue
        try:
            if not math.isclose(crs.linear_units_factor[1], 1.0):  # ODM itself only writes UTM
                raise MapUnavailable("The unit of the heights is not known in this coordinate system.")
            layers[layer], sample = _describe(path, crs)
            samples.append(sample)
        except MapUnavailable as exc:
            problems[layer] = str(exc)
    # A few stray points far above or below must not squeeze all the ground into one colour.
    low, high = (float(v) for v in np.percentile(np.concatenate(samples), (2, 98))) if samples else (0.0, 0.0)
    references = ((((manifest or {}).get("inputs") or {}).get("telemetry")) or {}).get("altitudeReferences")
    return {
        **layers, "problems": problems, "colors": COLORS,
        "low": round(low, 2), "high": round(max(high, low + 0.1), 2),
        # Whether the drone recorded real altitudes. None when the project does not say.
        "droneAltitude": bool(references.get("absolute")) if references else None,
    }


def _shade(z: np.ndarray, pixel_x: float, pixel_y: float) -> np.ndarray:
    """Brightness from 0 to 1 by Horn's method. `z` has one more cell on every side, NaN where empty."""
    centre = z[1:-1, 1:-1]
    # An empty neighbour counts as level ground; otherwise every gap would get a rim.
    near = {(r, c): np.where(np.isnan(n := z[1 + r:z.shape[0] - 1 + r, 1 + c:z.shape[1] - 1 + c]), centre, n) for r in (-1, 0, 1) for c in (-1, 0, 1)}
    east = (near[-1, 1] + 2 * near[0, 1] + near[1, 1] - near[-1, -1] - 2 * near[0, -1] - near[1, -1]) / (8 * pixel_x)
    north = (near[-1, -1] + 2 * near[-1, 0] + near[-1, 1] - near[1, -1] - 2 * near[1, 0] - near[1, 1]) / (8 * pixel_y)
    facing = (east - north) * math.sqrt(0.5)  # how much the ground drops towards the north-west
    return np.clip((math.sin(_SUN) + math.cos(_SUN) * facing) / np.sqrt(1 + east**2 + north**2), 0, 1)


def _heights(path: Path, left: float, top: float, pixel_x: float, pixel_y: float) -> np.ndarray:
    """One tile of heights with a margin of one pixel, NaN where empty."""
    side = TILE + 2
    with rasterio.open(path, driver=DRIVER) as src:
        finest = min(pixel_x / src.transform.a, pixel_y / -src.transform.e)
        # Smaller copies inside the file keep a zoomed-out tile from reading all of it. Half a step finer, then averaged.
        smaller = [i for i, factor in enumerate(src.overviews(1)) if factor <= finest / 2]
    with rasterio.open(path, driver=DRIVER, **({"overview_level": smaller[-1]} if smaller else {})) as src:
        with WarpedVRT(src, transform=from_origin(left - pixel_x, top + pixel_y, pixel_x, pixel_y), width=side, height=side,
                       resampling=Resampling.average if finest > 0.9 else Resampling.bilinear) as view:
            z = view.read(1, masked=True).astype(float).filled(np.nan)
    return np.where(np.isfinite(z), z, np.nan)


def height_tile(work_dir: Path, layer: str, *, left: float, top: float, width: float, height: float, low: float, high: float, shaded: bool) -> bytes | None:
    """A PNG of the heights in one rectangle of the project's CRS, clear where there are none. None without such a file.

    With shading, level ground keeps exactly the colour it has in the legend.
    """
    path = _file(work_dir, layer) if layer in LAYERS else None
    if path is None:
        return None
    pixel_x, pixel_y = width / TILE, height / TILE
    z = _heights(path, left, top, pixel_x, pixel_y)
    inner = z[1:-1, 1:-1]
    known = ~np.isnan(inner)
    at = np.clip((np.where(known, inner, low) - low) / (high - low), 0, 1) * (len(COLORS) - 1)
    color = np.stack([np.interp(at, range(len(COLORS)), _RGB[:, band]) for band in range(3)], axis=-1)
    if shaded:
        light = (_shade(z, pixel_x, pixel_y) / math.sin(_SUN))[..., None]
        color = np.where(light < 1, color * light, color + (255 - color) * (light - 1))
    pixels = np.zeros((TILE, TILE, 4), np.uint8)
    pixels[known, :3] = np.round(color[known])
    pixels[known, 3] = 255
    out = io.BytesIO()
    Image.fromarray(pixels, "RGBA").save(out, "PNG", compress_level=1)
    return out.getvalue()


def heights_at(work_dir: Path, x: float, y: float) -> dict[str, float | None]:
    """What each file holds in the cell at this place, unchanged. None where it is empty or there is no file."""
    found: dict[str, float | None] = dict.fromkeys(LAYERS)
    for layer in LAYERS:
        path = _file(work_dir, layer)
        if path is None:
            continue
        with rasterio.open(path, driver=DRIVER) as src:
            row, column = src.index(x, y)
            if 0 <= row < src.height and 0 <= column < src.width:
                value = src.read(1, masked=True, window=((row, row + 1), (column, column + 1)))[0, 0]
                if value is not np.ma.masked and math.isfinite(value):
                    found[layer] = float(value)
    return found
