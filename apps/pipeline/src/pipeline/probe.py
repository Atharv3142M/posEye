from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Callable

from pipeline.errors import ExtractCanceledError, FfmpegUnavailable, VideoUnreadable
from pipeline.ffmpeg import resolve_ffmpeg


@dataclass
class VideoInfo:
    path: Path
    duration_s: float | None
    width: int | None
    height: int | None
    fps: float | None
    size_bytes: int
    creation_time: datetime | None = None
    rotation: float = 0.0
    codec: str | None = None


# Codecs the bundled FFmpeg cannot decode, with the message the app shows for them.
UNSUPPORTED_CODEC_MESSAGES = {
    "av1": (
        "This video is AV1, which posEye cannot read yet. "
        "Convert it to H.264 or HEVC, for example with HandBrake, and try again."
    ),
}


def unsupported_video_codec(text: str) -> str | None:
    """Return the key of an unsupported video codec in the ffmpeg -i output, if any."""
    for m in re.finditer(r"Stream #\d+:\d+[^:\n]*:\s*Video:\s*([A-Za-z0-9_]+)", text):
        codec = m.group(1).lower()
        if codec in UNSUPPORTED_CODEC_MESSAGES:
            return codec
    return None


def ffmpeg_version(ffmpeg: str | None = None) -> str:
    try:
        bin_path = ffmpeg or resolve_ffmpeg()
    except FileNotFoundError as exc:
        raise FfmpegUnavailable(str(exc)) from exc
    proc = subprocess.run([bin_path, "-version"], capture_output=True, text=True)
    line = (proc.stdout or proc.stderr or "").splitlines()
    return line[0] if line else "unknown"


def probe_video(path: str | Path) -> VideoInfo:
    video = Path(path)
    if not video.is_file():
        raise VideoUnreadable(f"Video not found: {video}")
    try:
        ffmpeg = resolve_ffmpeg()
    except FileNotFoundError as exc:
        raise FfmpegUnavailable(str(exc)) from exc
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video)], capture_output=True, text=True)
    text = proc.stderr or proc.stdout or ""
    duration = None
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    width = height = None
    res = re.search(r"(\d{2,5})x(\d{2,5})", text)
    if res:
        width, height = int(res.group(1)), int(res.group(2))
    fps = None
    fp = re.search(r"(\d+(?:\.\d+)?)\s*fps", text)
    if fp:
        fps = float(fp.group(1))

    creation_time = None
    ct_m = re.search(
        r"\bcreation_time\s*:\s*([0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z?)",
        text,
    )
    if ct_m:
        try:
            iso_str = ct_m.group(1).replace("Z", "+00:00")
            creation_time = datetime.fromisoformat(iso_str)
        except Exception:
            creation_time = None

    # "displaymatrix" in FFmpeg 6, "Display Matrix" in FFmpeg 9.
    turned = re.search(r"display ?matrix: rotation of (-?\d+(?:\.\d+)?)", text, re.I)
    rotation = float(turned.group(1)) if turned else 0.0

    codec_m = re.search(r"Stream #\d+:\d+[^:\n]*: Video: ([A-Za-z0-9_]+)", text)
    codec = codec_m.group(1).lower() if codec_m else None

    if duration is None and width is None:
        detail = text.strip()[:400]
        message = (
            "This video could not be read. It may be damaged or in a format posEye doesn't support."
        )
        raise VideoUnreadable(f"{message}\n\nFFmpeg said:\n{detail}" if detail else message)
    unsupported = unsupported_video_codec(text)
    if unsupported:
        raise VideoUnreadable(UNSUPPORTED_CODEC_MESSAGES[unsupported])
    return VideoInfo(video, duration, width, height, fps, video.stat().st_size, creation_time, rotation, codec)


def video_timing(path: str | Path, should_stop: Callable[[], bool] | None = None) -> dict:
    """Exact time base and frame times, read from the packets without decoding.

    The rate ffmpeg prints is rounded, and it does not say whether the rate is constant.
    """
    cmd = [resolve_ffmpeg(), "-v", "error", "-copyts", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-f", "framecrc", "-"]
    base: Fraction | None = None
    times: list[int] = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as proc:
        for line in proc.stdout:
            if should_stop and should_stop():
                proc.kill()
                raise ExtractCanceledError("Extraction canceled while reading the video")
            if line.startswith("#tb 0:"):
                base = Fraction(line.split(":", 1)[1].strip())
            elif not line.startswith("#"):
                times.append(int(line.split(",")[2]))
    if base is None or len(times) < 2:
        return {}
    times.sort()  # packets are stored in decoding order
    steps = [b - a for a, b in zip(times, times[1:])]
    return {
        "timeBase": f"{base.numerator}/{base.denominator}",
        "startS": round(float(times[0] * base), 6),
        "frameCount": len(times),
        "averageFrameRate": round(float((len(times) - 1) / ((times[-1] - times[0]) * base)), 6) if times[-1] > times[0] else None,
        # One tick of difference is only rounding to the time base.
        "variableFrameRate": max(steps) - min(steps) > 1,
    }
