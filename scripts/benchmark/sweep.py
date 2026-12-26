"""Compare duplicate-filter settings on one video without running the engine.

Extracts the stills once, exactly as posEye does, scores them once, then replays the filter for
each minimum movement. 0 switches the filter off. Prints one JSON object.

python sweep.py video.mp4 video.SRT <work dir> --fps 3 --movements 0 0.01 0.02 0.03
"""
import argparse, json, math
from pathlib import Path

import numpy as np

from pipeline.extract import _run_ffmpeg
from pipeline.ffmpeg import resolve_ffmpeg
from pipeline.filters import image_movement, score_frames, select_frames
from pipeline.srt import parse_srt, sample_at


def positions(srt, times):
    """East/north metres from the first fix; None where the telemetry has no position."""
    samples = parse_srt(srt)
    fixes = [sample_at(samples, t) for t in times]
    lat0, lon0 = next((f.latitude, f.longitude) for f in fixes if f)
    k = math.cos(math.radians(lat0)) * 111320
    return [((f.longitude - lon0) * k, (f.latitude - lat0) * 110574) if f else None for f in fixes]


def spacing(pos, idx):
    return [math.dist(pos[a], pos[b]) for a, b in zip(idx, idx[1:]) if pos[a] and pos[b]]


def raw_scores(video, work, fps):
    raw = work / f"raw_{video.stem}_{fps:g}fps"
    if not raw.is_dir():
        raw.mkdir(parents=True)
        _run_ffmpeg(resolve_ffmpeg(), video, raw / "frame_%06d.jpg", fps, 92)
    return score_frames(sorted(raw.glob("frame_*.jpg")))


def kept_indexes(video, work, fps, movement, blur_threshold=40.0, scores=None):
    """Which sampled stills posEye keeps, as 0-based sample numbers."""
    scores = scores or raw_scores(video, work, fps)
    index = {s.path: i for i, s in enumerate(scores)}
    return [index[s.path] for s in select_frames(scores, blur_threshold=blur_threshold, min_movement=movement)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("srt", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--fps", type=float, default=3.0)
    ap.add_argument("--blur-threshold", type=float, default=40.0)
    ap.add_argument("--movements", type=float, nargs="+", default=[0, 0.01, 0.02, 0.03])
    a = ap.parse_args()

    scores = raw_scores(a.video, a.work, a.fps)
    pos = positions(a.srt, [i / a.fps for i in range(len(scores))])
    step = [m for x, y in zip(scores, scores[1:]) if (m := image_movement(x.thumb, y.thumb)) is not None]
    moved = spacing(pos, range(len(scores)))
    rows = []
    for d in a.movements:
        kept = kept_indexes(a.video, a.work, a.fps, d, a.blur_threshold, scores)
        gaps = [(y - x) / a.fps for x, y in zip(kept, kept[1:])] or [0]
        m = spacing(pos, kept) or [0]
        rows.append({
            "minMovement": d, "kept": len(kept),
            "gapSeconds": {"median": round(float(np.median(gaps)), 2), "max": round(max(gaps), 2)},
            "metresBetweenFrames": {"median": round(float(np.median(m)), 2), "p95": round(float(np.percentile(m, 95)), 2), "max": round(max(m), 2)},
        })
    print(json.dumps({
        "video": a.video.name, "fps": a.fps, "sampled": len(scores),
        "blurred": sum(s.sharpness < a.blur_threshold for s in scores),
        "neighbourMovement": dict(zip(("p10", "median", "p90"), np.round(np.percentile(step, [10, 50, 90]), 4).tolist())),
        "neighbourMetres": dict(zip(("p10", "median", "p90"), np.round(np.percentile(moved, [10, 50, 90]), 2).tolist())),
        "filters": rows,
    }, indent=1))


if __name__ == "__main__":
    main()
