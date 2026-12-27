"""Heights on the 2D map: the engine's DSM and DTM as tiles of height, slope or contour lines, and their exact values at places.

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
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT

from orchestrator.geomap import DRIVER, TILE, MapUnavailable

LAYERS = ("dsm", "dtm")
STYLES = ("height", "shaded", "slope", "contours")
# Viridis, low to high. Its hue changes with height as well as its brightness, so shading is not mistaken for height.
COLORS = ("#440154", "#472d7b", "#3b528b", "#2c728e", "#21918c", "#28ae80", "#5ec962", "#addc30", "#fde725")
# Slope: light is level, dark is steep. One hue, so it is not mistaken for heights.
SLOPE_COLORS = ("#fff5eb", "#fdd0a2", "#fd8d3c", "#d94801", "#7f2704")
SLOPE_TOP = 45  # degrees that get the last colour
SMOOTH_M = 1.0  # slope and contours of single 5 cm cells would show the noise of the engine, not the ground
PROFILE_POINTS = 4000
AREA_SQUARES = 10**6  # an area's surface is measured on at most this many squares
MISSING_MAX = 0.01  # with more of it empty, a length or area over the heights is not known
VOLUME_TOLERANCE_M = 0.05  # a height difference this small is the engine's noise, one 5 cm cell of the DSM
VERTICAL_ERROR_M = 0.14  # ASSUMED, not measured: a shared offset of every height in one direction. Set to the measured spread of single cells on flat ground (5 to 95 percent, +-14 cm), a stand-in until a survey gives the real offset
FULL_CELLS = 2500**2  # about 0.2 s and 60 MB for one tile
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
        **layers, "problems": problems, "colors": COLORS, "slopeColors": SLOPE_COLORS, "slopeTop": SLOPE_TOP, "smoothM": SMOOTH_M,
        "low": round(low, 2), "high": round(max(high, low + 0.1), 2),
        # Whether the drone recorded real altitudes. None when the project does not say.
        "droneAltitude": bool(references.get("absolute")) if references else None,
    }


def _heights(path: Path, left: float, top: float, pixel_x: float, pixel_y: float, rows: int = TILE, columns: int = TILE, *, full: bool = False) -> np.ndarray:
    """Heights averaged over each pixel, with a margin of one pixel, NaN where empty. `full` takes every cell while there are not too many."""
    with rasterio.open(path, driver=DRIVER) as src:
        finest = min(pixel_x / src.transform.a, pixel_y / -src.transform.e)
        # Smaller copies inside the file keep a zoomed-out tile from reading all of it. Half a step finer, then averaged.
        # They hold single cells, not averages, which slopes are sensitive to.
        smaller = [i for i, factor in enumerate(src.overviews(1)) if factor <= finest / 2]
        if full:
            smaller = [i for i in smaller if rows * columns * (finest / src.overviews(1)[i]) ** 2 * 4 > FULL_CELLS]
    with rasterio.open(path, driver=DRIVER, **({"overview_level": smaller[-1]} if smaller else {})) as src:
        with WarpedVRT(src, transform=from_origin(left - pixel_x, top + pixel_y, pixel_x, pixel_y), width=columns + 2, height=rows + 2,
                       resampling=Resampling.average if finest > 0.9 else Resampling.bilinear) as view:
            z = view.read(1, masked=True).astype(float).filled(np.nan)
    return np.where(np.isfinite(z), z, np.nan)


def _gradient(z: np.ndarray, pixel_x: float, pixel_y: float, *, gaps_level: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Rise per metre to the east and to the north by Horn's method. `z` has one more cell on every side, NaN where empty."""
    def near(row: int, column: int) -> np.ndarray:
        beside = z[1 + row:z.shape[0] - 1 + row, 1 + column:z.shape[1] - 1 + column]
        return np.where(np.isnan(beside), z[1:-1, 1:-1], beside) if gaps_level else beside

    east = (near(-1, 1) + 2 * near(0, 1) + near(1, 1) - near(-1, -1) - 2 * near(0, -1) - near(1, -1)) / (8 * pixel_x)
    north = (near(-1, -1) + 2 * near(-1, 0) + near(-1, 1) - near(1, -1) - 2 * near(1, 0) - near(1, 1)) / (8 * pixel_y)
    return east, north


def _shade(z: np.ndarray, pixel_x: float, pixel_y: float) -> np.ndarray:
    """Brightness from 0 to 1."""
    east, north = _gradient(z, pixel_x, pixel_y, gaps_level=True)  # otherwise every gap would get a rim
    facing = (east - north) * math.sqrt(0.5)  # how much the ground drops towards the north-west
    return np.clip((math.sin(_SUN) + math.cos(_SUN) * facing) / np.sqrt(1 + east**2 + north**2), 0, 1)


def _smooth_cell(path: Path) -> float:
    with rasterio.open(path, driver=DRIVER) as src:
        return max(SMOOTH_M, src.transform.a, -src.transform.e)


def _squares(path: Path, xs: np.ndarray, ys: np.ndarray, cell: float) -> tuple[np.ndarray, float, float]:
    """Averaged heights in squares of `cell` metres around these places, with a margin, and the squares' top left corner.

    The squares lie at multiples of `cell`, so every tile and every read-out sees the same ones.
    """
    left, top = math.floor(xs.min() / cell) * cell, math.ceil(ys.max() / cell) * cell
    rows, columns = int((top - ys.min()) // cell) + 1, int((xs.max() - left) // cell) + 1
    return _heights(path, left, top, cell, cell, rows, columns, full=True), left, top


def _slope(path: Path, xs: np.ndarray, ys: np.ndarray, cell: float) -> np.ndarray:
    """Degrees at every crossing of `ys` and `xs`. NaN where a neighbouring square is empty."""
    z, left, top = _squares(path, xs, ys, cell)
    degrees = np.degrees(np.arctan(np.hypot(*_gradient(z, cell, cell))))
    return degrees[np.ix_(((top - ys) // cell).astype(int), ((xs - left) // cell).astype(int))]


def _contour_heights(path: Path, xs: np.ndarray, ys: np.ndarray, cell: float) -> np.ndarray:
    """Heights between the middles of the squares, so that lines run smoothly when zoomed in."""
    z, left, top = _squares(path, np.array([xs[0] - cell, xs[-1] + cell]), np.array([ys[0] + cell, ys[-1] - cell]), cell)
    # The margin is one more square, whose middle lies half a cell outside.
    column, row = (xs - left) / cell + 0.5, (top - ys) / cell + 0.5
    c, r = np.floor(column).astype(int), np.floor(row).astype(int)
    fc, fr = column - c, (row - r)[:, None]
    upper = z[np.ix_(r, c)] * (1 - fc) + z[np.ix_(r, c + 1)] * fc
    lower = z[np.ix_(r + 1, c)] * (1 - fc) + z[np.ix_(r + 1, c + 1)] * fc
    return upper * (1 - fr) + lower * fr


def _paint(values: np.ndarray, low: float, high: float, colors: tuple[str, ...]) -> np.ndarray:
    stops = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in colors], float)
    at = np.clip((np.nan_to_num(values, nan=low) - low) / (high - low), 0, 1) * (len(colors) - 1)
    return np.stack([np.interp(at, range(len(colors)), stops[:, band]) for band in range(3)], axis=-1)


def _contours(z: np.ndarray, interval: float) -> np.ndarray:
    """Dark lines with a light edge at every multiple of `interval`, every fifth one thicker. `z` has a margin of one pixel."""
    inner = z[1:-1, 1:-1]
    steep = np.hypot(z[1:-1, 2:] - z[1:-1, :-2], z[2:, 1:-1] - z[:-2, 1:-1]) / 2  # metres per pixel
    pixels = np.zeros((*inner.shape, 4), float)
    with np.errstate(divide="ignore", invalid="ignore"):
        nearest = np.round(inner / interval)
        away = np.where(steep > 0, np.abs(inner - nearest * interval) / steep, np.inf)  # in pixels; level ground has no line
        half = np.where(nearest % 5 == 0, 1.3, 0.6)
        dark, edge = (np.nan_to_num(np.clip(half + more - away, 0, 1)) for more in (0.5, 1.5))
    pixels[..., :3] = 255 * (1 - dark)[..., None]
    pixels[..., 3] = 255 * np.maximum(dark, 0.45 * edge)
    return np.round(pixels).astype(np.uint8)


def height_tile(work_dir: Path, layer: str, style: str, *, left: float, top: float, width: float, height: float,
                low: float, high: float, interval: float) -> bytes | None:
    """A PNG of one rectangle of the project's CRS, clear where there are no heights. None without such a file.

    With shading, level ground keeps exactly the colour it has in the legend.
    """
    path = _file(work_dir, layer) if layer in LAYERS and style in STYLES else None
    if path is None:
        return None
    pixel_x, pixel_y = width / TILE, height / TILE
    cell = _smooth_cell(path)
    if style == "contours":
        xs, ys = left + (np.arange(-1, TILE + 1) + 0.5) * pixel_x, top - (np.arange(-1, TILE + 1) + 0.5) * pixel_y
        pixels = _contours(_heights(path, left, top, pixel_x, pixel_y) if min(pixel_x, pixel_y) >= cell else _contour_heights(path, xs, ys, cell), interval)
    else:
        if style == "slope":
            while max(pixel_x, pixel_y) > 4 * cell:  # far out, larger squares; they would be smaller than a quarter of a pixel
                cell *= 2
            parts = math.ceil(max(pixel_x, pixel_y) / cell)
            inside = (np.arange(TILE * parts) + 0.5) / parts
            fine = _slope(path, left + inside * pixel_x, top - inside * pixel_y, cell).reshape(TILE, parts, TILE, parts)
            known = ~np.isnan(fine).all(axis=(1, 3))
            values = np.nansum(fine, axis=(1, 3)) / np.maximum(1, (~np.isnan(fine)).sum(axis=(1, 3)))
            color = _paint(values, 0, SLOPE_TOP, SLOPE_COLORS)
        else:
            z = _heights(path, left, top, pixel_x, pixel_y)
            known = ~np.isnan(z[1:-1, 1:-1])
            color = _paint(z[1:-1, 1:-1], low, high, COLORS)
            if style == "shaded":
                light = np.nan_to_num(_shade(z, pixel_x, pixel_y) / math.sin(_SUN))[..., None]
                color = np.where(light < 1, color * light, color + (255 - color) * (light - 1))
        pixels = np.zeros((TILE, TILE, 4), np.uint8)
        pixels[known, :3] = np.round(color[known])
        pixels[known, 3] = 255
    out = io.BytesIO()
    Image.fromarray(pixels, "RGBA").save(out, "PNG", compress_level=1)
    return out.getvalue()


def stored_heights(path: Path, places: list[tuple[float, float]]) -> list[float | None]:
    """The heights in the cells at these places, unchanged. None where empty or outside."""
    with rasterio.open(path, driver=DRIVER) as src:
        return [None if value[0] is np.ma.masked or not math.isfinite(value[0]) else float(value[0]) for value in src.sample(places, masked=True)]


def heights_at(work_dir: Path, x: float, y: float) -> dict[str, dict[str, float | None] | None]:
    """The stored height at a place and the slope of the square metre around it. None without such a file."""
    found: dict[str, dict[str, float | None] | None] = dict.fromkeys(LAYERS)
    for layer in LAYERS:
        if path := _file(work_dir, layer):
            slope = float(_slope(path, np.array([x]), np.array([y]), _smooth_cell(path))[0, 0])
            found[layer] = {"height": stored_heights(path, [(x, y)])[0], "slopeDeg": None if math.isnan(slope) else slope}
    return found


def height_files(work_dir: Path, crs: CRS) -> dict[str, Path]:
    """The height files that can be measured on: those the map can show."""
    shown = describe_heights(work_dir, crs)
    return {layer: _file(work_dir, layer) for layer in LAYERS if shown[layer]}


def line_heights(files: dict[str, Path], points: list[tuple[float, float]]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """How long a line on the map is along each of the files, and the stored heights under it, one per cell unless it is very long."""
    if not files:
        return dict.fromkeys(LAYERS), None
    legs = [(a, b, math.dist(a, b)) for a, b in zip(points, points[1:])]
    length = sum(leg for *_, leg in legs)
    cell = SMOOTH_M
    for path in files.values():
        with rasterio.open(path, driver=DRIVER) as src:
            cell = min(cell, src.transform.a, -src.transform.e)
    step = max(cell, length / PROFILE_POINTS)
    distance, places, starts = [0.0], [points[0]], [0]
    for a, b, leg in legs:
        steps = max(3, math.ceil(leg / step - 1e-9))
        distance += [distance[starts[-1]] + leg * i / steps for i in range(1, steps + 1)]
        places += [tuple(p + (q - p) * i / steps for p, q in zip(a, b)) for i in range(1, steps + 1)]
        starts.append(len(places) - 1)
    heights = {layer: stored_heights(files[layer], places) if layer in files else None for layer in LAYERS}
    along = {layer: z and _length_along(np.array(distance), np.array(z, float), starts) for layer, z in heights.items()}
    return along, {"length": length, "distance": distance, **heights}


def _length_along(distance: np.ndarray, z: np.ndarray, starts: list[int]) -> dict[str, float | None]:
    """Length over the heights, from their averages along each metre; from cell to cell, the engine's noise would lengthen every line."""
    total, unknown = 0.0, 0.0
    for first, last in zip(starts, starts[1:]):
        at, height = distance[first:last + 1], z[first:last + 1]
        leg = at[-1] - at[0]
        parts = max(2, min(int(leg / SMOOTH_M), len(at) // 2))
        known = [(d[ok].mean(), h[ok].mean()) for d, h in zip(np.array_split(at, parts), np.array_split(height, parts)) if (ok := ~np.isnan(h)).any()]
        unknown += leg * np.isnan(height).mean()
        if len(known) < 2:
            unknown = distance[-1]
            break
        # The averages lie inside the leg, so its two half metres at the ends take the slope of the rest.
        steps = np.diff(known, axis=0)
        total += leg * np.hypot(steps[:, 0], steps[:, 1]).sum() / steps[:, 0].sum()
    missing = float(unknown / distance[-1])
    return {"lengthM": float(total) if missing <= MISSING_MAX else None, "missing": missing}


def _share(points: list[tuple[float, float]], shape: tuple[int, int], left: float, top: float, cell: float) -> np.ndarray:
    """The part of each square of `shape`, from the top left corner, that lies inside the outline."""
    parts = min(32, max(4, int(math.sqrt(4 * AREA_SQUARES / (shape[0] * shape[1])))))  # how finely the outline cuts the squares at its edge
    fine = (shape[0] * parts, shape[1] * parts)
    inside = rasterize([{"type": "Polygon", "coordinates": [[*points, points[0]]]}], out_shape=fine, transform=from_origin(left, top, cell / parts, cell / parts), dtype="uint8")
    return inside.reshape(shape[0], parts, shape[1], parts).mean(axis=(1, 3))


def surface_area(path: Path, points: list[tuple[float, float]], flat: float) -> dict[str, float | None]:
    """Area over the heights inside an outline that covers `flat` square metres on the map: each square metre counts by its slope."""
    xs, ys = (np.array([min(v), max(v)]) for v in zip(*points))
    cell = _smooth_cell(path)
    while np.ptp(xs) * np.ptp(ys) / cell**2 > AREA_SQUARES:
        cell *= 2
    z, left, top = _squares(path, xs, ys, cell)
    east, north = _gradient(z, cell, cell)
    steeper = np.sqrt(1 + east**2 + north**2)
    share = _share(points, steeper.shape, left, top, cell)
    known = ~np.isnan(steeper)
    if not share[known].sum():
        return {"areaM2": None, "missing": 1.0}
    missing = float(1 - share[known].sum() / share.sum())
    return {"areaM2": float(flat * (steeper * share)[known].sum() / share[known].sum()) if missing <= MISSING_MAX else None, "missing": missing}


def surface_volume(surface: Path, base: Path | float, points: list[tuple[float, float]], flat: float) -> dict[str, float | None]:
    """Volume between the surface and a base inside an outline that covers `flat` square metres on the map.

    `base` is a file of heights or one height for a level plane. Fill is where the surface is above the base, cut where it is below.
    Both are read on the same squares, so they line up whatever their own cells are. Each square counts by its flat area, not its slope.
    Height differences under VOLUME_TOLERANCE_M are the engine's noise and count as nothing.
    """
    xs, ys = (np.array([min(v), max(v)]) for v in zip(*points))
    paths = [surface] if isinstance(base, float) else [surface, base]
    cell = max(_smooth_cell(path) for path in paths)
    while np.ptp(xs) * np.ptp(ys) / cell**2 > AREA_SQUARES:
        cell *= 2
    z, left, top = _squares(surface, xs, ys, cell)
    floor = np.full_like(z, base) if isinstance(base, float) else _squares(base, xs, ys, cell)[0]
    inner = (slice(1, -1), slice(1, -1))  # the margin only feeds the averages at the edges
    top_z, low_z = z[inner], floor[inner]
    share = _share(points, top_z.shape, left, top, cell)
    known = ~np.isnan(top_z) & ~np.isnan(low_z)
    if not share[known].sum():
        return {"fillM3": None, "cutM3": None, "netM3": None, "areaM2": None, "missing": 1.0, "toleranceM3": None, "uncertaintyM3": None, "squareM": cell}
    missing = float(1 - share[known].sum() / share.sum())
    difference = np.where(known, top_z - low_z, 0.0)
    difference[np.abs(difference) < VOLUME_TOLERANCE_M] = 0.0
    counted = np.where(known, share, 0.0)
    fill = float((np.clip(difference, 0, None) * counted).sum() * cell**2)
    cut = float((np.clip(-difference, 0, None) * counted).sum() * cell**2)
    area = flat * counted.sum() / share.sum()
    if missing > MISSING_MAX:
        return {"fillM3": None, "cutM3": None, "netM3": None, "areaM2": None, "missing": missing, "toleranceM3": None, "uncertaintyM3": None, "squareM": cell}
    # Every square inside could hide up to the tolerance, in either direction.
    return {"fillM3": fill, "cutM3": cut, "netM3": fill - cut, "areaM2": float(area), "missing": missing, "toleranceM3": float(VOLUME_TOLERANCE_M * area),
            "uncertaintyM3": float(VERTICAL_ERROR_M * area), "squareM": cell}
