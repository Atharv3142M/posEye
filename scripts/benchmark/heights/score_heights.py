#!/usr/bin/env python3
"""Score solved camera heights against the drone's own GPS altitude.

For every camera the engine solved, take its vertical position (shots.geojson
`translation[2]`), subtract the SRT `abs_alt` interpolated at the camera's
`capture_time`, and summarise the differences per run.

This is a consistency check, not a truth check: it says whether the solve
agrees with the GPS it was given. A run can agree with GPS and still be wrong,
and a run can disagree with GPS and still be closer to the truth. Use the
reference-pose datasets (see README.md) for accuracy.

    python score_heights.py manifest.json --data-root <dir> --out results.json

Writes one JSON object (schema poseye.height-benchmark-results, version 1).
"""
import argparse
import datetime as dt
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

SCHEMA = "poseye.height-benchmark-results"
SCHEMA_VERSION = 1
GOOD_STD_M = 0.5  # rule from Docs/CAMERA_HEIGHT_FAULT.md: std of dz above this is a bad solve
TIME_RE = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d{3})")


def parse_srt_altitude(path):
    """Return (times, abs_alt) sorted by time, in seconds since the epoch (UTC).

    Keeps only SRT blocks with a clock time, latitude, longitude and abs_alt,
    the same rule the earlier height checks used, so results stay comparable.
    """
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    times, alts = [], []
    for block in re.split(r"\n\s*\n", text):
        m_t = TIME_RE.search(block)
        m_alt = re.search(r"abs_alt:\s*(-?[\d.]+)", block)
        has_lat = re.search(r"latitude:\s*(-?[\d.]+)", block)
        has_lon = re.search(r"longt?itude:\s*(-?[\d.]+)", block)
        if m_t and m_alt and has_lat and has_lon:
            stamp = dt.datetime.strptime(m_t.group(1), "%Y-%m-%d %H:%M:%S")
            epoch = stamp.replace(tzinfo=dt.timezone.utc).timestamp() + int(m_t.group(2)) / 1000
            times.append(epoch)
            alts.append(float(m_alt.group(1)))
    if len(times) < 2:
        raise ValueError(f"{path}: fewer than 2 SRT samples with clock time and abs_alt")
    order = np.argsort(times)
    return np.asarray(times)[order], np.asarray(alts)[order]


def camera_height_residuals(shots_path, srt_path):
    """Return (cameras, residuals) where residual = solved z minus GPS altitude."""
    features = json.loads(Path(shots_path).read_text(encoding="utf-8"))["features"]
    times, alts = parse_srt_altitude(srt_path)
    residuals = []
    for feature in features:
        props = feature["properties"]
        t = props["capture_time"]
        if t < times[0] or t > times[-1]:
            continue  # outside the telemetry span: no GPS to compare with
        gps_alt = float(np.interp(t, times, alts))
        residuals.append(float(props["translation"][2]) - gps_alt)
    return len(features), np.asarray(residuals)


def verdict(std_m, count):
    if count == 0:
        return "NO_DATA"
    return "GOOD" if std_m < GOOD_STD_M else "BAD"


def score_run(run, data_root):
    folder = data_root / run["folder"]
    cameras, residuals = camera_height_residuals(folder / "shots.geojson", folder / "telemetry.srt")
    n = len(residuals)
    result = {
        "id": run["id"],
        "folder": run["folder"],
        "clip": run["clip"],
        "family": run["family"],
        "frames": run["frames"],
        "options": run["options"],
        "claimedLabel": run.get("claimedLabel"),
        "cameras": cameras,
        "camerasInTelemetrySpan": n,
    }
    if n == 0:
        result.update({"medianM": None, "stdM": None, "minM": None, "maxM": None, "label": "NO_DATA"})
    else:
        result.update({
            "medianM": round(float(np.median(residuals)), 3),
            "stdM": round(float(residuals.std()), 3),
            "minM": round(float(residuals.min()), 3),
            "maxM": round(float(residuals.max()), 3),
            "label": verdict(float(residuals.std()), n),
        })
    if run.get("claimedLabel"):
        result["agreesWithClaimedLabel"] = result["label"] == run["claimedLabel"]
    return result


def summarise(runs):
    groups = defaultdict(list)
    for r in runs:
        key = f"{r['family']} | {r['clip']} | {r['frames']} frames | {' + '.join(r['options']) or 'defaults'}"
        groups[key].append(r)
    out = {}
    for key, members in sorted(groups.items()):
        stds = [m["stdM"] for m in members if m["stdM"] is not None]
        out[key] = {
            "runs": len(members),
            "good": sum(m["label"] == "GOOD" for m in members),
            "bad": sum(m["label"] == "BAD" for m in members),
            "stdM": {"min": min(stds), "median": float(np.median(stds)), "max": max(stds)} if stds else None,
        }
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--data-root", type=Path, required=True,
                        help="directory the manifest's run folders are relative to")
    parser.add_argument("--out", type=Path, help="write results JSON here (default: stdout)")
    args = parser.parse_args(argv)

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if manifest.get("schema") != "poseye.height-benchmark-manifest" or manifest.get("schemaVersion") != 1:
        sys.exit("unsupported manifest schema")
    ids = [r["id"] for r in manifest["runs"]]
    if len(ids) != len(set(ids)):
        sys.exit("duplicate run ids in manifest")

    runs = [score_run(run, args.data_root) for run in manifest["runs"]]
    results = {
        "schema": SCHEMA,
        "schemaVersion": SCHEMA_VERSION,
        "dataset": manifest.get("dataset"),
        "rule": {"goodIfStdBelowM": GOOD_STD_M, "residual": "solved translation z minus SRT abs_alt at capture_time"},
        "truthChecked": False,
        "runs": runs,
        "groups": summarise(runs),
    }
    text = json.dumps(results, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    mismatches = [r["id"] for r in runs if r.get("agreesWithClaimedLabel") is False]
    if mismatches:
        print(f"label mismatch vs folder name: {', '.join(mismatches)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
