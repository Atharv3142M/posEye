"""Site history: two finished projects of one site, compared on their surface heights (DSM).

A pair is refused rather than guessed at when the coordinate systems, units or cell sizes differ, when they hardly overlap, or when
the second surface does not line up with the first on the ground. Heights are only compared cell by cell on one shared grid.
The files are only read. What the numbers mean is described in Docs/MAP_VIEW.md.
"""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from orchestrator import annotations, terrain
from orchestrator.cameras import height_agreement
from orchestrator.geomap import MapUnavailable, project_grid
from orchestrator.jobs import export_files

ALIGN_CELL_M = 0.5  # the line-up is judged on squares this size
SHIFT_CELLS = 2  # the second surface may be moved this many cells each way to find where it lines up best
SHIFT_GAIN = 0.9  # a move must cut the difference to this fraction of its size, or the surfaces are taken to line up as they are
SCALE_TOLERANCE = 0.02  # cell sizes may differ by this much; more means the two are not at the same scale
HEIGHT_CHECK_M = 0.5  # a mean height difference over the overlap this large is reported for checking; heights are never corrected
TILT_CHECK = 0.01  # a slope of the height difference, in metres per metre (1 cm per m), is reported for checking too
MIN_OVERLAP_M2 = 100.0
# Measured on one repeat pair (14 s of Path5, two identical Balanced runs; see tests/fixtures/history): on dry ground 99% of 60 m squares
# stay under this, while at 14 cm about 40% of dry ground would paint as changed. Water and vegetation do much worse; see Docs/MAP_VIEW.md.
THRESHOLD_M = 2.0
SHOW_M = 2.0  # changes of this size or more get the strongest colour in the heatmap
MISSING_MAX = terrain.MISSING_MAX
_FILL, _CUT, _NONE = (178, 24, 43), (33, 102, 172), (255, 255, 255)


class HistoryError(ValueError):
    """Two projects that cannot be compared. The message says why, for the person."""


def _project_crs(work_dir: Path):
    try:
        return project_grid(work_dir)[0]
    except MapUnavailable as exc:
        raise HistoryError(str(exc)) from exc


def _prepare(before: Path, after: Path) -> dict[str, Any]:
    """Checks the pair and returns what the comparison reads. Raises HistoryError when they cannot be compared."""
    crs = _project_crs(before)
    if _project_crs(after) != crs:
        raise HistoryError("The two projects use different coordinate systems, so they cannot be compared.")
    if not math.isclose(crs.linear_units_factor[1], 1.0):
        raise HistoryError("The unit of the heights is not metres in this coordinate system, so they cannot be compared.")
    paths, described = {}, {}
    for name, work_dir in (("before", before), ("after", after)):
        path = export_files(work_dir).get("dsm.tif")
        if path is None:
            raise HistoryError(f"The {name} project has no surface heights (DSM). Make it at Balanced or above.")
        try:
            described[name], _ = terrain._describe(path, crs)
        except MapUnavailable as exc:
            raise HistoryError(f"The {name} project's surface cannot be compared: {exc}") from exc
        paths[name] = path
    b, a = described["before"], described["after"]
    if abs(a["cell"] / b["cell"] - 1) > SCALE_TOLERANCE:
        raise HistoryError(f"The projects have different cell sizes ({b['cell']:.3f} m and {a['cell']:.3f} m), so they are at different scales.")
    box = {"left": max(b["left"], a["left"]), "right": min(b["right"], a["right"]),
           "bottom": max(b["bottom"], a["bottom"]), "top": min(b["top"], a["top"])}
    if (box["right"] - box["left"]) * (box["top"] - box["bottom"]) < MIN_OVERLAP_M2:
        raise HistoryError("The two flights hardly overlap, so there is nothing to compare.")
    return {"crs": crs, "box": box, "before": paths["before"], "after": paths["after"], "cell": max(b["cell"], a["cell"])}


def _cell(box: dict[str, float], cell: float) -> float:
    """The cell size, doubled while the overlap would need more squares than a single read can hold."""
    while (box["right"] - box["left"]) * (box["top"] - box["bottom"]) / cell**2 > terrain.AREA_SQUARES:
        cell *= 2
    return cell


def _grid(path: Path, box: dict[str, float], cell: float) -> np.ndarray:
    """Heights averaged over squares of `cell` metres, from the top left corner of the overlap, NaN where empty."""
    left, top = math.ceil(box["left"] / cell) * cell, math.floor(box["top"] / cell) * cell
    rows, columns = int((top - box["bottom"]) // cell), int((box["right"] - left) // cell)
    return terrain._heights(path, left, top, cell, cell, rows, columns, full=True)[1:-1, 1:-1]


def _line_up(before: np.ndarray, after: np.ndarray, cell: float) -> dict[str, Any]:
    """Where the after surface lies best on the before one, in cells, and whether the heights agree on average and in slope.

    The sideways search takes the difference without its mean, so a height offset does not count as a bad line-up.
    The heights are compared separately: a mean difference or a tilt over the overlap is reported for checking, not corrected.
    Real change on a site can also move the mean, so the result is something to check, not proof of misalignment.
    """
    def differ(dy: int, dx: int) -> float:
        h, w = before.shape
        a = before[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)]
        b = after[max(0, dy):h - max(0, -dy), max(0, dx):w - max(0, -dx)]
        d = (a - b)[np.isfinite(a - b)]
        if d.size < 100:
            return math.inf
        return float(np.sqrt(np.mean((d - d.mean()) ** 2)))

    moves = [(dy, dx) for dy in range(-SHIFT_CELLS, SHIFT_CELLS + 1) for dx in range(-SHIFT_CELLS, SHIFT_CELLS + 1)]
    scores = {move: differ(*move) for move in moves}
    best = min(moves, key=lambda move: (scores[move], move != (0, 0)))
    if not math.isfinite(scores[(0, 0)]):
        raise HistoryError("The two surfaces have too few heights in common to line up.")
    if best != (0, 0) and scores[best] < SHIFT_GAIN * scores[(0, 0)]:
        dy, dx = best
        raise HistoryError(f"The second flight does not line up with the first: it lies {abs(dx) * ALIGN_CELL_M:g} m east or west and "
                           f"{abs(dy) * ALIGN_CELL_M:g} m north or south of it on the ground. Its heights cannot be compared.")
    mask = np.isfinite(before) & np.isfinite(after)
    rows, columns = np.nonzero(mask)
    diff = (after - before)[mask]
    x = (columns - columns.mean()) * cell
    y = -(rows - rows.mean()) * cell
    offset, slope_x, slope_y = _robust_plane(diff, x, y)
    checked = abs(offset) > HEIGHT_CHECK_M or math.hypot(slope_x, slope_y) > TILT_CHECK
    return {"offsetM": [0.0, 0.0], "residualM": scores[(0, 0)], "searchM": SHIFT_CELLS * ALIGN_CELL_M,
            "heightDifferenceM": round(offset, 3), "tiltMPerM": [round(slope_x, 4), round(slope_y, 4)],
            "heightCheck": "check" if checked else "ok"}


def _robust_plane(diff: np.ndarray, x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """The offset and the slopes of a plane fitted to the difference where the ground is unchanged.

    Points that differ from the plane by more than three robust standard deviations are left out and the plane is fitted again,
    so an excavation or a stockpile on otherwise level ground does not move the fit. Returns offset (m), slope x and slope y (m per m).
    """
    design = np.column_stack([np.ones_like(x), x, y])
    keep = np.ones(diff.size, dtype=bool)
    coef = np.zeros(3)
    for _ in range(6):
        coef = np.linalg.lstsq(design[keep], diff[keep], rcond=None)[0]
        residual = diff - design @ coef
        spread = max(1.4826 * float(np.median(np.abs(residual[keep]))), 0.02)  # 2 cm floor: smooth ground is not a perfect plane
        keep = np.abs(residual) <= 3 * spread
    return float(coef[0]), float(coef[1]), float(coef[2])


def _difference(before: Path, after: Path, threshold: float) -> tuple[dict[str, Any], np.ndarray, np.ndarray, float, dict[str, Any]]:
    """The checked pair, the change after minus before on the overlap (zero where smaller than THRESHOLD_M), where both are known, the square size, and the line-up."""
    pair = _prepare(before, after)
    align_cell = _cell(pair["box"], ALIGN_CELL_M)
    alignment = _line_up(_grid(pair["before"], pair["box"], align_cell), _grid(pair["after"], pair["box"], align_cell), align_cell)
    cell = _cell(pair["box"], max(terrain.SMOOTH_M, pair["cell"]))
    z_before, z_after = _grid(pair["before"], pair["box"], cell), _grid(pair["after"], pair["box"], cell)
    known = np.isfinite(z_before) & np.isfinite(z_after)
    change = np.where(known, z_after - z_before, 0.0)
    change[np.abs(change) < threshold] = 0.0
    return pair, change, known, cell, alignment


def compare(before: Path, after: Path, threshold: float = THRESHOLD_M, show_unchecked: bool = False) -> dict[str, Any]:
    """The change from the earlier to the later project on the whole overlap, and the volume of each area saved in the earlier one.

    Raises HistoryError for a pair that cannot be compared.
    """
    pair, change, known, cell, alignment = _difference(before, after, threshold)
    square = cell**2
    missing = float(1 - known.mean())
    fill = float(np.clip(change, 0, None).sum() * square)
    cut = float(np.clip(-change, 0, None).sum() * square)
    overlap = float(known.size * square)
    counted = missing <= MISSING_MAX
    # Volumes and the change map assume the two surfaces share one height system and no tilt. Where they do not, they are withheld
    # unless the user asks to see them; then the caution stays with the numbers and with any export.
    notes = []
    if alignment["heightCheck"] != "ok":
        notes.append(
            f"The heights of the two projects differ by {alignment['heightDifferenceM']:.2f} m on average and "
            f"{math.hypot(*alignment['tiltMPerM']) * 1000:.0f} mm per m of slope over ground that looks unchanged. "
            "Check the two projects before trusting a volume or a change map. Real change on a site can also move the average.")
    # A camera path that disagrees with GPS in height is a fault of its project, so either project's warning counts.
    notes.extend(a["message"] for a in (height_agreement(before), height_agreement(after)) if a and a["status"] == "warn")
    heights_agree = not notes
    caution = " ".join(notes) if notes else None
    if not counted:
        reason = f"{missing * 100:.0f}% of the overlap has no heights in one of the two projects, so a volume there is not known."
    else:
        reason = None if heights_agree or show_unchecked else caution
    shown = counted and (heights_agree or show_unchecked)
    result = {
        "crs": pair["crs"].to_epsg(), "cellM": cell, "alignment": alignment, "overlapM2": overlap, "missing": missing,
        "overlap": pair["box"],
        "change": {"thresholdM": threshold, "fillM3": fill if shown else None, "cutM3": cut if shown else None,
                   "netM3": fill - cut if shown else None,
                   "withheldReason": None if shown else reason, "caution": caution if shown else None},
        "areas": [],
    }
    crs = pair["crs"]
    for item in annotations.read(before, crs)["items"]:
        if item["type"] != "area":
            continue
        points = [tuple(p) for p in item["points"]]
        flat = annotations._outline_area(crs, points)
        volume = terrain.surface_volume(pair["after"], pair["before"], points, flat)
        if not shown:
            volume = {**volume, **{k: None for k in ("fillM3", "cutM3", "netM3") if k in volume}}
        result["areas"].append({"id": item["id"], "name": item["name"], **volume})
    return result


def heatmap(before: Path, after: Path, threshold: float = THRESHOLD_M) -> bytes:
    """A PNG of the change over the overlap, red where the surface rose and blue where it fell, clear where it did not change."""
    _, change, known, _, _ = _difference(before, after, threshold)
    t = np.clip(change / SHOW_M, -1, 1)[..., None]
    end = np.where(t >= 0, _FILL, _CUT).astype(float)
    rgb = np.array(_NONE, float) + (end - np.array(_NONE, float)) * np.abs(t)
    pixels = np.zeros((*change.shape, 4), np.uint8)
    shown = known & (change != 0)
    pixels[..., :3] = np.round(rgb).astype(np.uint8)
    pixels[..., 3] = np.where(shown, 255, 0)
    out = io.BytesIO()
    Image.fromarray(pixels, "RGBA").save(out, "PNG")
    return out.getvalue()
