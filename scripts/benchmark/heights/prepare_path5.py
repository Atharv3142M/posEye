#!/usr/bin/env python3
"""Geotag the first 14 s of Path5 (zenodo 17990832) at 2 fps from its SRT (absolute altitude).

python prepare_path5.py <Path5.srt> <frames dir> <out images dir> --seconds 14 --fps 2
Frame k (1-based) is at time (k-1)/fps. Lat, lon and abs_alt are linearly interpolated.
"""
import argparse
import re
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ExifTags

TIME = re.compile(r"(\d\d):(\d\d):(\d\d),(\d{3}) -->")


def parse(path):
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    out = []
    for blk in re.split(r"\n\s*\n", text.strip()):
        m = TIME.search(blk)
        la = re.search(r"latitude:\s*(-?[\d.]+)", blk)
        lo = re.search(r"longt?itude:\s*(-?[\d.]+)", blk)
        al = re.search(r"abs_alt:\s*(-?[\d.]+)", blk)
        if m and la and lo and al:
            t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000
            out.append((t, float(la.group(1)), float(lo.group(1)), float(al.group(1))))
    return np.array(sorted(out))


def dms(value):
    value = abs(value)
    deg = int(value)
    minutes_f = (value - deg) * 60
    minutes = int(minutes_f)
    seconds = Fraction(round((minutes_f - minutes) * 60 * 10000), 10000)
    return (Fraction(deg), Fraction(minutes), seconds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("srt", type=Path)
    ap.add_argument("frames", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seconds", type=float, default=14)
    ap.add_argument("--fps", type=float, default=2)
    a = ap.parse_args()
    rows = parse(a.srt)
    a.out.mkdir(parents=True, exist_ok=True)
    n = int(a.seconds * a.fps)
    for k in range(1, n + 1):
        f = a.frames / f"frames_{k:03d}.jpg"
        if not f.exists():
            continue
        t = (k - 1) / a.fps
        lat, lon, alt = (np.interp(t, rows[:, 0], rows[:, i]) for i in (1, 2, 3))
        img = Image.open(f).convert("RGB")
        exif = img.getexif()
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps[1] = "N" if lat >= 0 else "S"; gps[2] = dms(lat)
        gps[3] = "E" if lon >= 0 else "W"; gps[4] = dms(lon)
        gps[5] = 0; gps[6] = Fraction(round(abs(alt) * 1000), 1000)
        exif[ExifTags.IFD.GPSInfo] = gps
        img.save(a.out / f"img_{k:03d}.jpg", "JPEG", quality=92, exif=exif)
    print(f"wrote {len(list(a.out.glob('*.jpg')))} images to {a.out}")


if __name__ == "__main__":
    main()
