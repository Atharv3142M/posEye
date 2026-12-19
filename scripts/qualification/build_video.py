"""Assemble Helenenschacht stills into a nadir 'flight video' plus a DJI-style SRT.

Each still is held for HOLD seconds at 30 fps, scaled by SCALE. The SRT carries one cue per
still with that still's own EXIF GPS (lat, lon, absolute altitude) and capture time, so the
telemetry posEye injects is the camera's real position, not a guess.
"""
import subprocess, sys
from datetime import datetime
from pathlib import Path
import piexif

SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
HOLD, SCALE = 1.0, 0.5
OUT.mkdir(parents=True, exist_ok=True)
stills = sorted(SRC.glob("MAX_*.JPG"))


def deg(v, ref):
    d = sum(n / den / 60**i for i, (n, den) in enumerate(v))
    return -d if ref in (b"S", b"W") else d


def ts(sec):
    ms = int(round(sec * 1000))
    return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"


cues, listing = [], []
for i, p in enumerate(stills):
    ex = piexif.load(str(p))
    g = ex["GPS"]
    lat = deg(g[piexif.GPSIFD.GPSLatitude], g[piexif.GPSIFD.GPSLatitudeRef])
    lon = deg(g[piexif.GPSIFD.GPSLongitude], g[piexif.GPSIFD.GPSLongitudeRef])
    n, d = g[piexif.GPSIFD.GPSAltitude]
    alt = n / d
    when = datetime.strptime(ex["Exif"][piexif.ExifIFD.DateTimeOriginal].decode(), "%Y:%m:%d %H:%M:%S")
    cues.append(
        f"{i+1}\n{ts(i*HOLD)} --> {ts((i+1)*HOLD)}\n<font size=\"28\">FrameCnt: {i+1}, DiffTime: {int(HOLD*1000)}ms\n"
        f"{when:%Y-%m-%d %H:%M:%S}.000\n[latitude: {lat:.8f}] [longitude: {lon:.8f}] [rel_alt: 0.000 abs_alt: {alt:.3f}]</font>\n"
    )
    listing.append(f"file '{p.resolve()}'\nduration {HOLD}\n")
listing.append(f"file '{stills[-1].resolve()}'\n")  # concat demuxer needs the last entry repeated
(OUT / "concat.txt").write_text("".join(listing))
(OUT / "flight.SRT").write_text("\n".join(cues), encoding="utf-8")
subprocess.run(
    ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(OUT / "concat.txt"),
     "-vf", f"scale=iw*{SCALE}:ih*{SCALE},fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
     "-movflags", "+faststart", str(OUT / "flight.mp4")],
    check=True,
)
print(len(stills), "stills ->", OUT / "flight.mp4")
