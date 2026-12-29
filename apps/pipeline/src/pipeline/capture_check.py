"""Capture preflight: a few measured warnings about a flight, before hours of processing.

It reads numbers that are already measured elsewhere (video timing, telemetry summary, sharpness and movement of a
sample of frames) and states each risk with its threshold. It does not predict whether a reconstruction will succeed.
Each check is a heuristic on the sample it saw; `confidence` says so.
"""
from __future__ import annotations

from typing import Any, Iterable

SCHEMA = "poseye.capture-check"
SCHEMA_VERSION = 1
CHECK_VERSION = 1  # raise when the same inputs could get a different verdict

SHORT_FLIGHT_S = 20.0  # fewer seconds than this leave few frames to match
LONG_GPS_GAP_S = 5.0  # a hole in the position record longer than this leaves frames without a place
REPEAT_SHARE = 0.2  # more pairs of sampled frames repeating than this suggests a frozen or duplicated video
FLAT_TEXTURE = 12.0  # grey-level spread below this leaves too little detail for matching
BLURRED_SHARE = 0.3  # more of the sampled frames than this below the sharpness threshold
LITTLE_MOTION_SHARE = 0.5  # more of the frame pairs than this barely moved (hovering or a still camera)
MIN_MOTION = 0.02  # the share of the frame width the picture moved, the same limit the frame filter uses
MIN_SAMPLE = 10  # fewer sampled frames than this give no blur or motion verdict
OBLIQUE_SHARE = 0.2  # more of the telemetry samples than this with the camera pitched away from straight down


def _check(check_id: str, label: str, status: str, detail: str, advice: str | None = None) -> dict[str, Any]:
    return {"id": check_id, "label": label, "status": status, "detail": detail, "advice": advice}


def assess(*, video: dict[str, Any], timing: dict[str, Any] | None, telemetry: dict[str, Any] | None,
           sharpness: Iterable[float], blur_threshold: float, movement: Iterable[float | None],
           texture: Iterable[float] | None = None, repeats: Iterable[bool] | None = None) -> dict[str, Any]:
    """The checks for one flight. `status` is ok, warn, or unknown (not measured). Nothing is combined into a score."""
    checks: list[dict[str, Any]] = []
    duration = video.get("durationS")
    if duration is not None and duration < SHORT_FLIGHT_S:
        checks.append(_check("length", "Short flight", "warn", f"The video lasts {duration:.0f} s.",
                             "Fly a longer pass over the same area, or expect few frames to match."))
    elif duration is not None:
        checks.append(_check("length", "Flight length", "ok", f"The video lasts {duration:.0f} s."))

    width, height, codec = video.get("width"), video.get("height"), video.get("codec")
    if width and height:
        size = f"{width} x {height} pixels"
        if codec:
            checks.append(_check("format", "Video format", "ok", f"{size}, codec {codec}."))
        else:
            checks.append(_check("format", "Video format", "unknown", f"{size}. The codec could not be read."))
    else:
        checks.append(_check("format", "Video format", "unknown", "The picture size could not be read."))

    if timing and timing.get("variableFrameRate"):
        checks.append(_check("frame-rate", "Variable frame rate", "warn",
                             "The frames are not at a steady rate, so times are interpolated.",
                             "Record at a fixed frame rate if the drone allows it."))

    # No telemetry at all is a choice of mode (relative scale), shown by the preflight panel, not a capture risk.
    if telemetry is not None and telemetry.get("positions", 0) == 0:
        checks.append(_check("gps", "No GPS positions", "warn", "The telemetry has no positions.",
                             "Check the telemetry file came from this flight."))
    elif telemetry is not None:
        gap = telemetry.get("longestGapS") or 0.0
        if gap > LONG_GPS_GAP_S:
            checks.append(_check("gps-gap", "Gap in GPS positions", "warn",
                                 f"The longest hole in the positions is {gap:.1f} s.",
                                 "Frames in the gap get the nearest position or none."))
        else:
            checks.append(_check("gps-gap", "GPS positions", "ok", f"Longest gap {gap:.1f} s."))

    pitch = (telemetry or {}).get("gimbalPitch")
    if not pitch or not pitch.get("samples"):
        checks.append(_check("orientation", "Camera angle", "unknown", "The telemetry does not record the camera's tilt."))
    else:
        oblique = pitch.get("shareOblique") or 0.0
        status = "warn" if oblique > OBLIQUE_SHARE else "ok"
        checks.append(_check("orientation", "Camera angle", status,
                             f"{oblique:.0%} of {pitch['samples']} samples have the camera tilted more than 20° from straight down "
                             f"(pitch from {pitch['minDeg']:g}° to {pitch['maxDeg']:g}°). This is a fact about the flight, not a fault.",
                             ("A tilted camera suits facades, orbits and 3D models. For a flat map and volumes, fly straight down, "
                              "because a tilted pass gives less even ground coverage.") if status == "warn" else None))

    values = list(sharpness)
    if len(values) < MIN_SAMPLE:
        checks.append(_check("blur", "Sharpness", "unknown", f"Only {len(values)} frames were sampled; at least {MIN_SAMPLE} are needed."))
    else:
        share = sum(v < blur_threshold for v in values) / len(values)
        status = "warn" if share > BLURRED_SHARE else "ok"
        checks.append(_check("blur", "Sharpness", status,
                             f"{share:.0%} of {len(values)} sampled frames are below the sharpness threshold {blur_threshold:g}.",
                             "Fly slower, raise the shutter speed or check the focus." if status == "warn" else None))

    moves = [m for m in movement if m is not None]
    if len(moves) < MIN_SAMPLE:
        checks.append(_check("motion", "Movement between frames", "unknown", f"Only {len(moves)} frame pairs could be compared."))
    else:
        still = sum(m < MIN_MOTION for m in moves) / len(moves)
        status = "warn" if still > LITTLE_MOTION_SHARE else "ok"
        checks.append(_check("motion", "Movement between frames", status,
                             f"{still:.0%} of {len(moves)} frame pairs moved less than {MIN_MOTION:.0%} of the width.",
                             "Fly a steady pass; hovering frames add little." if status == "warn" else None))

    pairs = list(repeats) if repeats is not None else []
    if len(pairs) < MIN_SAMPLE:
        checks.append(_check("repeats", "Repeated frames", "unknown", f"Only {len(pairs)} frame pairs were sampled; at least {MIN_SAMPLE} are needed."))
    else:
        share = sum(pairs) / len(pairs)
        status = "warn" if share > REPEAT_SHARE else "ok"
        checks.append(_check("repeats", "Repeated frames", status,
                             f"{share:.0%} of {len(pairs)} frame pairs show the same picture.",
                             ("The video may be frozen or duplicated in places. Check the file before flying the same area again.") if status == "warn" else None))

    flat = list(texture) if texture is not None else []
    if len(flat) < MIN_SAMPLE:
        checks.append(_check("texture", "Picture detail", "unknown", f"Only {len(flat)} frames were sampled; at least {MIN_SAMPLE} are needed."))
    else:
        median = sorted(flat)[len(flat) // 2]
        status = "warn" if median < FLAT_TEXTURE else "ok"
        checks.append(_check("texture", "Picture detail", status,
                             f"The median picture has a grey spread of {median:.0f} of 255.",
                             ("Little detail to match: water, snow or bare sand give few points. Fly over a textured area if you can.") if status == "warn" else None))

    warnings = [c for c in checks if c["status"] == "warn"]
    return {
        "schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "checkVersion": CHECK_VERSION,
        "confidence": "heuristic: measured on the frames sampled here, not a prediction of the result",
        "checks": checks,
        "warnings": len(warnings),
        "unknown": sum(c["status"] == "unknown" for c in checks),
    }
