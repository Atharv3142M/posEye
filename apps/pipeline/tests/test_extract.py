from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from pipeline.exif import read_gps_exif, write_gps_exif
from pipeline.extract import ExtractConfig, ExtractError, _run_ffmpeg, extract_frames
from pipeline.ffmpeg import generator_ffmpeg, resolve_ffmpeg
from pipeline.filters import FrameScore, image_movement, laplacian_variance, select_frames, thumbnail
from pipeline.srt import parse_srt, sample_at


def _write_srt(path: Path) -> None:
    lines = []
    for i in range(20):
        t0 = i * 0.25
        t1 = t0 + 0.25
        lat = 28.6139 + i * 0.0001
        lon = 77.2090 + i * 0.0001
        lines.append(
            f"{i+1}\n"
            f"00:00:{t0:06.3f} --> 00:00:{t1:06.3f}\n".replace(".", ",", 1).replace(".", ",", 1)
        )
        # SRT timestamps need comma milliseconds; keep it simple:
    path.write_text(
        "\n".join(
            [
                "1",
                "00:00:00,000 --> 00:00:00,500",
                "latitude: 28.613900 longitude: 77.209000 altitude: 120.0",
                "",
                "2",
                "00:00:00,500 --> 00:00:01,000",
                "GPS(77.209100, 28.614000, 14)",
                "",
                "3",
                "00:00:01,000 --> 00:00:04,000",
                "lat: 28.614200 lon: 77.209300 alt: 122",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _make_video(path: Path, seconds: float = 3.0, fps: int = 10) -> None:
    ffmpeg = generator_ffmpeg()
    frames_dir = path.parent / "_src_frames"
    frames_dir.mkdir(exist_ok=True)
    n = int(seconds * fps)
    for i in range(n):
        img = np.zeros((180, 320, 3), dtype=np.uint8)
        x = 20 + int((i / max(n - 1, 1)) * 220)
        cv2.rectangle(img, (x, 40), (x + 60, 140), (40, 180, 80), -1)
        cv2.putText(img, f"{i:03d}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (240, 240, 240), 2)
        if i % 7 == 0:
            img = cv2.GaussianBlur(img, (21, 21), 8)
        cv2.imwrite(str(frames_dir / f"f_{i:04d}.png"), img)
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-framerate",
        str(fps),
        "-i",
        str(frames_dir / "f_%04d.png"),
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_parse_srt_and_sample(tmp_path: Path) -> None:
    srt = tmp_path / "clip.srt"
    _write_srt(srt)
    samples = parse_srt(srt)
    assert len(samples) == 3
    first = sample_at(samples, 0.1)
    assert first is not None
    assert first.latitude == pytest.approx(28.6139, abs=1e-4)
    mid = sample_at(samples, 0.7)
    assert mid is not None and mid.longitude == pytest.approx(77.2091, abs=1e-4)
    # Beyond max_offset_s tolerance
    far = sample_at(samples, 10.0, max_offset_s=1.5)
    assert far is None


def test_exif_roundtrip(tmp_path: Path) -> None:
    img = np.zeros((32, 32, 3), dtype=np.uint8)
    path = tmp_path / "g.jpg"
    cv2.imwrite(str(path), img)
    write_gps_exif(path, 12.9716, 77.5946, 900.0)
    lat, lon, alt = read_gps_exif(path)
    assert lat == pytest.approx(12.9716, abs=1e-4)
    assert lon == pytest.approx(77.5946, abs=1e-4)
    assert alt == pytest.approx(900.0, abs=0.1)


def _ground(shift: int, noise: int = 0) -> np.ndarray:
    """A 320x180 view of a fixed, softly textured ground, moved sideways by shift pixels."""
    rng = np.random.default_rng(7)
    ground = cv2.GaussianBlur(rng.integers(0, 255, (180, 1600), dtype=np.uint8), (0, 0), 3)
    ground = cv2.normalize(ground, None, 90, 160, cv2.NORM_MINMAX)
    view = ground[:, shift : shift + 320].astype(np.int16)
    view += np.random.default_rng(noise).integers(-3, 4, view.shape)
    return cv2.cvtColor(view.clip(0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def _scores(shifts: list[int], sharpness: list[float] | None = None) -> list[FrameScore]:
    return [
        FrameScore(Path(f"f{i}.jpg"), sharpness[i] if sharpness else 100.0, thumbnail(_ground(s, noise=i)))
        for i, s in enumerate(shifts)
    ]


def test_image_movement_measures_the_shift() -> None:
    still, moved = thumbnail(_ground(0)), thumbnail(_ground(16, noise=1))
    assert image_movement(still, moved) == pytest.approx(16 / 320, abs=0.002)
    assert image_movement(still, thumbnail(_ground(0, noise=2))) < 0.002
    assert image_movement(np.zeros((180, 320), np.uint8), moved) is None


def test_hover_is_dropped_and_steady_flight_is_kept() -> None:
    hover = [0] * 10
    flight = [8 * i for i in range(1, 11)]  # 2.5% of the width per frame
    kept = select_frames(_scores(hover + flight), blur_threshold=40)
    assert [s.path.name for s in kept] == ["f0.jpg"] + [f"f{i}.jpg" for i in range(10, 20)]


def test_slow_movement_adds_up_even_when_each_frame_is_sharper() -> None:
    """Issue 17: a sharper frame used to replace the reference, so a slow pass collapsed into one frame."""
    shifts = [2 * i for i in range(41)]
    kept = select_frames(_scores(shifts, [100.0 + i for i in range(41)]), blur_threshold=40)
    at = [shifts[int(s.path.stem[1:])] for s in kept]
    assert at[0] == 0 and at[-1] >= 74
    assert all(6 <= b - a <= 8 for a, b in zip(at, at[1:]))


def test_blurred_frames_are_dropped_before_movement() -> None:
    kept = select_frames(_scores([0, 8, 16], [100.0, 10.0, 100.0]), blur_threshold=40)
    assert [s.path.name for s in kept] == ["f0.jpg", "f2.jpg"]
    sharp = _ground(0)
    assert laplacian_variance(sharp) > laplacian_variance(cv2.GaussianBlur(sharp, (15, 15), 5))


def test_unmatchable_frame_is_kept() -> None:
    blank = FrameScore(Path("blank.jpg"), 100.0, np.zeros((180, 320), np.uint8))
    assert len(select_frames([blank, *_scores([0]), blank], blur_threshold=40)) == 3


def test_extract_geotags_and_min_frames(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    _make_video(video, seconds=4.0, fps=12)
    srt = tmp_path / "clip.srt"
    _write_srt(srt)
    out = tmp_path / "work"
    result = extract_frames(
        ExtractConfig(
            video_path=video,
            output_dir=out,
            srt_path=srt,
            fps=4.0,
            blur_threshold=5.0,
            min_retained_frames=5,
        )
    )
    assert len(result.frames) >= 8
    assert result.geotagged == len(result.frames)
    lat, lon, _ = read_gps_exif(result.frames[0])
    assert lat is not None and lon is not None


def test_min_retained_frames_fails(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    _make_video(video, seconds=1.0, fps=8)
    with pytest.raises(ExtractError, match="sharp, unique frames"):
        extract_frames(
            ExtractConfig(
                video_path=video,
                output_dir=tmp_path / "work",
                fps=2.0,
                blur_threshold=10_000,
                min_retained_frames=8,
            )
        )


def test_stills_come_from_the_moment_their_gps_is_looked_up(tmp_path: Path) -> None:
    """Still n is tagged with the position at n / fps, so it must show the video at n / fps."""
    video = tmp_path / "count.mkv"
    source = "color=black:s=64x64:r=30:d=4,format=gray,geq=lum='2*N'"
    subprocess.run([generator_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", source, "-c:v", "mjpeg", "-q:v", "2", str(video)], check=True)
    _run_ffmpeg(resolve_ffmpeg(), video, tmp_path / "frame_%06d.png", 3.0, 92)
    shown = [cv2.imread(str(p), cv2.IMREAD_GRAYSCALE).mean() / 2 / 30 for p in sorted(tmp_path.glob("frame_*.png"))]
    assert shown == pytest.approx([n / 3 for n in range(12)], abs=0.05)
