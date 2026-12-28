from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def _repo_root() -> Path | None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "third_party").is_dir() or (parent / "Docs" / "MVP_Spec.md").is_file():
            return parent
    return None


def resolve_ffmpeg() -> str:
    """Bundled ffmpeg.exe, then PATH. Never triggers an imageio download."""
    env = os.environ.get("FFMPEG_PATH")
    if env:
        path = Path(env)
        if path.is_file():
            return str(path)

    resources = os.environ.get("ELECTRON_RESOURCES", "")
    meipass = getattr(sys, "_MEIPASS", "")
    root = _repo_root()
    candidates: list[Path] = []
    if root is not None:
        candidates.extend(
            [
                root / "third_party" / "ffmpeg.exe",
                root / "third_party" / "ffmpeg" / "bin" / "ffmpeg.exe",
                root / "third_party" / "ffmpeg" / "ffmpeg.exe",
            ]
        )
    if resources:
        candidates.append(Path(resources) / "ffmpeg.exe")
    if meipass:
        candidates.append(Path(meipass) / "ffmpeg.exe")
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "ffmpeg.exe")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    fallback = shutil.which("ffmpeg")
    if fallback:
        return fallback

    raise FileNotFoundError(
        "ffmpeg binary not found. Place ffmpeg.exe in third_party/ or set FFMPEG_PATH."
    )


def ffmpeg_for_tests() -> str | None:
    """Path the test suite uses, or None to skip locally when ffmpeg is genuinely absent.

    In CI (CI or FFMPEG_PATH set) a missing ffmpeg raises, so the tests fail loudly instead of skipping.
    """
    try:
        return resolve_ffmpeg()
    except FileNotFoundError:
        if os.environ.get("CI") or os.environ.get("FFMPEG_PATH"):
            raise
        return None


def generator_ffmpeg() -> str:
    """The FFmpeg that builds test clips: a full build from POSEYE_TEST_FFMPEG, else the app's own.

    The app's minimal build cannot make test clips (no libx264, no lavfi sources), so CI sets
    POSEYE_TEST_FFMPEG to a full build used only to generate fixtures. The app code under test
    always uses resolve_ffmpeg(), so the tests exercise the binary that ships.
    """
    return os.environ.get("POSEYE_TEST_FFMPEG") or resolve_ffmpeg()
