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


def assess(*, georeferenced: bool, checkpoints: dict[str, Any] | None, checkpoint_problem: bool,
           heights: dict[str, Any] | None, gps: dict[str, Any] | None, coverage: dict[str, Any] | None) -> dict[str, Any]:
    """The status of each measurement kind for one project. Inputs are the quality report's own numbers."""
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
    else:
        base = VALIDATED
        reasons.append(f"Checked against {count} independent checkpoints. The errors hold for this project only; see the checkpoint report.")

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
    return _answer(measurements, reasons, checkpoints, overall=_worst(*measurements.values()))


def _answer(measurements: dict[str, str], reasons: list[str], checkpoints: dict[str, Any] | None, *, overall: str) -> dict[str, Any]:
    keep = ("count", "rmsX", "rmsY", "rmsZ", "rmsXY", "rms3D", "max3D")
    errors = {k: checkpoints[k] for k in keep if checkpoints and k in checkpoints} or None
    return {
        "schema": SCHEMA, "schemaVersion": SCHEMA_VERSION,
        "overall": overall, "measurements": measurements, "reasons": reasons,
        # Units are metres when the project is georeferenced; the checkpoint values are the independent ones only.
        "checkpointError": errors,
    }
