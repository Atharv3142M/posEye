"""Site history: two finished projects of one site, compared on their surface heights (DSM).

A pair is refused rather than guessed at when the coordinate systems, units or cell sizes differ, when they hardly overlap, or when
the second surface does not line up with the first on the ground. Heights are only compared cell by cell on one shared grid.
Every cell is one of four classes: unknown (no height in one project), indeterminate (a change under the threshold, which may be
engine noise), raised or lowered by at least the threshold. Only raised and lowered cells count as change. Volumes, cut and fill
and the change GeoTIFF are withheld while a check fails. The files are only read. What the numbers mean is described in Docs/MAP_VIEW.md.
"""
from __future__ import annotations

import json
import hashlib
import io
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from orchestrator import annotations, terrain
from orchestrator.cameras import height_agreement
from orchestrator.geomap import MapUnavailable, project_grid
from orchestrator.jobs import export_files

SCHEMA = "poseye.site-comparison"
SCHEMA_VERSION = 1
ALIGN_CELL_M = 0.5  # the line-up is judged on squares this size
SHIFT_CELLS = 2  # the second surface may be moved this many cells each way to find where it lines up best
LINE_UP_FLOOR_M = 0.02  # a residual this small is no evidence of a bad line-up: the surfaces agree up to the floats and the engine's smoothing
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
CLASS_UNKNOWN, CLASS_INDETERMINATE, CLASS_RAISED, CLASS_LOWERED, CLASS_NOT_MEASURED = 0, 1, 2, 3, 4
# A height error of the same size as the horizontal error of a line-up moves a point up a slope by slope x that error.
# The threshold therefore grows with the slope, by the line-up's own cell size, plus the spread of single cells measured on flat
# ground of the repeat pair (see Docs/MAP_VIEW.md). Nothing is fitted to the pair. Rough ground is not measured: its spread of
# heights around the local mean, on the earlier surface, is larger than the engine's error.
SINGLE_CELL_SPREAD_M = 0.14
ROUGH_M = 0.5  # the spread of heights around the mean of a 3 by 3 square of cells, on the earlier surface
EDGE_CELLS = 2
NOT_MEASURED_MAX = 0.10  # with more of the overlap not measured than this, volumes are withheld
STABLE_SLOPE_M_PER_M = 0.1  # ground that should not change: nearly level and smooth
STABLE_ROUGH_M = 0.2
STABLE_MAX_SHARE = 0.01  # more than this share of such ground over the threshold makes the result provisional
STABLE_MIN_CELLS = 1000  # with less such ground than this, the check cannot pass, so the result is provisional
_FILL, _CUT, _NONE = (178, 24, 43), (33, 102, 172), (255, 255, 255)
_INDETERMINATE, _INDETERMINATE_ALPHA = (150, 150, 150), 110
_NOT_MEASURED = (225, 190, 90)  # amber: steep, rough or next to a gap, so no change is stated
NODATA = -9999.0


class HistoryError(ValueError):
    """Two projects that cannot be compared. The message says why, for the person."""


def _project_crs(work_dir: Path):
    try:
        return project_grid(work_dir)[0]
    except MapUnavailable as exc:
        raise HistoryError(str(exc)) from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    return {"crs": crs, "box": box, "before": paths["before"], "after": paths["after"], "cell": max(b["cell"], a["cell"]),
            "cells": {"before": b["cell"], "after": a["cell"]},
            "sha256": {"before": _sha256(paths["before"]), "after": _sha256(paths["after"])}}


def _cell(box: dict[str, float], cell: float) -> float:
    """The cell size, doubled while the overlap would need more squares than a single read can hold."""
    while (box["right"] - box["left"]) * (box["top"] - box["bottom"]) / cell**2 > terrain.AREA_SQUARES:
        cell *= 2
    return cell


def _origin(box: dict[str, float], cell: float) -> tuple[float, float]:
    """The top left corner of the grid on the overlap, snapped to whole squares."""
    return math.ceil(box["left"] / cell) * cell, math.floor(box["top"] / cell) * cell


def _grid(path: Path, box: dict[str, float], cell: float) -> np.ndarray:
    """Heights averaged over squares of `cell` metres, from the top left corner of the overlap, NaN where empty."""
    left, top = _origin(box, cell)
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
    # On a featureless plane every sideways move leaves the same difference, so the search cannot place the surfaces: no refusal there.
    if best != (0, 0) and scores[(0, 0)] > LINE_UP_FLOOR_M and scores[best] < SHIFT_GAIN * scores[(0, 0)]:
        dy, dx = best
        if max(abs(dy), abs(dx)) == SHIFT_CELLS:  # the best place is at the edge of the search: it may be further away still
            raise HistoryError(f"The second flight does not line up with the first: it lies {SHIFT_CELLS * ALIGN_CELL_M:g} m or more away "
                               "on the ground, beyond the search. Its heights cannot be compared.")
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


def _difference(before: Path, after: Path) -> dict[str, Any]:
    """The checked pair, the height change after minus before on the overlap (NaN where either project is empty), the square size,
    the line-up and the corner of the grid. Raises HistoryError for a pair that cannot be compared."""
    pair = _prepare(before, after)
    align_cell = _cell(pair["box"], ALIGN_CELL_M)
    alignment = _line_up(_grid(pair["before"], pair["box"], align_cell), _grid(pair["after"], pair["box"], align_cell), align_cell)
    cell = _cell(pair["box"], max(terrain.SMOOTH_M, pair["cell"]))
    z_before, z_after = _grid(pair["before"], pair["box"], cell), _grid(pair["after"], pair["box"], cell)
    known = np.isfinite(z_before) & np.isfinite(z_after)
    # Roughness is judged on the earlier surface, so a change's own edge (a stockpile's side) still counts. The slope is the steeper of the two.
    slope, rough = np.maximum(_slope(z_before, cell), _slope(z_after, cell)), _roughness(z_before)
    measured = _erode(known & (rough <= ROUGH_M), EDGE_CELLS)
    flat = known & (_slope(z_before, cell) < STABLE_SLOPE_M_PER_M) & (rough < STABLE_ROUGH_M)
    return {"pair": pair, "change": np.where(known, z_after - z_before, np.nan), "known": known, "measured": measured,
            "slope": np.where(known, slope, 0.0), "stable": flat, "cell": cell, "alignment": alignment, "origin": _origin(pair["box"], cell)}


def _slope(z: np.ndarray, cell: float) -> np.ndarray:
    gy, gx = np.gradient(np.nan_to_num(z), cell)
    return np.hypot(gx, gy)


def _roughness(z: np.ndarray) -> np.ndarray:
    """How far each cell sits from the mean of its 3 by 3 square: zero on a plane, however steep, and large on bumps and pits."""
    values = np.nan_to_num(z)
    padded = np.pad(values, 1, mode="edge")
    total = np.zeros_like(values)
    for i in range(3):
        for j in range(3):
            total += padded[i:i + values.shape[0], j:j + values.shape[1]]
    return np.abs(values - total / 9)


def _erode(mask: np.ndarray, cells: int) -> np.ndarray:
    """The mask with `cells` squares taken off every edge, so cells next to a gap are not kept."""
    for _ in range(cells):
        padded = np.pad(mask, 1, constant_values=False)
        mask = mask & padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:]
    return mask


def _limit(grid: dict[str, Any], threshold: float) -> np.ndarray:
    """The change a cell must show to count: the threshold, or on a slope the slope times the line-up cell plus the single-cell spread."""
    return np.maximum(threshold, grid["slope"] * ALIGN_CELL_M + SINGLE_CELL_SPREAD_M)


def _classes(change: np.ndarray, known: np.ndarray, measured: np.ndarray, threshold) -> np.ndarray:
    """Per cell: unknown (no height in one project), not measured (steep, rough or at an edge), indeterminate (under the threshold,
    so it may be engine noise), raised or lowered by at least the threshold."""
    cls = np.full(change.shape, CLASS_UNKNOWN, np.uint8)
    cls[known] = CLASS_NOT_MEASURED
    cls[measured] = CLASS_INDETERMINATE
    cls[measured & (change >= threshold)] = CLASS_RAISED
    cls[measured & (change <= -threshold)] = CLASS_LOWERED
    return cls


def _height_check(work_dir: Path) -> dict[str, Any] | None:
    """The camera-height check from the solved cameras, else from the project's own record. None when neither can be read."""
    found = height_agreement(work_dir)
    if found is not None:
        return found
    try:
        record = json.loads((work_dir / "project_manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return (record.get("alignment") or {}).get("heightAgreement")


def _verdict(before: Path, after: Path, alignment: dict[str, Any], missing: float, unmeasured: float, show_unchecked: bool) -> dict[str, Any]:
    """Whether volumes, cut and fill and the change GeoTIFF may be shown; why not; and the caution that stays with them."""
    notes = []
    if alignment["heightCheck"] != "ok":
        notes.append(
            f"The heights of the two projects differ by {alignment['heightDifferenceM']:.2f} m on average and "
            f"{math.hypot(*alignment['tiltMPerM']) * 1000:.0f} mm per m of slope over ground that looks unchanged. "
            "Check the two projects before trusting a volume or a change map. Real change on a site can also move the average.")
    # A camera path that disagrees with GPS in height is a fault of its project, so either project's warning counts.
    agreement = {name: _height_check(work) for name, work in (("before", before), ("after", after))}
    notes.extend(a["message"] for a in agreement.values() if a and a["status"] == "warn")
    # A height check that cannot be read is not a pass: volumes wait for it, as they do for a warning.
    notes.extend(f"The camera heights of the {name} project could not be checked, so its heights are not confirmed."
                 for name, a in agreement.items() if a is None)
    heights_agree = not notes
    counted = missing <= MISSING_MAX and unmeasured <= NOT_MEASURED_MAX
    shown = counted and (heights_agree or show_unchecked)
    caution = " ".join(notes) if notes else None
    if missing > MISSING_MAX:
        reason = f"{missing * 100:.0f}% of the overlap has no heights in one of the two projects, so a volume there is not known."
    elif unmeasured > NOT_MEASURED_MAX:
        reason = (f"{unmeasured * 100:.0f}% of the overlap is steep, rough or next to a gap, where a change is not measured. "
                  "Volumes there are not known.")
    else:
        reason = None if shown else caution
    return {"shown": shown, "reason": None if shown else reason, "caution": caution if shown else None,
            "agreement": {k: (None if a is None else a["status"]) for k, a in agreement.items()}}


def _stable(grid: dict[str, Any], threshold: float) -> dict[str, Any]:
    """How much of the ground that should not change is over the threshold anyway: the stable-ground check."""
    flat = grid["stable"]
    over = flat & (np.abs(np.nan_to_num(grid["change"])) >= threshold)
    return {"cells": int(flat.sum()), "over": int(over.sum()), "share": float(over.sum() / max(flat.sum(), 1))}


def _stable_passes(stable: dict[str, Any]) -> bool:
    return stable["cells"] >= STABLE_MIN_CELLS and stable["share"] <= STABLE_MAX_SHARE


def _has_vertical(crs) -> bool:
    """Whether the coordinate system is compound, with a height system as well as its horizontal one."""
    wkt = crs.to_wkt().upper()
    return "COMPOUNDCRS" in wkt or "COMPD_CS" in wkt


def _checks(pair: dict[str, Any], alignment: dict[str, Any], overlap: float, missing: float, unmeasured: float, stable: dict[str, Any],
            verdict: dict[str, Any]) -> list[dict[str, str]]:
    """Each check the comparison made, with its status: ok, check (shown, but to be read with care), withheld (volumes stop) or not-checked."""
    crs = pair["crs"]
    tilt = round(math.hypot(*alignment["tiltMPerM"]) * 1000)
    statuses = [s for s in verdict["agreement"].values() if s is not None]
    cameras = "check" if "warn" in statuses else ("ok" if statuses else "not-checked")
    return [
        {"name": "coordinateSystem", "status": "ok", "detail": f"EPSG:{crs.to_epsg()}" if crs.to_epsg() else "Same system in both projects"},
        {"name": "verticalDatum", "status": "ok" if _has_vertical(crs) else "check",
         "detail": "The coordinate system names a vertical datum." if _has_vertical(crs) else
         "The coordinate system names no vertical datum. Both projects share it, so the heights compare, but they are not tied to a named datum."},
        {"name": "heightUnits", "status": "ok", "detail": "metres"},
        {"name": "cellSize", "status": "ok", "detail": f"{pair['cells']['before']:g} m and {pair['cells']['after']:g} m"},
        {"name": "overlap", "status": "ok", "detail": f"{overlap:.0f} m2"},
        {"name": "lineUp", "status": "ok", "detail": f"Within a {alignment['searchM']:g} m sideways search; residual {alignment['residualM']:.3f} m"},
        {"name": "heightOffsetAndTilt", "status": "ok" if alignment["heightCheck"] == "ok" else "check",
         "detail": f"{alignment['heightDifferenceM']:.2f} m offset, {tilt} mm per m of slope"},
        {"name": "cameraHeightAgreement", "status": cameras, "detail": "Camera height against GPS altitude, in both projects"},
        {"name": "missingData", "status": "ok" if missing <= MISSING_MAX else "withheld",
         "detail": f"{missing * 100:.1f}% of the overlap has no height in one project"},
        {"name": "steepRoughAndEdges", "status": "ok" if unmeasured <= NOT_MEASURED_MAX else "withheld",
         "detail": f"{unmeasured * 100:.1f}% of the overlap is not measured (roughness over {ROUGH_M:g} m, or next to a gap)"},
        {"name": "stableGround", "status": "ok" if _stable_passes(stable) else "check",
         "detail": (f"{stable['cells']} nearly level, smooth cells: {stable['share'] * 100:.1f}% over the threshold "
                    f"(limit {STABLE_MAX_SHARE * 100:g}%, at least {STABLE_MIN_CELLS} cells needed). "
                    "Results are provisional until this passes.")},
    ]


def _evidence(pair: dict[str, Any], threshold: float) -> dict[str, Any]:
    """What the comparison was made from: the surfaces by hash, the cell sizes and every rule constant. No file paths."""
    return {"schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "thresholdM": threshold,
            "rules": {"alignCellM": ALIGN_CELL_M, "shiftCells": SHIFT_CELLS, "shiftGain": SHIFT_GAIN, "scaleTolerance": SCALE_TOLERANCE,
                      "heightCheckM": HEIGHT_CHECK_M, "tiltCheckMPerM": TILT_CHECK, "minOverlapM2": MIN_OVERLAP_M2,
                      "missingMax": MISSING_MAX, "smoothM": terrain.SMOOTH_M, "singleCellSpreadM": SINGLE_CELL_SPREAD_M, "roughM": ROUGH_M,
                      "edgeCells": EDGE_CELLS, "notMeasuredMax": NOT_MEASURED_MAX, "stableSlopeMPerM": STABLE_SLOPE_M_PER_M,
                      "stableRoughM": STABLE_ROUGH_M, "stableMaxShare": STABLE_MAX_SHARE},
            "inputs": {name: {"dsmSha256": pair["sha256"][name], "cellM": pair["cells"][name]} for name in ("before", "after")}}


def compare(before: Path, after: Path, threshold: float = THRESHOLD_M, show_unchecked: bool = False) -> dict[str, Any]:
    """The change from the earlier to the later project on the whole overlap, and the volume of each area saved in the earlier one.

    Raises HistoryError for a pair that cannot be compared.
    """
    grid = _difference(before, after)
    pair, alignment, known = grid["pair"], grid["alignment"], grid["known"]
    cls = _classes(grid["change"], known, grid["measured"], _limit(grid, threshold))
    change = np.where(np.isin(cls, (CLASS_RAISED, CLASS_LOWERED)), grid["change"], 0.0)
    cell = grid["cell"]
    square = cell**2
    missing = float(1 - known.mean())
    unmeasured = float((known & ~grid["measured"]).mean())
    fill = float(np.clip(change, 0, None).sum() * square)
    cut = float(np.clip(-change, 0, None).sum() * square)
    overlap = float(known.size * square)
    stable = _stable(grid, threshold)
    verdict = _verdict(before, after, alignment, missing, unmeasured, show_unchecked)
    shown = verdict["shown"]
    crs = pair["crs"]
    result = {
        "schema": SCHEMA, "schemaVersion": SCHEMA_VERSION,
        "crs": crs.to_epsg(), "cellM": cell, "alignment": alignment, "overlapM2": overlap, "missing": missing,
        "overlap": pair["box"],
        "validation": _checks(pair, alignment, overlap, missing, unmeasured, stable, verdict),
        "provisional": not _stable_passes(stable),
        "cells": {key: float(np.count_nonzero(cls == k) * square) for key, k in (
            ("unknownM2", CLASS_UNKNOWN), ("notMeasuredM2", CLASS_NOT_MEASURED), ("indeterminateM2", CLASS_INDETERMINATE),
            ("raisedM2", CLASS_RAISED), ("loweredM2", CLASS_LOWERED))},
        "evidence": _evidence(pair, threshold),
        "change": {"thresholdM": threshold, "fillM3": fill if shown else None, "cutM3": cut if shown else None,
                   "netM3": fill - cut if shown else None, "volumes": "shown" if shown else "withheld",
                   "withheldReason": verdict["reason"], "caution": verdict["caution"]},
        "areas": [],
    }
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


def _summary(earlier: Path, later: Path, threshold: float, show_unchecked: bool) -> dict[str, Any]:
    """One step of a series: the change between two projects, or why they cannot be compared."""
    try:
        found = compare(earlier, later, threshold, show_unchecked)
    except HistoryError as exc:
        return {"refused": str(exc)}
    change = found["change"]
    return {"refused": None, "overlapM2": found["overlapM2"], "cells": found["cells"], "missing": found["missing"],
            "provisional": found["provisional"],
            "fillM3": change["fillM3"], "cutM3": change["cutM3"], "netM3": change["netM3"],
            "volumes": change["volumes"], "withheldReason": change["withheldReason"]}


def series(works: list[Path], threshold: float = THRESHOLD_M, show_unchecked: bool = False) -> dict[str, Any]:
    """The change through several projects of one site, earliest first. Each project is compared with the one before it, and with the first.

    A pair that cannot be compared is refused with its reason, and the other steps are still given. Nothing is saved.
    """
    if len(works) < 2:
        raise HistoryError("A series needs at least two projects of one site.")
    steps = [{"from": i - 1, "to": i, **_summary(works[i - 1], works[i], threshold, show_unchecked)} for i in range(1, len(works))]
    since_first = [{"from": 0, "to": i, **_summary(works[0], works[i], threshold, show_unchecked)} for i in range(1, len(works))]
    return {"schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "thresholdM": threshold, "projects": len(works),
            "steps": steps, "sinceFirst": since_first}


def change_raster(before: Path, after: Path, threshold: float = THRESHOLD_M, show_unchecked: bool = False) -> bytes:
    """A GeoTIFF of the change on the overlap, for GIS. Band 1 is the height change in metres (nodata where unknown). Band 2 is the class:
    0 unknown, 1 indeterminate, 2 raised, 3 lowered. Withheld like the volumes: raises HistoryError unless they may be shown."""
    grid = _difference(before, after)
    known = grid["known"]
    verdict = _verdict(before, after, grid["alignment"], float(1 - known.mean()), float((known & ~grid["measured"]).mean()), show_unchecked)
    if not verdict["shown"]:
        raise HistoryError(verdict["reason"])
    pair = grid["pair"]
    cls = _classes(grid["change"], known, grid["measured"], _limit(grid, threshold))
    left, top = grid["origin"]
    cell = grid["cell"]
    crs = pair["crs"]
    with MemoryFile() as memory:
        with memory.open(driver="GTiff", height=known.shape[0], width=known.shape[1], count=2, dtype="float32", crs=crs,
                         transform=from_origin(left, top, cell, cell), nodata=NODATA) as dst:
            dst.write(np.where(known, grid["change"], NODATA).astype("float32"), 1)
            dst.write(cls.astype("float32"), 2)
            dst.set_band_description(1, "height change (m)")
            dst.set_band_description(2, "class: 0 unknown, 1 indeterminate, 2 raised, 3 lowered, 4 not measured")
            dst.update_tags(thresholdM=str(threshold), dsmSha256Before=pair["sha256"]["before"], dsmSha256After=pair["sha256"]["after"],
                            schema=SCHEMA, schemaVersion=str(SCHEMA_VERSION))
        return memory.read()


def heatmap(before: Path, after: Path, threshold: float = THRESHOLD_M) -> bytes:
    """A PNG of the change over the overlap: red where the surface rose and blue where it fell, both by at least the threshold.
    Grey where it moved less than the threshold (indeterminate, not proof of no change), and clear where it is unknown."""
    grid = _difference(before, after)
    change, known = grid["change"], grid["known"]
    cls = _classes(change, known, grid["measured"], _limit(grid, threshold))
    t = np.clip(np.nan_to_num(change) / SHOW_M, -1, 1)[..., None]
    end = np.where(t >= 0, _FILL, _CUT).astype(float)
    rgb = np.array(_NONE, float) + (end - np.array(_NONE, float)) * np.abs(t)
    pixels = np.zeros((*change.shape, 4), np.uint8)
    pixels[..., :3] = np.round(rgb).astype(np.uint8)
    changed = np.isin(cls, (CLASS_RAISED, CLASS_LOWERED))
    indeterminate = cls == CLASS_INDETERMINATE
    pixels[indeterminate, :3] = _INDETERMINATE
    not_measured = cls == CLASS_NOT_MEASURED
    pixels[not_measured, :3] = _NOT_MEASURED
    pixels[..., 3] = np.where(changed, 255, np.where(indeterminate, _INDETERMINATE_ALPHA, np.where(not_measured, _INDETERMINATE_ALPHA, 0)))
    out = io.BytesIO()
    Image.fromarray(pixels, "RGBA").save(out, "PNG")
    return out.getvalue()
