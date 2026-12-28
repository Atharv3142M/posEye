#!/usr/bin/env python3
"""Score Path5 runs without truth: agreement with the SRT GPS and repeatability between runs.

Camera centres are in each run's topocentric (ENU) frame, with no alignment. The GPS reference is
the SRT position at each frame time, converted to the same frame with the run's reference point.

python score_path5.py <runs dir> <Path5.srt> --out result.json
"""
import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
from pyproj import Transformer  # noqa: F401  (kept for parity with the GCP scorer)

from prepare_path5 import parse


def centre(shot):
    r = cv2.Rodrigues(np.array(shot["rotation"], float))[0]
    return -r.T @ np.array(shot["translation"], float)


def ll_factors(lat):
    a, e2 = 6378137.0, 0.00669437999014
    s = math.sin(math.radians(lat)) ** 2
    m = math.radians(1) * a * (1 - e2) / (1 - e2 * s) ** 1.5
    n = math.radians(1) * a * math.cos(math.radians(lat)) / math.sqrt(1 - e2 * s)
    return m, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", type=Path)
    ap.add_argument("srt", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rows = parse(a.srt)
    runs = {}
    for d in sorted(a.runs.glob("path5-*")):
        topo_path = d / "odm/code/opensfm/reconstruction.topocentric.json"
        if not topo_path.exists():
            continue
        topo = json.loads(topo_path.read_text())[0]
        ref = topo["reference_lla"]
        m_lat, n_lon = ll_factors(ref["latitude"])
        cams = {}
        for name, shot in topo["shots"].items():
            k = int(name[4:7])
            t = (k - 1) / 2.0
            lat, lon, alt = (np.interp(t, rows[:, 0], rows[:, i]) for i in (1, 2, 3))
            gps = np.array([(lon - ref["longitude"]) * n_lon, (lat - ref["latitude"]) * m_lat, alt])
            cams[k] = (centre(shot), gps)
        runs[d.name] = cams

    summary = {}
    for name, cams in runs.items():
        off = np.array([c - g for c, g in cams.values()])
        summary[name] = {
            "cameras": len(cams),
            "offsetMeanM": [round(float(v), 3) for v in off.mean(0)],
            "rmseAxisM": [round(float(v), 3) for v in np.sqrt((off ** 2).mean(0))],
        }
    # repeatability: per camera, the differences between runs of the same setting
    rep = {}
    for setting in ("default", "gps1"):
        names = sorted(n for n in runs if f"-{setting}-" in n)
        diffs = []
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                common = sorted(set(runs[names[i]]) & set(runs[names[j]]))
                d = np.array([runs[names[i]][k][0] - runs[names[j]][k][0] for k in common])
                diffs.append(np.sqrt((d ** 2).mean(0)))
        if diffs:
            rep[setting] = {"runs": len(names), "pairs": len(diffs),
                            "pairRmseAxisM": [round(float(v), 3) for v in np.mean(diffs, 0)]}
    result = {"schema": "poseye.path5-repeatability", "schemaVersion": 1, "truthChecked": False,
              "runs": summary, "repeatability": rep}
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
