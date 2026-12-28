#!/usr/bin/env python3
"""Collect the synthetic matrix scores into one JSON file, grouped by terrain, GPS noise and setting.

python summarise_matrix.py <root> --out <root>/synthetic-results.json
"""
import argparse
import json
from pathlib import Path

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    runs = []
    for score in sorted((a.root / "runs").glob("*/score.json")):
        name = score.parent.name
        terrain, gps, setting, rep = name.split("-")
        d = json.loads(score.read_text())
        d.pop("alignedPositions", None)
        runs.append({"run": name, "terrain": terrain, "gpsLevel": gps, "setting": setting, "repeat": rep, **d})
    groups = {}
    for r in runs:
        key = f"{r['terrain']} | {r['gpsLevel']} | {r['setting']}"
        groups.setdefault(key, []).append(r)
    summary = {}
    for key, members in sorted(groups.items()):
        rm = [m["rmse3dM"] for m in members]
        zz = [m["rmseZM"] for m in members]
        tl = [m["tiltMmPerM"] for m in members]
        summary[key] = {"runs": len(members), "rmse3dM": [min(rm), float(np.median(rm)), max(rm)],
                        "rmseZM": [min(zz), float(np.median(zz)), max(zz)],
                        "tiltMmPerM": [min(tl), float(np.median(tl)), max(tl)],
                        "scale": [min(m["scale"] for m in members), max(m["scale"] for m in members)]}
    out = {"schema": "poseye.synthetic-height-results", "schemaVersion": 1,
           "imagery": "rendered synthetic images, not real footage",
           "truthChecked": True, "runs": runs, "groups": summary}
    a.out.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
