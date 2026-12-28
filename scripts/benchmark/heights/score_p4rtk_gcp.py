#!/usr/bin/env python3
"""Score a real run against the surveyed GCPs of the Phantom 4 RTK record (zenodo 23249633).

For each surveyed GCP (UTM 52N, absolute Z), take the median height of the engine's sparse points
within 1.5 m in the engine's topocentric frame. The residual is model height minus surveyed Z.
The take-off datum is unknown, so one constant offset is fitted and reported; the scatter and the
plane tilt after that offset are the comparison between settings. Camera positions are also
compared with the RTK positions and the relative altitude, the same way as the synthetic study.

python score_p4rtk_gcp.py <run dir> <gcps_utm52n.csv> <telemetry_rows.json> --out result.json
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
from pyproj import Transformer

GROUND_M = 117.2  # the value used to geotag the frames (mean surveyed GCP Z)


def ll_to_enu_factors(lat_deg):
    a, e2 = 6378137.0, 0.00669437999014
    s = math.sin(math.radians(lat_deg)) ** 2
    m = math.radians(1) * a * (1 - e2) / (1 - e2 * s) ** 1.5
    n = math.radians(1) * a * math.cos(math.radians(lat_deg)) / math.sqrt(1 - e2 * s)
    return m, n


def camera_centre(shot):
    import cv2
    r = cv2.Rodrigues(np.array(shot["rotation"], float))[0]
    return -r.T @ np.array(shot["translation"], float)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("gcps", type=Path)
    ap.add_argument("rows", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    topo = json.loads((a.run / "odm/code/opensfm/reconstruction.topocentric.json").read_text())[0]
    ref = topo["reference_lla"]
    to_ll = Transformer.from_crs("EPSG:32652", "EPSG:4326", always_xy=True)
    m_lat, n_lon = ll_to_enu_factors(ref["latitude"])

    gcps = list(csv.DictReader(a.gcps.open()))
    pts = np.array([p["coordinates"] for p in topo["points"].values()])
    rows = []
    for g in gcps:
        lon, lat = to_ll.transform(float(g["X"]), float(g["Y"]))
        e = (lon - ref["longitude"]) * n_lon
        n = (lat - ref["latitude"]) * m_lat
        d = np.hypot(pts[:, 0] - e, pts[:, 1] - n)
        near = pts[d < 1.5]
        if len(near) < 3:
            rows.append({"id": g["id"], "points": len(near), "residualM": None})
            continue
        model_z = float(np.median(near[:, 2]))
        rows.append({"id": g["id"], "e": e, "n": n, "points": len(near),
                     "surveyedZ": float(g["Z"]), "residualM": model_z - float(g["Z"])})
    ok = [r for r in rows if r.get("residualM") is not None]
    res = np.array([r["residualM"] for r in ok])
    E = np.array([r["e"] for r in ok]); N = np.array([r["n"] for r in ok])
    offset = float(res.mean())
    after = res - offset
    A = np.column_stack([np.ones_like(E), E - E.mean(), N - N.mean()])
    coef, *_ = np.linalg.lstsq(A, after, rcond=None)
    # camera check: solved positions against RTK (horizontal) and GROUND+H (vertical)
    rtk = {int(k): v for k, v in json.loads(a.rows.read_text()).items()}
    shots = topo["shots"]
    cam = []
    for name, shot in shots.items():
        k = int(name[1:4])  # f001 -> second 0
        lon, lat, h = rtk[k - 1]
        e = (lon - ref["longitude"]) * n_lon
        n = (lat - ref["latitude"]) * m_lat
        c = camera_centre(shot)
        cam.append([c[0] - e, c[1] - n, c[2] - (GROUND_M + h)])
    cam = np.array(cam)
    result = {
        "run": a.run.name,
        "gcpsUsed": len(ok), "gcpsSurveyed": len(gcps),
        "gcpRows": rows,
        "gcpOffsetFittedM": round(offset, 4),
        "gcpScatterAfterOffsetM": round(float(after.std()), 4),
        "gcpTiltMmPerM": {"east": round(float(coef[1]) * 1000, 2), "north": round(float(coef[2]) * 1000, 2)},
        "cameraVsRtkHorizontalMeanM": [round(float(v), 3) for v in cam[:, :2].mean(0)],
        "cameraVsRtkHorizontalStdM": [round(float(v), 3) for v in cam[:, :2].std(0)],
        "cameraVsRelativeAltMeanM": round(float(cam[:, 2].mean()), 3),
        "cameraVsRelativeAltStdM": round(float(cam[:, 2].std()), 3),
    }
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "gcpRows"}, indent=2))


if __name__ == "__main__":
    main()
