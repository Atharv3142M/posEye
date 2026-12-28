from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

OBLIQUE_ABOVE_DEG = -70.0  # a camera pitched above this is looking well away from straight down


PARSER_VERSION = 3  # raise when the same file could give different samples
MAX_GAP_S = 2.0  # longest hole between two entries that is filled in


@dataclass(frozen=True)
class TelemetrySample:
    t_start: float
    t_end: float
    latitude: float | None
    longitude: float | None
    altitude: float | None  # Absolute altitude (meters)
    relative_altitude: float | None = None  # Relative/AGL altitude (meters)
    altitude_ref: str = "unknown"  # "absolute", "relative", "unknown"
    source: str = "srt"
    timestamp: datetime | None = None
    gimbal_pitch: float | None = None  # degrees; -90 looks straight down, 0 at the horizon


@dataclass
class MatchStats:
    total_frames: int = 0
    valid_gps_matches: int = 0
    matched_exact: int = 0
    matched_interpolated: int = 0
    rejected_offset: int = 0
    out_of_coverage: int = 0
    invalid_coordinates: int = 0
    max_offset_observed: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "totalFrames": self.total_frames,
            "validGpsMatches": self.valid_gps_matches,
            "matchedExact": self.matched_exact,
            "matchedInterpolated": self.matched_interpolated,
            "rejectedOffset": self.rejected_offset,
            "outOfCoverage": self.out_of_coverage,
            "invalidCoordinates": self.invalid_coordinates,
            "maxOffsetObserved": round(self.max_offset_observed, 3),
        }


_TIME = re.compile(
    r"(?:(\d+):)?(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{2}):(\d{2})[,.](\d{1,3})"
)
_LAT = re.compile(r"\b(?:latitude|lat)\s*[:=]\s*(-?\d+(?:\.\d+)?)(?![\d.eE])", re.I)
_LON = re.compile(r"\b(?:longt?itude|lon|lng)\s*[:=]\s*(-?\d+(?:\.\d+)?)(?![\d.eE])", re.I)
_ABS_ALT = re.compile(r"\b(?:abs_alt|altitude|alt)\s*[:=]\s*(-?\d+(?:\.\d+)?)(?![\d.eE])", re.I)
# Height above take-off: rel_alt, BAROMETER (Mavic Pro, Matrice 300), Hb (its first firmware), H (Phantom 4, Mini).
_REL_ALT = re.compile(r"\b(?:rel_alt\s*[:=]\s*|(?:BAROMETER|Hb):|H )(-?\d+(?:\.\d+)?)", re.I)
# Mavic Air 2, Air 2S and others that count "SrtCnt" write height above take-off as plain "altitude".
# The Mavic 2 counts "FrameCnt" and writes an absolute one. Evidence: Docs/GEOREFERENCING_AND_ACCURACY.md.
_SRTCNT = re.compile(r"\bSrtCnt\b")
_GIMBAL_PITCH = re.compile(r"\b(?:gb_pitch|gimbal_pitch)\s*[:=]\s*(-?\d+(?:\.\d+)?)", re.I)
# DJI writes GPS(longitude, latitude, satellites); the Matrice 300 writes GPS(latitude, longitude, 0.0M).
# The Phantom 4 RTK writes RTK for GPS while it receives corrections.
_GPS_PAREN = re.compile(
    r"\b(?:GPS|RTK)\s*\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*(?:,\s*-?\d+(?:\.\d+)?(M)?)?\s*\)"
)
_GPS_AUTEL = re.compile(
    r"GPS\s*\(\s*([EW]):\s*(\d+(?:\.\d+)?)\s*,\s*([NS]):\s*(\d+(?:\.\d+)?)\s*(?:,\s*(-?\d+(?:\.\d+)?)\s*m)?\s*\)"
)
_CSV_LLA = re.compile(
    r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)"
)
_SRT_DATETIME = re.compile(
    r"\b([0-9]{4})[-/.]([0-9]{1,2})[-/.]([0-9]{1,2})[T ]([0-9]{1,2}):([0-9]{2}):([0-9]{2})(?:[,.]([0-9]{1,6}))?"
)


def _to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    hours = int(h or 0)
    millis = int(ms.ljust(3, "0")[:3])
    return hours * 3600 + int(m) * 60 + int(s) + millis / 1000.0


def parse_srt(path: str | Path) -> list[TelemetrySample]:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    blocks = re.split(r"\n\s*\n", text.strip())
    raw_samples: list[TelemetrySample] = []

    for block in blocks:
        match = _TIME.search(block)
        if not match:
            continue
        t0 = _to_seconds(match.group(1), match.group(2), match.group(3), match.group(4))
        t1 = _to_seconds(match.group(5), match.group(6), match.group(7), match.group(8))
        if t1 < t0:
            continue

        lat = lon = alt = rel_alt = None
        alt_ref = "unknown"

        gps = _GPS_PAREN.search(block)
        if gps:
            lon, lat = float(gps.group(1)), float(gps.group(2))
            if gps.group(3):
                lat, lon = lon, lat

        autel = _GPS_AUTEL.search(block)
        if autel:
            lon = float(autel.group(2)) * (-1 if autel.group(1) == "W" else 1)
            lat = float(autel.group(4)) * (-1 if autel.group(3) == "S" else 1)
            if autel.group(5) is not None:
                alt = float(autel.group(5))
                alt_ref = "absolute"

        lat_m = _LAT.search(block)
        lon_m = _LON.search(block)
        abs_alt_m = _ABS_ALT.search(block)
        rel_alt_m = _REL_ALT.search(block)

        if lat_m:
            lat = float(lat_m.group(1))
        if lon_m:
            lon = float(lon_m.group(1))
        if abs_alt_m and _SRTCNT.search(block) and "abs_alt" not in block:
            rel_alt = float(abs_alt_m.group(1))
        elif abs_alt_m:
            alt = float(abs_alt_m.group(1))
            alt_ref = "absolute"
        if rel_alt_m:
            rel_alt = float(rel_alt_m.group(1))
            # Note: Do NOT fall back to promoting relative altitude to absolute altitude

        if lat is None or lon is None:
            for line in block.splitlines():
                csv = _CSV_LLA.match(line.strip())
                if csv:
                    lat = float(csv.group(1))
                    lon = float(csv.group(2))
                    alt = float(csv.group(3))
                    alt_ref = "absolute"
                    break

        if lat == 0 and lon == 0:
            lat = lon = None  # written until the drone has a fix

        # Validate coordinate range
        if lat is not None and not (-90.0 <= lat <= 90.0):
            lat = None
        if lon is not None and not (-180.0 <= lon <= 180.0):
            lon = None

        if alt is None and rel_alt is not None:
            alt_ref = "relative"

        sample_dt = None
        dt_m = _SRT_DATETIME.search(block)
        if dt_m:
            try:
                y = int(dt_m.group(1))
                m = int(dt_m.group(2))
                d = int(dt_m.group(3))
                hh = int(dt_m.group(4))
                mm = int(dt_m.group(5))
                ss = int(dt_m.group(6))
                micro = 0
                if dt_m.group(7):
                    frac = dt_m.group(7).ljust(6, "0")[:6]
                    micro = int(frac)
                sample_dt = datetime(y, m, d, hh, mm, ss, micro)  # the drone's clock; the file names no zone
            except Exception:
                sample_dt = None

        pitch_m = _GIMBAL_PITCH.search(block)
        pitch = float(pitch_m.group(1)) if pitch_m and -90.0 <= float(pitch_m.group(1)) <= 90.0 else None
        raw_samples.append(TelemetrySample(t0, t1, lat, lon, alt, rel_alt, alt_ref, "srt", sample_dt, pitch))

    # Sort chronologically
    raw_samples.sort(key=lambda s: s.t_start)

    # Deduplicate timestamps where consecutive samples have identical start/end
    deduped: list[TelemetrySample] = []
    for s in raw_samples:
        if deduped and abs(deduped[-1].t_start - s.t_start) < 1e-4 and abs(deduped[-1].t_end - s.t_end) < 1e-4:
            # Keep the one with valid coordinates
            if deduped[-1].latitude is None and s.latitude is not None:
                deduped[-1] = s
        else:
            deduped.append(s)

    return deduped


def describe(samples: list[TelemetrySample]) -> dict[str, Any]:
    """What the telemetry covers, without any position."""
    placed = [s for s in samples if s.latitude is not None and s.longitude is not None]
    pitch = _pitch_summary(samples)
    return {
        "parser": "srt",
        "parserVersion": PARSER_VERSION,
        "entries": len(samples),
        "positions": len(placed),
        "firstPositionS": placed[0].t_start if placed else None,
        "lastPositionS": placed[-1].t_end if placed else None,
        "longestGapS": round(max((b.t_start - a.t_end for a, b in zip(placed, placed[1:])), default=0.0), 3),
        "altitudeReferences": dict(Counter(s.altitude_ref for s in placed)),
        "clockTimes": sum(s.timestamp is not None for s in samples),
        "positionDecimals": max((_decimals(v) for s in placed for v in (s.latitude, s.longitude)), default=None),
        **({"gimbalPitch": pitch} if pitch else {}),
    }


def _pitch_summary(samples: list[TelemetrySample]) -> dict[str, Any] | None:
    """The camera's pitch over the flight, when the telemetry records it. None when it does not."""
    pitches = [s.gimbal_pitch for s in samples if s.gimbal_pitch is not None]
    if not pitches:
        return None
    return {"samples": len(pitches), "minDeg": min(pitches), "maxDeg": max(pitches),
            "shareOblique": round(sum(p > OBLIQUE_ABOVE_DEG for p in pitches) / len(pitches), 3)}


def _decimals(value: float) -> int:
    return max(0, -Decimal(repr(value)).as_tuple().exponent)


def _between(a: TelemetrySample, b: TelemetrySample, t: float) -> TelemetrySample | None:
    """The position at t on the way from entry a to entry b, or None when they do not describe one movement."""
    span = b.t_start - a.t_start
    if (
        span <= 0
        or b.t_start - a.t_end > MAX_GAP_S
        or None in (a.latitude, a.longitude, b.latitude, b.longitude)
        or abs(b.longitude - a.longitude) > 180  # across the date line
    ):
        return None
    frac = min(1.0, max(0.0, (t - a.t_start) / span))

    def mix(x, y):
        return x if x is None or y is None else x + frac * (y - x)

    if a.timestamp is not None and b.timestamp is not None:
        timestamp = a.timestamp + (b.timestamp - a.timestamp) * frac
    else:
        timestamp = a.timestamp + timedelta(seconds=t - a.t_start) if a.timestamp is not None else None
    return TelemetrySample(
        t_start=t,
        t_end=t,
        latitude=mix(a.latitude, b.latitude),
        longitude=mix(a.longitude, b.longitude),
        altitude=mix(a.altitude, b.altitude),
        relative_altitude=mix(a.relative_altitude, b.relative_altitude),
        altitude_ref=a.altitude_ref,
        source="interpolated",
        timestamp=timestamp,
    )


def sample_at(
    samples: list[TelemetrySample],
    t: float,
    max_offset_s: float = 1.5,
    stats: MatchStats | None = None,
) -> TelemetrySample | None:
    if not samples:
        if stats:
            stats.out_of_coverage += 1
        return None

    # Coverage bounds check
    first = samples[0]
    last = samples[-1]
    if t < first.t_start - max_offset_s or t > last.t_end + max_offset_s:
        if stats:
            stats.out_of_coverage += 1
        return None

    # 1. Exact interval match
    for i, sample in enumerate(samples):
        if sample.t_start <= t <= sample.t_end:
            if sample.latitude is not None and sample.longitude is not None:
                if stats:
                    stats.matched_exact += 1
                    stats.valid_gps_matches += 1
                # Older drones write one entry a second. Holding it would give several frames the same position.
                following = samples[i + 1] if i + 1 < len(samples) else None
                return (following and _between(sample, following, t)) or sample
            else:
                if stats:
                    stats.invalid_coordinates += 1
                return None

    # 2. Adjacent interpolation if in a small gap between valid samples
    for i in range(len(samples) - 1):
        s_prev = samples[i]
        s_next = samples[i + 1]
        if s_prev.t_end <= t <= s_next.t_start:
            between = _between(s_prev, s_next, t)
            if between:
                if stats:
                    stats.matched_interpolated += 1
                    stats.valid_gps_matches += 1
                return between
            break

    # 3. Nearest sample fallback within tolerance
    best = min(samples, key=lambda s: min(abs(t - s.t_start), abs(t - s.t_end)))
    offset = min(abs(t - best.t_start), abs(t - best.t_end))
    if offset <= max_offset_s:
        if best.latitude is not None and best.longitude is not None:
            if stats:
                stats.valid_gps_matches += 1
                stats.max_offset_observed = max(stats.max_offset_observed, offset)
            sample_ts = None
            if best.timestamp is not None:
                sample_ts = best.timestamp + timedelta(seconds=(t - best.t_start))
            return TelemetrySample(
                t_start=best.t_start,
                t_end=best.t_end,
                latitude=best.latitude,
                longitude=best.longitude,
                altitude=best.altitude,
                relative_altitude=best.relative_altitude,
                altitude_ref=best.altitude_ref,
                source=best.source,
                timestamp=sample_ts,
            )
        else:
            if stats:
                stats.invalid_coordinates += 1
            return None

    if stats:
        stats.rejected_offset += 1
    return None
