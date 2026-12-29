"""Which measurements a finished project may claim, and why the others are withheld.

Each measurement kind gets one status, from the least to the most supported:

- `relative`: the model has no position on Earth. Lengths and areas are in model units, not metres.
- `invalid`: a known fault makes metric values unreliable here. The value is still shown, labelled as withheld.
- `georeferenced-unverified`: placed on Earth, but no independent check confirms it.
- `checkpoint-validated`: placed on Earth and checked against enough independent checkpoints. This states what was measured;
  it is not a guaranteed accuracy for other sites, flights or settings.

No percentages and no "survey-grade" labels. Internal consistency (the camera checks) and external accuracy (checkpoints)
are reported separately.
"""
from __future__ import annotations

import re
from typing import Any

SCHEMA = "poseye.measurement-eligibility"
SCHEMA_VERSION = 1
MIN_CHECKPOINTS = 30  # ASPRS 2023 asks for this many independent points, the same as the quality report
MAX_BENT_SHARE = 0.10  # more cameras than this beyond the GPS drift limit means the model is bent
MIN_COVERAGE = 0.5  # less of the bounding rectangle with a picture than this leaves volumes over gaps

RELATIVE = "relative"
INVALID = "invalid"
UNVERIFIED = "georeferenced-unverified"
VALIDATED = "checkpoint-validated"
_RANK = {INVALID: 0, RELATIVE: 1, UNVERIFIED: 2, VALIDATED: 3}
KINDS = ("distance", "area", "volume")


def _worst(*statuses: str) -> str:
    return min(statuses, key=lambda s: _RANK[s])


MIN_QUADRANTS = 3  # the independent checkpoints must sit on at least this many sides of their own centre
OUTLIER_FACTOR = 3.0  # a checkpoint this many times the median 3D error is named as an outlier
OUTLIER_FLOOR_M = 0.05  # and only when it is also at least this far off, so tiny medians do not flag everything


def vertical_reference(survey_crs: str | None) -> str:
    """Which height reference the checkpoints use, as far as the survey's coordinate system says. Never guessed."""
    if not survey_crs:
        return "unknown: the checkpoints have no stated coordinate system"
    # A compound system names its height reference after a second code, such as EPSG:32632+5773.
    if re.search(r"\+\s*\d{4,6}\b", survey_crs) or "COMPD" in survey_crs.upper():
        return f"stated by the survey's coordinate system ({survey_crs})"
    return f"unknown: the survey's coordinate system ({survey_crs}) names no height reference"


def _quadrants_used(points: list[dict[str, Any]]) -> int:
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    return len({(x >= cx, y >= cy) for x, y in zip(xs, ys)})


def outliers(points: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Checkpoints far off compared with the rest, by id and 3D error. Empty when there is nothing to compare."""
    errors = [(p["id"], p["error3D"]) for p in points or [] if p.get("error3D") is not None]
    if len(errors) < 3:
        return []
    median = sorted(e for _, e in errors)[len(errors) // 2]
    return [{"id": name, "error3DM": round(e, 4)} for name, e in errors if e > max(OUTLIER_FACTOR * median, OUTLIER_FLOOR_M)]


def assess(*, georeferenced: bool, checkpoints: dict[str, Any] | None, checkpoint_problem: bool,
           heights: dict[str, Any] | None, gps: dict[str, Any] | None, coverage: dict[str, Any] | None,
           checkpoint_points: list[dict[str, Any]] | None = None, survey_crs: str | None = None) -> dict[str, Any]:
    """The status of each measurement kind for one project. Inputs are the quality report's own numbers.

    checkpoint_points, when given, are the independent checkpoints with x and y in the project's coordinate system.
    """
    reasons: list[str] = []
    if not georeferenced:
        measurements = {kind: RELATIVE for kind in KINDS}
        reasons.append("This project has no position on Earth. Lengths, areas and volumes are in model units.")
        return _answer(measurements, reasons, checkpoints, overall=RELATIVE)

    base = UNVERIFIED
    count = int((checkpoints or {}).get("count") or 0)
    rms_z = (checkpoints or {}).get("rmsZ")
    if checkpoints is None or count == 0 or checkpoint_problem:
        reasons.append("No independent checkpoints could be compared, so nothing outside the model checks its position.")
    elif count < MIN_CHECKPOINTS:
        reasons.append(f"Only {count} independent checkpoints. The ASPRS 2023 standard asks for {MIN_CHECKPOINTS}, so the error is an indication only.")
    elif rms_z is None:
        reasons.append("The checkpoints have no vertical error, so heights are not checked.")
    elif checkpoint_points is not None and len(checkpoint_points) >= 3 and _quadrants_used(checkpoint_points) < MIN_QUADRANTS:
        reasons.append("The checkpoints are bunched in one part of the site, so they do not test the whole model.")
    else:
        base = VALIDATED
        reasons.append(f"Checked against {count} independent checkpoints. The errors hold for this project only; see the checkpoint report.")

    if base == VALIDATED and checkpoint_points is None:
        # An older record without checkpoint places: its spread cannot be judged, so it keeps the lower status.
        base = UNVERIFIED
        reasons.append("The spread of the checkpoints across the site is not recorded, so they do not validate the measurements.")

    if base == VALIDATED and heights is None:
        # Without the camera-height check, a height fault cannot be ruled out, so nothing is granted.
        base = UNVERIFIED
        reasons.append("The camera heights could not be checked, so the checkpoints do not validate the measurements.")

    measurements = {"distance": base, "area": base, "volume": base}
    if base == VALIDATED and not coverage:
        measurements["area"] = measurements["volume"] = UNVERIFIED
        reasons.append("The area with a picture is not known, so areas and volumes are not checked.")

    if heights and heights.get("status") == "warn":
        for kind in KINDS:
            measurements[kind] = INVALID
        reasons.append("The camera heights disagree with GPS altitude. The camera path may be bent or tilted, so every metric value is withheld.")

    count_gps = int((gps or {}).get("count") or 0)
    bent = int((gps or {}).get("beyondThresholdCount") or 0)
    if count_gps and bent / count_gps > MAX_BENT_SHARE:
        for kind in KINDS:
            measurements[kind] = INVALID
        reasons.append(f"{bent} of {count_gps} cameras lie beyond the GPS drift limit. The model is not placed reliably, so metric values are withheld.")

    if coverage and coverage.get("fractionOfBounds") is not None and coverage["fractionOfBounds"] < MIN_COVERAGE:
        measurements["volume"] = _worst(measurements["volume"], UNVERIFIED)
        reasons.append("Less than half of the bounding rectangle has a picture. Volumes over gaps are not checked.")

    if base == VALIDATED and rms_z is None:
        measurements["volume"] = _worst(measurements["volume"], UNVERIFIED)
    found = outliers(checkpoint_points)
    if found:
        reasons.append(f"{len(found)} checkpoint(s) are far off the rest: {', '.join(o['id'] for o in found)}. Check them before trusting the error.")
    return _answer(measurements, reasons, checkpoints, overall=_worst(*measurements.values()),
                   height_reference=vertical_reference(survey_crs), outliers=found)


def _answer(measurements: dict[str, str], reasons: list[str], checkpoints: dict[str, Any] | None, *, overall: str,
            height_reference: str = "unknown: not assessed", outliers: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    keep = ("count", "rmsX", "rmsY", "rmsZ", "rmsXY", "rms3D", "max3D")
    errors = {k: checkpoints[k] for k in keep if checkpoints and k in checkpoints} or None
    if errors is not None:
        errors["outliers"] = outliers or []
    return {
        "schema": SCHEMA, "schemaVersion": SCHEMA_VERSION,
        "overall": overall, "measurements": measurements, "reasons": reasons,
        # Units are metres when the project is georeferenced; the checkpoint values are the independent ones only.
        "checkpointError": errors,
        "heightReference": height_reference,
    }
