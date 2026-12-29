"""Run posEye's extraction and the pinned engine on one video, then measure the result.

python reconstruct.py video.mp4 video.SRT <new work dir> --fps 3 --movement 0.02 --preset balanced \
    [--reference images_30fps.txt] [--engine-arg=--end-with=opensfm]

Writes <work>/result.json. `--measure <work> <video> [images_30fps.txt]` reads the files again without a new run.
With --reference (COLMAP images.txt whose names are 30 fps time indexes, as in JB3D) it also reports how far the solved cameras are from the reference cameras.
"""
import argparse, json, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import result_schema  # noqa: E402

import cv2
import numpy as np

from orchestrator.presets import preset_options
from pipeline import extract
from pipeline.extract import ExtractConfig, extract_frames

IMAGE = "opendronemap/nodeodm@sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720"  # 3.6.2


def camera_centres(recon):
    out = {}
    for name, shot in recon["shots"].items():
        r = cv2.Rodrigues(np.array(shot["rotation"], float))[0]
        out[name] = -r.T @ np.array(shot["translation"], float)
    return out


def reference_centres(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        f = line.split()
        if line.startswith("#") or len(f) != 10:
            continue
        w, x, y, z = np.array(f[1:5], float) / np.linalg.norm(np.array(f[1:5], float))
        r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        out[int(Path(f[9]).stem)] = -r.T @ np.array(f[5:8], float)
    return out


def similarity_error(src, dst):
    """Distances left after the best scale, rotation and shift from src to dst (Umeyama)."""
    a, b = src - src.mean(0), dst - dst.mean(0)
    u, s, vt = np.linalg.svd(b.T @ a)
    d = np.diag([1, 1, np.sign(np.linalg.det(u @ vt))])
    scale = np.trace(np.diag(s) @ d) / (a * a).sum()
    return np.linalg.norm(b - scale * a @ (u @ d @ vt).T, axis=1), scale


def raster_cover(tif):
    """Mapped square metres, and the share of the mapped outline that is enclosed holes."""
    img = cv2.imread(str(tif), cv2.IMREAD_UNCHANGED)
    if img is None or img.ndim != 3 or img.shape[2] != 4:
        return None
    # A quarter scale is enough for area; the pixel size comes from the GeoTIFF scale tag.
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    px = Image.open(tif).tag_v2[33550][0]
    valid = (img[:, :, 3] > 0).astype(np.uint8)
    outline = np.zeros_like(valid)
    contours, _ = cv2.findContours(valid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(outline, contours, -1, 1, cv2.FILLED)
    return {"areaM2": round(float(valid.sum()) * px * px, 1), "holePercent": round(100 * (1 - valid.sum() / outline.sum()), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("srt", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--fps", type=float, default=3.0)
    ap.add_argument("--movement", type=float, default=ExtractConfig.min_movement)
    ap.add_argument("--keep", type=Path, help="JSON list of sample numbers to keep, to try a filter before writing it")
    ap.add_argument("--preset", default="balanced")
    ap.add_argument("--engine-arg", action="append", default=[])
    ap.add_argument("--reference", type=Path)
    a = ap.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True)

    idx = []  # 0-based sample number of every kept frame
    product_filter = extract.select_frames

    def select(scores, **kw):
        kept = [scores[i] for i in json.loads(a.keep.read_text())] if a.keep else product_filter(scores, **kw)
        number = {s.path: i for i, s in enumerate(scores)}
        idx.extend(number[s.path] for s in kept)
        return kept

    extract.select_frames = select
    t0 = time.monotonic()
    ex = extract_frames(ExtractConfig(a.video, a.work / "extract", a.srt, fps=a.fps, min_movement=a.movement))
    t1 = time.monotonic()
    project = a.work / "odm" / "code"
    project.mkdir(parents=True)
    (a.work / "extract" / "frames").rename(project / "images")
    args = []
    for o in preset_options(a.preset):
        args += [f"--{o['name']}"] if o["value"] == "true" else [f"--{o['name']}", o["value"]]
    args += [x for e in a.engine_arg for x in e.split("=", 1)]
    log = (a.work / "engine.log").open("w")
    # The peak is the container's own cgroup counter, read after the engine exits.
    script = 'bash /code/run.sh --project-path /datasets code "$@"; s=$?; cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes > /datasets/peak 2>/dev/null; exit $s'
    code = subprocess.run(["docker", "run", "--rm", "-v", f"{a.work / 'odm'}:/datasets", "--entrypoint", "bash", IMAGE,
                           "-c", script, "-", *args], stdout=log, stderr=log).returncode
    t2 = time.monotonic()

    res = {"video": a.video.name, "fps": a.fps, "minMovement": None if a.keep else a.movement, "keepList": a.keep and a.keep.name, "preset": a.preset, "engineArgs": args,
           "sampled": ex.raw_count, "blurred": ex.dropped_blur, "duplicates": ex.dropped_dup, "kept": len(ex.frames), "maxGapSeconds": round(max(np.diff(idx)) / a.fps, 2),
           "geotagged": ex.geotagged, "extractSeconds": round(t1 - t0), "engineSeconds": round(t2 - t1), "engineExit": code}
    (a.work / "run.json").write_text(json.dumps({"result": res, "keptSamples": idx}))
    measure(a.work, a.reference, video=a.video, engine_exit=code)


def measure(work, reference=None, video=None, engine_exit=None):
    """Read the engine's files again and write result.json. Needs no new run.

    `video` is the source file (for its hash) and `engine_exit` the engine's exit code.
    When omitted, the exit code is read from run.json.
    """
    run = json.loads((work / "run.json").read_text())
    res, idx = run["result"], run["keptSamples"]
    if engine_exit is None:
        engine_exit = res["engineExit"]
    project = work / "odm" / "code"
    peak = work / "odm" / "peak"
    if peak.exists() and peak.read_text().strip():
        res["enginePeakGB"] = round(int(peak.read_text()) / 2**30, 2)
    recon = project / "opensfm" / "reconstruction.topocentric.json"
    if recon.exists():
        parts = json.loads(recon.read_text())
        parts.sort(key=lambda r: -len(r["shots"]))
        res["aligned"] = sum(len(r["shots"]) for r in parts)
        res["components"] = len(parts)
        res["sparsePoints"] = sum(len(r["points"]) for r in parts)
        shots = parts[0]["shots"]
        centres = camera_centres(parts[0])
        named = [n for n in centres if shots[n].get("gps_position")]
        if len(named) > 2:
            # "aligned" also counts cameras placed far from where the drone was, so compare with its GPS.
            err, _ = similarity_error(np.array([centres[n] for n in named]), np.array([shots[n]["gps_position"] for n in named]))
            res["gps"] = {"rmseM": round(float(np.sqrt((err**2).mean())), 2), "maxM": round(float(err.max()), 2)}
        if reference:
            ref = reference_centres(reference)
            pairs = []
            for name, c in centres.items():
                k = round(idx[int(Path(name).stem.split("_")[1]) - 1] / res["fps"] * 30)
                if k in ref:
                    pairs.append((c, ref[k]))
            err, scale = similarity_error(np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs]))
            res["reference"] = {"cameras": len(pairs), "rmseM": round(float(np.sqrt((err**2).mean())), 3),
                                "maxM": round(float(err.max()), 3), "scale": round(float(scale), 5)}
    stats = project / "opensfm" / "stats" / "stats.json"
    if stats.exists():
        r = json.loads(stats.read_text())["reconstruction_statistics"]
        res["reprojectionErrorPx"] = round(r["reprojection_error_pixels"], 3)
        res["averageTrackLength"] = round(r["average_track_length"], 2)
    ortho = project / "odm_orthophoto" / "odm_orthophoto.tif"
    if ortho.exists():
        res["orthophoto"] = raster_cover(ortho)
        import validate_gis  # needs rasterio, which bundles GDAL
        res["gis"] = {"orthophoto": validate_gis.report(ortho)}
    laz = project / "odm_georeferencing" / "odm_georeferenced_model.laz"
    if laz.exists():
        head = laz.open("rb").read(255)
        res["densePoints"] = int.from_bytes(head[247:255] if head[25] >= 4 else head[107:111], "little")
    res.update(result_schema.provenance(video, sys.argv, IMAGE, work))
    res["outcome"] = result_schema.outcome(engine_exit, ortho.exists())
    text = result_schema.dumps(res)
    (work / "result.json").write_text(text)
    print(text)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--measure"]:
        # --measure <work> <video> [images_30fps.txt]: the video is needed for its hash in the provenance.
        measure(Path(sys.argv[2]), Path(sys.argv[4]) if len(sys.argv) > 4 else None, video=Path(sys.argv[3]))
    else:
        main()
