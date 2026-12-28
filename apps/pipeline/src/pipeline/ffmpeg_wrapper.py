from __future__ import annotations

from pipeline.ffmpeg import resolve_ffmpeg


def get_ffmpeg_path() -> str:
    return resolve_ffmpeg()
