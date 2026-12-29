"""Build the small versioned CI fixture: synthetic-small.

It is text only, so CI can test the height benchmark with no footage and no engine.
Input: truth.json from `synthetic_flights.py make --terrain flat --gps-noise 0 --seed 1`.

    python make_fixture.py <truth.json> <fixture dir>

Writes truth.json, runs/good and runs/bent (shots.geojson and telemetry.srt each),
manifest.json (poseye.height-benchmark-manifest v1) and fixture.json, which lists the
SHA-256 of every file. "good" agrees with the surveyed truth to the millimetre. "bent"
alternates +1 m and -1 m, a spread of about 1 m, so the scorer must label it BAD.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

VERSION = 1
BASE_EPOCH = 1798452000.0          # 2026-12-28 10:00:00 UTC
ABS_BASE = 150.0                   # absolute altitude of world z = 0, as in synthetic_flights.py
BENT_M = 1.0


def srt_text(times, lats, lons, alts):
    import datetime as dt
    blocks = []
    for i, (t, la, lo, al) in enumerate(zip(times, lats, lons, alts), start=1):
        stamp = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        blocks.append(f"{i}\n00:00:{i - 1:02d},000 --> 00:00:{i - 1:02d},900\n"
                      f"[iso : 100] [shutter : 1/500.0] [fnum : 280] [ev : 0] [ct : 5500] "
                      f"[color_md : default] [focal_len : 24.00]\n"
                      f"{stamp},000 [latitude: {la:.8f}] [longitude: {lo:.8f}] [rel_alt: 0.000 abs_alt: {al:.3f}]\n")
    return "\n".join(blocks)


def shots(truth, offsets):
    features = []
    for i, fr in enumerate(truth["frames"]):
        x, y, z = fr["true"]
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [x, y]},
            "properties": {"name": fr["image"], "capture_time": BASE_EPOCH + i,
                           "translation": [x, y, ABS_BASE + z + offsets[i]]},
        })
    return {"type": "FeatureCollection", "features": features}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, text: str) -> None:
    """Write LF bytes on every platform. Text mode would write CRLF on Windows and change the hashes."""
    path.write_bytes(text.encode("utf-8"))


def build(truth_path: Path, out: Path) -> None:
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(truth_path, out / "truth.json")
    n = len(truth["frames"])
    times = [BASE_EPOCH + i for i in range(n)]
    lats = [51.5 + 0.0 for _ in range(n)]
    lons = [-4.1 + 0.0 for _ in range(n)]
    alts = [ABS_BASE + fr["given"][2] for fr in truth["frames"]]
    srt = srt_text(times, lats, lons, alts)
    zeros = [0.0] * n
    bent = [BENT_M if i % 2 == 0 else -BENT_M for i in range(n)]
    for name, offs in (("good", zeros), ("bent", bent)):
        d = out / "runs" / name
        d.mkdir(parents=True, exist_ok=True)
        _write(d / "shots.geojson", json.dumps(shots(truth, offs), indent=1) + "\n")
        _write(d / "telemetry.srt", srt)
    manifest = {
        "schema": "poseye.height-benchmark-manifest", "schemaVersion": 1,
        "dataset": {"name": "synthetic-small (rendered flat terrain, exact GPS)",
                    "source": "scripts/benchmark/heights/synthetic_flights.py, seed 1, GPS noise 0; not real footage",
                    "truthAvailable": True},
        "runs": [
            {"id": "syn-good", "folder": "runs/good", "clip": "synthetic-small", "frames": n,
             "options": [], "family": "synthetic", "claimedLabel": "GOOD"},
            {"id": "syn-bent", "folder": "runs/bent", "clip": "synthetic-small", "frames": n,
             "options": [], "family": "synthetic", "claimedLabel": "BAD"},
        ],
    }
    _write(out / "manifest.json", json.dumps(manifest, indent=1) + "\n")
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != "fixture.json")
    _write(out / "fixture.json", json.dumps({
        "schema": "poseye.benchmark-fixture", "schemaVersion": VERSION, "name": "synthetic-small",
        "files": {f: sha256(out / f) for f in files}}, indent=1) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    build(Path(sys.argv[1]), Path(sys.argv[2]))
