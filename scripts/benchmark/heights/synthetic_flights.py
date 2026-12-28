#!/usr/bin/env python3
"""Synthetic flights with exactly known camera positions.

These images are rendered, not real footage. They test what GPS agreement cannot:
the true height error of the solved cameras. Terrain is a height function with a
random texture; cameras look straight down along a line. Each frame gets EXIF GPS
from the true pose plus controlled noise, which is what the engine sees.

    python synthetic_flights.py make <out dir> --terrain flat|mixed --gps-noise 0|1.5 --seed 1
    python synthetic_flights.py score <out dir> <engine reconstruction.json> --out result.json

`make` writes <out>/images/*.jpg (EXIF GPS), <out>/truth.json (true and given positions).
`score` aligns the solved camera centres to the true ones with one similarity transform and
reports the residual. It does not use the GPS given to the engine.
"""
import argparse
import json
import math
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ExifTags

LAT0, LON0 = 51.5, -4.1        # origin of the synthetic site (only sets the GPS numbers)
_A, _E2 = 6378137.0, 0.00669437999014
_S = math.sin(math.radians(LAT0)) ** 2
M_PER_DEG_LAT = math.radians(1) * _A * (1 - _E2) / (1 - _E2 * _S) ** 1.5    # meridian radius
M_PER_DEG_LON = math.radians(1) * _A * math.cos(math.radians(LAT0)) / math.sqrt(1 - _E2 * _S)
ABS_BASE = 150.0               # absolute altitude of world z = 0, as in the Path5 flight
WORLD_M = 200.0                # side of the square site, metres
W, H, F = 960, 720, 800.0      # image size and focal length, pixels
ALT_ABOVE_GROUND = 60.0
FRAMES = 30
SPACING_M = 4.0
Y_TRACK = 100.0
TEX_PX = 1024


def ground_height(x, y, terrain):
    if terrain == "flat":
        return np.zeros_like(x)
    # Mixed relief: broad hills plus smaller undulation, 0 to about 14 m over the site.
    h = 7.0 * np.exp(-((x - 70) ** 2 + (y - 120) ** 2) / (2 * 35.0 ** 2))
    h += 5.0 * np.exp(-((x - 150) ** 2 + (y - 60) ** 2) / (2 * 28.0 ** 2))
    h += 1.5 * np.sin(x / 13.0) * np.cos(y / 17.0)
    return h


def make_texture(seed):
    rng = np.random.default_rng(seed)
    tex = np.zeros((TEX_PX, TEX_PX), np.float32)
    for sigma, amp in ((2.0, 1.0), (6.0, 0.7), (18.0, 0.5)):
        n = rng.standard_normal((TEX_PX, TEX_PX)).astype(np.float32)
        tex += amp * cv2.GaussianBlur(n, (0, 0), sigma)
    tex = (tex - tex.min()) / (tex.max() - tex.min())
    return (tex * 230 + 15).astype(np.uint8)


def render(tex, terrain, centre):
    """Nadir image of the terrain from camera centre (x, y, z), by ray-heightfield intersection."""
    cx, cy, cz = centre
    u, v = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
    d_cam = np.stack([(u - W / 2) / F, (v - H / 2) / F, np.ones_like(u)], -1)
    # Camera X -> world +x, camera Y -> world -y, camera Z -> world -z (looking down).
    d = d_cam * np.array([1.0, -1.0, -1.0])
    t = np.full(u.shape, cz - float(ground_height(np.array(cx), np.array(cy), terrain)))
    for _ in range(5):
        px = cx + t * d[..., 0]
        py = cy + t * d[..., 1]
        hz = ground_height(px, py, terrain)
        t = (cz - hz) / (-d[..., 2])
    px = cx + t * d[..., 0]
    py = cy + t * d[..., 1]
    map_x = (px / WORLD_M * (TEX_PX - 1)).astype(np.float32)
    map_y = (py / WORLD_M * (TEX_PX - 1)).astype(np.float32)
    img = cv2.remap(tex, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return img


def dms(value):
    value = abs(value)
    deg = int(value)
    minutes_f = (value - deg) * 60
    minutes = int(minutes_f)
    seconds = Fraction(round((minutes_f - minutes) * 60 * 10000), 10000)
    return (Fraction(deg), Fraction(minutes), seconds)


def write_jpeg(path, gray, lat, lon, alt):
    img = Image.fromarray(gray, "L").convert("RGB")
    exif = img.getexif()
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    gps[1] = "N" if lat >= 0 else "S"
    gps[2] = dms(lat)
    gps[3] = "E" if lon >= 0 else "W"
    gps[4] = dms(lon)
    gps[5] = 0
    gps[6] = Fraction(round(abs(alt) * 1000), 1000)
    exif[ExifTags.IFD.GPSInfo] = gps
    img.save(path, "JPEG", quality=92, exif=exif)


def pose_list():
    xs = [40.0 + SPACING_M * i for i in range(FRAMES)]
    return [(x, Y_TRACK) for x in xs]


def make(args):
    out = args.out
    (out / "images").mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed + 1000)
    tex = make_texture(args.seed)
    truth = {"terrain": args.terrain, "gpsNoiseM": args.gps_noise, "seed": args.seed,
             "focalPx": F, "imageSize": [W, H], "frames": []}
    for i, (x, y) in enumerate(pose_list()):
        z_ground = float(ground_height(np.array(x), np.array(y), args.terrain))
        z_true = z_ground + ALT_ABOVE_GROUND
        noise = rng.standard_normal(3) * args.gps_noise
        gx, gy, gz = x + noise[0], y + noise[1], z_true + noise[2]
        name = f"img_{i:03d}.jpg"
        gray = render(tex, args.terrain, (x, y, z_true))
        lat = LAT0 + gy / M_PER_DEG_LAT
        lon = LON0 + gx / M_PER_DEG_LON
        write_jpeg(out / "images" / name, gray, lat, lon, ABS_BASE + gz)
        truth["frames"].append({"image": name, "true": [x, y, z_true], "given": [gx, gy, gz]})
    (out / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    print(f"wrote {FRAMES} images to {out / 'images'}")


def similarity(src, dst):
    """Umeyama: scale s, rotation R, shift t with dst ~ s R src + t."""
    mu_s, mu_d = src.mean(0), dst.mean(0)
    a, b = src - mu_s, dst - mu_d
    u, s, vt = np.linalg.svd(b.T @ a / len(src))
    d = np.diag([1, 1, np.sign(np.linalg.det(u @ vt))])
    rot = u @ d @ vt
    var = (a * a).sum() / len(src)
    scale = float(np.trace(np.diag(s) @ d) / var)
    shift = mu_d - scale * rot @ mu_s
    return scale, rot, shift


def topo_centre(shot):
    r = cv2.Rodrigues(np.array(shot["rotation"], float))[0]
    return -r.T @ np.array(shot["translation"], float)


def camera_centres(recon):
    out = {}
    for name, shot in recon["shots"].items():
        out[name] = topo_centre(shot)
    return out


def score(args):
    truth = json.loads((args.out / "truth.json").read_text())
    recon = json.loads(args.recon.read_text())
    solved = camera_centres(recon if isinstance(recon, dict) and "shots" in recon else recon[0])
    rows = [f for f in truth["frames"] if f["image"] in solved]
    if len(rows) < 4:
        raise SystemExit(f"only {len(rows)} truth cameras were solved")
    given = np.array([f["given"] for f in rows])
    dst = np.array([f["true"] for f in rows])
    # Unaligned: the engine's own topocentric frame (ENU metres from its reference point).
    topo = json.loads(args.topo.read_text())[0]
    ref = topo["reference_lla"]
    ref_x = (ref["longitude"] - LON0) * M_PER_DEG_LON
    ref_y = (ref["latitude"] - LAT0) * M_PER_DEG_LAT
    # Truth in the same ENU frame: east, north from the reference point; up = absolute altitude
    # (the reference altitude is 0 m, so up = ABS_BASE + world z).
    truth_enu = np.column_stack([dst[:, 0] - ref_x, dst[:, 1] - ref_y, ABS_BASE + dst[:, 2]])
    solved_enu = np.array([topo_centre(topo["shots"][f["image"]]) for f in rows])
    off = solved_enu - truth_enu
    spread_t = truth_enu - truth_enu.mean(0)
    spread_s = solved_enu - solved_enu.mean(0)
    unaligned_scale = float((spread_s * spread_t).sum() / (spread_t * spread_t).sum())
    zx = truth_enu[:, 0] - truth_enu[:, 0].mean()
    tilt_z = float((zx * (off[:, 2] - off[:, 2].mean())).sum() / (zx * zx).sum())
    # Aligned: one similarity transform, which measures shape only.
    src = np.array([solved[f["image"]] for f in rows])
    scale, rot, shift = similarity(src, dst)
    aligned = (scale * (rot @ src.T)).T + shift
    err = aligned - dst
    # tilt: linear trend of the vertical error across the track
    x = dst[:, 0] - dst[:, 0].mean()
    slope = float((x * (err[:, 2] - err[:, 2].mean())).sum() / (x * x).sum()) if (x * x).sum() > 0 else 0.0
    # GPS given to the engine against truth (the noise the engine saw)
    gps_err = given - dst
    result = {
        "solvedCameras": len(rows), "frames": len(truth["frames"]),
        "terrain": truth["terrain"], "gpsNoiseM": truth["gpsNoiseM"],
        "unaligned": {
            "offsetMeanM": [round(float(v), 4) for v in off.mean(0)],
            "rmse3dM": round(float(np.sqrt((off ** 2).sum(1).mean())), 4),
            "rmseZM": round(float(np.sqrt((off[:, 2] ** 2).mean())), 4),
            "tiltZMmPerM": round(tilt_z * 1000, 2),
            "scale": round(unaligned_scale, 6),
        },
        "aligned": {"scale": round(scale, 6)},
        "scale": round(scale, 6),
        "rmse3dM": round(float(np.sqrt((err ** 2).sum(1).mean())), 3),
        "rmseZM": round(float(np.sqrt((err[:, 2] ** 2).mean())), 3),
        "maxAbsZM": round(float(np.abs(err[:, 2]).max()), 3),
        "tiltMmPerM": round(slope * 1000, 2),
        "gpsRmseZM": round(float(np.sqrt((gps_err[:, 2] ** 2).mean())), 3),
        "gpsRmse3dM": round(float(np.sqrt((gps_err ** 2).sum(1).mean())), 3),
        "alignedPositions": [[round(float(v), 3) for v in p] for p in aligned],
    }
    args.out_json.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "alignedPositions"}, indent=2))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("out", type=Path)
    m.add_argument("--terrain", choices=["flat", "mixed"], required=True)
    m.add_argument("--gps-noise", type=float, default=0.0)
    m.add_argument("--seed", type=int, default=1)
    s = sub.add_parser("score")
    s.add_argument("out", type=Path)
    s.add_argument("recon", type=Path, help="opensfm reconstruction.json")
    s.add_argument("topo", type=Path, help="opensfm reconstruction.topocentric.json")
    s.add_argument("--out-json", type=Path, required=True)
    a = ap.parse_args()
    a.out = a.out.resolve()
    if a.cmd == "make":
        make(a)
    else:
        a.recon = a.recon.resolve()
        a.topo = a.topo.resolve()
        score(a)


if __name__ == "__main__":
    main()
