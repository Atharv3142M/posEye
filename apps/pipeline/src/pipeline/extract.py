from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from pipeline.errors import ExtractCanceledError, ExtractError, FfmpegUnavailable, MaskingFailed, NotEnoughFrames
from pipeline.exif import write_gps_exif
from pipeline.ffmpeg import resolve_ffmpeg
from pipeline.filters import select_frames, score_frames
from pipeline.probe import ffmpeg_version, probe_video, video_timing
from pipeline.srt import MatchStats, describe, parse_srt, sample_at

ProgressCb = Callable[[str, float, str], None]


@dataclass
class ExtractConfig:
    video_path: Path
    output_dir: Path
    srt_path: Path | None = None
    fps: float = 3.0
    blur_threshold: float = 40.0
    min_movement: float = 0.02
    min_retained_frames: int = 8
    jpeg_quality: int = 92
    generate_masks: bool = False


@dataclass
class ExtractResult:
    frames: list[Path]
    geotagged: int
    dropped_blur: int
    dropped_dup: int
    raw_count: int
    mask_paths: list[Path] = field(default_factory=list)
    duration_s: float | None = None
    source_fps: float | None = None
    width: int | None = None
    height: int | None = None
    match_stats: dict = field(default_factory=dict)
    capture_start: str | None = None
    capture_end: str | None = None
    telemetry_start: str | None = None
    telemetry_end: str | None = None
    first_frame_timestamp: str | None = None
    last_frame_timestamp: str | None = None
    video_creation_time: str | None = None

    def as_dict(self) -> dict:
        data = {
            "rawFrames": self.raw_count,
            "retainedFrames": len(self.frames),
            "droppedBlur": self.dropped_blur,
            "droppedDuplicates": self.dropped_dup,
            "geotaggedFrames": self.geotagged,
            "masksGenerated": len(self.mask_paths),
            "duration": self.duration_s,
            "fps": self.source_fps,
            "resolution": f"{self.width}x{self.height}" if self.width and self.height else None,
        }
        if self.capture_start:
            data["captureStart"] = self.capture_start
        if self.capture_end:
            data["captureEnd"] = self.capture_end
        if self.first_frame_timestamp:
            data["firstFrameTimestamp"] = self.first_frame_timestamp
        if self.last_frame_timestamp:
            data["lastFrameTimestamp"] = self.last_frame_timestamp
        if self.telemetry_start:
            data["telemetryStart"] = self.telemetry_start
        if self.telemetry_end:
            data["telemetryEnd"] = self.telemetry_end
        if self.video_creation_time:
            data["videoCreationTime"] = self.video_creation_time
        if self.match_stats:
            data.update(self.match_stats)
        return data


def _emit(cb: ProgressCb | None, stage: str, pct: float, message: str) -> None:
    if cb:
        cb(stage, pct, message)


def _discard_work_dirs(out: Path) -> None:
    """Remove only the raw/ and frames/ folders this pipeline creates under out, never other files the caller placed there.

    out itself is removed only if it is empty afterwards.
    """
    for name in ("raw", "frames"):
        shutil.rmtree(out / name, ignore_errors=True)
    try:
        out.rmdir()
    except OSError:
        pass


def _run_ffmpeg(
    ffmpeg: str,
    video: Path,
    pattern: Path,
    fps: float,
    quality: int,
    progress: ProgressCb | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> None:
    qscale = max(2, min(10, round((100 - quality) / 10)))
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video),
        "-vf",
        # The default rounding takes each still from half an interval later than the time used for its GPS.
        f"fps={fps}:round=up",
        "-qscale:v",
        str(qscale),
        str(pattern),
    ]
    _emit(progress, "extracting", 8.0, f"Running FFmpeg: extracting stills at {fps} fps...")
    # stderr goes to a temp file, not a pipe: nothing reads a pipe while we poll, so a full buffer would block ffmpeg forever.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as err_file:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err_file)
        try:
            while True:
                if should_stop and should_stop():
                    try:
                        proc.terminate()
                        proc.wait(timeout=2.0)
                    except Exception:
                        try:
                            proc.kill()
                            proc.wait(timeout=1.0)
                        except Exception:
                            pass
                    raise ExtractCanceledError("Extraction canceled during FFmpeg processing")

                try:
                    ret = proc.wait(timeout=0.15)
                    break
                except subprocess.TimeoutExpired:
                    continue

            err_file.seek(0)
            stderr = err_file.read()
            if ret != 0:
                raise ExtractError(stderr.strip() or "ffmpeg failed to extract frames")
        except ExtractCanceledError:
            raise
        except Exception:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            raise


def extract_frames(
    config: ExtractConfig,
    progress: ProgressCb | None = None,
    should_stop: Callable[[], bool] | None = None,
    record: dict | None = None,
) -> ExtractResult:
    """record, when given, is filled step by step, so it still tells what happened if extraction fails."""
    video = config.video_path.resolve()
    if not video.is_file():
        raise ExtractError(f"Video not found: {video}")

    out = config.output_dir.resolve()
    raw_dir = out / "raw"
    keep_dir = out / "frames"
    _discard_work_dirs(out)
    raw_dir.mkdir(parents=True, exist_ok=True)
    keep_dir.mkdir(parents=True, exist_ok=True)

    try:
        ffmpeg = resolve_ffmpeg()
    except FileNotFoundError as exc:
        raise FfmpegUnavailable(str(exc)) from exc

    if should_stop and should_stop():
        _discard_work_dirs(out)
        raise ExtractCanceledError("Extraction canceled")

    info = probe_video(video)
    _emit(progress, "validating", 3.0, f"Validated video container: {info.width}x{info.height} @ {info.fps:.1f} fps")
    if record is not None:
        record["ffmpeg"] = ffmpeg_version(ffmpeg)
        record["video"] = {
            "durationS": info.duration_s, "width": info.width, "height": info.height, "rotation": info.rotation,
            "creationTime": info.creation_time.isoformat() if info.creation_time else None, **video_timing(video, should_stop),
        }
    _emit(progress, "extracting", 6.0, f"Extracting stills from {video.name}...")

    try:
        _run_ffmpeg(
            ffmpeg,
            video,
            raw_dir / "frame_%06d.jpg",
            config.fps,
            config.jpeg_quality,
            progress=progress,
            should_stop=should_stop,
        )
    except ExtractCanceledError:
        _discard_work_dirs(out)
        raise

    if should_stop and should_stop():
        _discard_work_dirs(out)
        raise ExtractCanceledError("Extraction canceled")

    raw_paths = sorted(raw_dir.glob("frame_*.jpg"))
    if not raw_paths:
        _discard_work_dirs(out)
        raise ExtractError("No frames were extracted from the video")

    total_raw = len(raw_paths)
    _emit(progress, "filtering", 15.0, f"Extracted {total_raw} raw frames. Scoring sharpness and movement...")

    def on_filter_tick(curr: int, total: int):
        if should_stop and should_stop():
            return
        pct = 15.0 + (curr / total) * 30.0
        _emit(progress, "filtering", pct, f"Filtering frames: scored {curr}/{total} frames")

    scores = score_frames(raw_paths, on_progress=on_filter_tick)

    if should_stop and should_stop():
        _discard_work_dirs(out)
        raise ExtractCanceledError("Extraction canceled")

    movements: dict[Path, float | None] = {}
    kept = select_frames(
        scores,
        blur_threshold=config.blur_threshold,
        min_movement=config.min_movement,
        movements=movements,
    )
    kept_paths = {s.path for s in kept}
    by_path = {s.path: s for s in scores}
    samples_log: dict[Path, dict] = {}
    for number, path in enumerate(raw_paths, start=1):
        entry: dict = {"index": number, "timeS": round((number - 1) / config.fps, 4)}
        score = by_path.get(path)
        if score:
            entry["sharpness"] = round(score.sharpness, 2)
        if movements.get(path) is not None:
            entry["movement"] = round(movements[path], 5)
        if score is None:
            entry["outcome"] = "unreadable"
        elif path in kept_paths:
            entry["outcome"] = "kept"
        else:
            entry["outcome"] = "blurred" if score.sharpness < config.blur_threshold else "little-movement"
        samples_log[path] = entry
    if record is not None:
        record["samples"] = list(samples_log.values())
        record["filter"] = {
            "fps": config.fps, "blurThreshold": config.blur_threshold, "minMovement": config.min_movement,
            "rules": [
                "blurred: the sharpness (variance of the Laplacian of the grey frame) is below blurThreshold.",
                "little-movement: the picture moved less than minMovement of its width since the last kept frame.",
                "kept: sharp enough, and moved enough since the last kept frame (or there is no earlier kept frame).",
                "unreadable: the frame could not be read or scored.",
            ],
        }
    dropped_blur = sum(1 for s in scores if s.sharpness < config.blur_threshold)
    dropped_dup = max(0, len(scores) - dropped_blur - len(kept))

    _emit(progress, "filtering", 48.0, f"Filter result: kept {len(kept)} frames (dropped {dropped_blur} blur, {dropped_dup} duplicates)")

    if len(kept) < config.min_retained_frames:
        _discard_work_dirs(out)
        raise NotEnoughFrames(
            f"Only {len(kept)} sharp, unique frames remain (need at least "
            f"{config.min_retained_frames}). Lower the blur threshold or use a longer clip."
        )

    _emit(progress, "geotagging", 50.0, "Parsing SRT flight telemetry & matching timestamps...")
    samples = parse_srt(config.srt_path) if config.srt_path else []
    if record is not None and config.srt_path:
        record["telemetry"] = describe(samples)
    geotagged = 0
    first_written_ts: str | None = None
    last_written_ts: str | None = None
    written: list[Path] = []
    total_kept = len(kept)
    stats = MatchStats(total_frames=total_kept)
    # Telemetry alignment integrity:
    # 1. Prefer explicit timestamp recorded directly within the matched SRT cue block.
    # 2. Or video container creation_time metadata (via FFmpeg container probe) if verified.
    # 3. Do NOT extrapolate or fabricate capture timestamps where alignment is unknown.
    container_creation_time = getattr(info, "creation_time", None)

    for index, score in enumerate(kept, start=1):
        if should_stop and should_stop():
            _discard_work_dirs(out)
            raise ExtractCanceledError("Extraction canceled")

        dest = keep_dir / f"image_{index:06d}.jpg"
        shutil.copy2(score.path, dest)
        stem = score.path.stem
        digits = "".join(ch for ch in stem if ch.isdigit())
        raw_index = int(digits) if digits else index
        t = max(0.0, (raw_index - 1) / config.fps)
        entry = samples_log[score.path]
        entry["file"] = dest.name
        before = stats.as_dict()
        sample = sample_at(samples, t, max_offset_s=1.5, stats=stats)
        if config.srt_path:
            after = stats.as_dict()
            how = ("matchedExact", "matchedInterpolated", "rejectedOffset", "outOfCoverage", "invalidCoordinates")
            entry["position"] = next((k for k in how if after[k] != before[k]), "nearest")
            if sample:
                entry["altitudeReference"] = sample.altitude_ref
        if sample and sample.latitude is not None and sample.longitude is not None:
            ts_to_write = sample.timestamp
            if ts_to_write is None and container_creation_time is not None:
                ts_to_write = container_creation_time + timedelta(seconds=t)
            write_gps_exif(dest, sample.latitude, sample.longitude, sample.altitude, sample.altitude_ref, timestamp=ts_to_write)
            geotagged += 1
            if ts_to_write is not None:
                iso_str = ts_to_write.isoformat() if hasattr(ts_to_write, "isoformat") else str(ts_to_write)
                if not first_written_ts:
                    first_written_ts = iso_str
                last_written_ts = iso_str
        written.append(dest)

        if index % 10 == 0 or index == total_kept:
            pct = 50.0 + (index / total_kept) * 25.0
            _emit(progress, "geotagging", pct, f"Geotagging: processed {index}/{total_kept} frames ({geotagged} matched GPS)")

    mask_paths: list[Path] = []
    if config.generate_masks:
        if should_stop and should_stop():
            _discard_work_dirs(out)
            raise ExtractCanceledError("Extraction canceled")
        try:
            from pipeline.masks import generate_moving_object_masks

            _emit(progress, "masking", 78.0, "Detecting moving objects via YOLOv8n...")
            mask_paths = generate_moving_object_masks(written)
            _emit(progress, "masking", 88.0, f"Generated {len(mask_paths)} dynamic object masks")
        except (ImportError, MaskingFailed) as _mask_err:
            warnings.warn(f"Masking skipped: optional model not available: {_mask_err}", stacklevel=2)
            _emit(progress, "masking", 88.0, f"Masking skipped: optional model not available: {_mask_err}")

    shutil.rmtree(raw_dir, ignore_errors=True)
    _emit(progress, "geotagging", 100.0, f"{len(written)} sharp frames ready, {geotagged} with GPS")

    capture_start: str | None = None
    capture_end: str | None = None
    telemetry_start: str | None = None
    telemetry_end: str | None = None
    first_frame_timestamp: str | None = None
    last_frame_timestamp: str | None = None
    video_creation_time: str | None = None
    timed_samples = [s for s in samples if s.timestamp is not None]
    if timed_samples:
        capture_start = timed_samples[0].timestamp.isoformat()
        capture_end = timed_samples[-1].timestamp.isoformat()
    elif getattr(info, "creation_time", None) is not None:
        capture_start = info.creation_time.isoformat()
        if info.duration_s:
            capture_end = (info.creation_time + timedelta(seconds=info.duration_s)).isoformat()

    if samples and samples[0].timestamp:
        telemetry_start = samples[0].timestamp.isoformat()
    if samples and samples[-1].timestamp:
        telemetry_end = samples[-1].timestamp.isoformat()
    if getattr(info, "creation_time", None) is not None:
        video_creation_time = info.creation_time.isoformat()
    first_frame_timestamp = first_written_ts
    last_frame_timestamp = last_written_ts

    return ExtractResult(
        frames=written,
        geotagged=geotagged,
        dropped_blur=dropped_blur,
        dropped_dup=dropped_dup,
        raw_count=len(scores),
        mask_paths=mask_paths,
        duration_s=info.duration_s,
        source_fps=info.fps,
        width=info.width,
        height=info.height,
        match_stats=stats.as_dict() if samples else {},
        capture_start=capture_start,
        capture_end=capture_end,
        telemetry_start=telemetry_start,
        telemetry_end=telemetry_end,
        first_frame_timestamp=first_frame_timestamp,
        last_frame_timestamp=last_frame_timestamp,
        video_creation_time=video_creation_time,
    )
