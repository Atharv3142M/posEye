#!/usr/bin/env python3
"""Geotag the first 60 s of the Phantom 4 RTK record (zenodo 23249633) for the engine.

Frames come from `ffmpeg -t 60 -vf fps=1` (frame k is second k-1). Each frame gets the RTK
latitude and longitude of the same second. The telemetry gives height only relative to take-off
(H), so EXIF altitude = surveyed ground height at the GCPs (mean of the GCP file's Z) + H. The
take-off datum is unknown, so a constant height offset remains; the scorer fits and reports it.

python prepare_p4rtk.py <telemetry rows json> <frames dir> <out images dir> --ground 117.2
"""
import argparse
import json
from fractions import Fraction
from pathlib import Path

from PIL import Image, ExifTags


def dms(value):
    value = abs(value)
    deg = int(value)
    minutes_f = (value - deg) * 60
    minutes = int(minutes_f)
    seconds = Fraction(round((minutes_f - minutes) * 60 * 10000), 10000)
    return (Fraction(deg), Fraction(minutes), seconds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", type=Path)
    ap.add_argument("frames", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--ground", type=float, required=True)
    a = ap.parse_args()
    rows = {int(k): v for k, v in json.loads(a.rows.read_text()).items()}
    a.out.mkdir(parents=True, exist_ok=True)
    for frame in sorted(a.frames.glob("f*.jpg")):
        k = int(frame.stem[1:])
        lon, lat, h = rows[k - 1]
        img = Image.open(frame).convert("RGB")
        exif = img.getexif()
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps[1] = "N" if lat >= 0 else "S"
        gps[2] = dms(lat)
        gps[3] = "E" if lon >= 0 else "W"
        gps[4] = dms(lon)
        gps[5] = 0
        gps[6] = Fraction(round(abs(a.ground + h) * 1000), 1000)
        exif[ExifTags.IFD.GPSInfo] = gps
        img.save(a.out / frame.name, "JPEG", quality=92, exif=exif)
    print(f"wrote {len(list(a.out.glob('*.jpg')))} images to {a.out}")


if __name__ == "__main__":
    main()
