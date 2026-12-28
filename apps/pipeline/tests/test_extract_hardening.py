from __future__ import annotations

import re
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import piexif
import pytest

import pipeline.extract as extract
from pipeline.errors import ExtractCanceledError, ExtractError, MaskingFailed
from pipeline.exif import read_gps_exif, write_gps_exif
from pipeline.extract import ExtractConfig, _run_ffmpeg, extract_frames
from pipeline.ffmpeg import generator_ffmpeg, resolve_ffmpeg

_CHILD_TIMEOUT_S = 30.0


def _fake_ffmpeg(tmp_path: Path, body: str) -> str:
    """An executable stand-in for ffmpeg that runs the given Python body and ignores its arguments."""
    script = tmp_path / "fake_ffmpeg.py"
    script.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    if sys.platform == "win32":
        wrapper = tmp_path / "fake_ffmpeg.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
        return str(wrapper)
    script.chmod(0o755)
    return str(script)


def _call_with_timeout(fn):
    """Run fn in a thread so a hung child fails the test instead of hanging the suite."""
    outcome: dict = {}

    def target() -> None:
        try:
            fn()
        except BaseException as exc:  # re-raised on the test thread below
            outcome["exc"] = exc

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(_CHILD_TIMEOUT_S)
    assert not worker.is_alive(), "_run_ffmpeg did not return: the child process is blocked on a full pipe"
    if "exc" in outcome:
        raise outcome["exc"]


_NOISY_CHILD = (
    "import sys\n"
    "sys.stdout.write('o' * (2 * 1024 * 1024))\n"
    "sys.stderr.write('e' * (2 * 1024 * 1024))\n"
    "sys.stderr.flush()\n"
)


def test_run_ffmpeg_finishes_when_child_writes_more_than_a_pipe_buffer_to_stderr(tmp_path: Path) -> None:
    ffmpeg = _fake_ffmpeg(tmp_path, _NOISY_CHILD + "sys.exit(0)")
    _call_with_timeout(lambda: _run_ffmpeg(ffmpeg, tmp_path / "clip.mp4", tmp_path / "f_%06d.jpg", 3.0, 92))


def test_run_ffmpeg_failure_message_keeps_stderr_text_after_a_large_write(tmp_path: Path) -> None:
    ffmpeg = _fake_ffmpeg(tmp_path, _NOISY_CHILD + "sys.stderr.write('codec exploded')\nsys.exit(1)")
    with pytest.raises(ExtractError, match="codec exploded"):
        _call_with_timeout(lambda: _run_ffmpeg(ffmpeg, tmp_path / "clip.mp4", tmp_path / "f_%06d.jpg", 3.0, 92))


def test_extract_frames_cleanup_keeps_files_the_caller_placed_in_output_dir(tmp_path: Path, monkeypatch) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"placeholder")
    out = tmp_path / "out"
    out.mkdir()
    user_file = out / "survey_notes.txt"
    user_file.write_text("keep me", encoding="utf-8")
    monkeypatch.setattr(extract, "resolve_ffmpeg", lambda: "ffmpeg")

    with pytest.raises(ExtractCanceledError):
        extract_frames(ExtractConfig(video_path=video, output_dir=out), should_stop=lambda: True)

    assert user_file.read_text(encoding="utf-8") == "keep me"


def test_extract_frames_failure_removes_only_pipeline_work_folders(tmp_path: Path, monkeypatch) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"placeholder")
    out = tmp_path / "out"
    out.mkdir()
    user_file = out / "gcp_survey.csv"
    user_file.write_text("id,lat\n1,2\n", encoding="utf-8")
    monkeypatch.setattr(extract, "resolve_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        extract,
        "probe_video",
        lambda _path: SimpleNamespace(width=320, height=180, fps=10.0, duration_s=1.0, rotation=0, creation_time=None),
    )
    # Produce no stills, so extraction fails after the work folders exist.
    monkeypatch.setattr(extract, "_run_ffmpeg", lambda *args, **kwargs: None)

    with pytest.raises(ExtractError, match="No frames were extracted"):
        extract_frames(ExtractConfig(video_path=video, output_dir=out))

    assert user_file.read_text(encoding="utf-8") == "id,lat\n1,2\n"
    assert not (out / "raw").exists()
    assert not (out / "frames").exists()


def _jpeg_with_camera_make(path: Path) -> None:
    cv2.imwrite(str(path), np.zeros((16, 16, 3), dtype=np.uint8))
    piexif.insert(piexif.dump({"0th": {piexif.ImageIFD.Make: b"CamMake"}}), str(path))


def test_write_gps_exif_does_not_erase_existing_exif_when_it_cannot_be_loaded(tmp_path: Path, monkeypatch) -> None:
    image = tmp_path / "frame.jpg"
    _jpeg_with_camera_make(image)
    before = image.read_bytes()
    real_load = piexif.load

    def failing_load(*_args, **_kwargs):
        raise ValueError("forced load failure")

    monkeypatch.setattr(piexif, "load", failing_load)
    write_gps_exif(image, 12.9716, 77.5946, 900.0)
    monkeypatch.setattr(piexif, "load", real_load)

    assert image.read_bytes() == before, "the file was rewritten even though its EXIF was never read"
    assert piexif.load(str(image))["0th"][piexif.ImageIFD.Make] == b"CamMake"


def test_write_gps_exif_still_tags_a_jpeg_that_has_no_exif_block_when_load_fails(tmp_path: Path, monkeypatch) -> None:
    image = tmp_path / "plain.jpg"
    cv2.imwrite(str(image), np.zeros((16, 16, 3), dtype=np.uint8))
    real_load = piexif.load

    def failing_load(*_args, **_kwargs):
        raise ValueError("forced load failure")

    monkeypatch.setattr(piexif, "load", failing_load)
    write_gps_exif(image, 12.9716, 77.5946, 900.0)
    monkeypatch.setattr(piexif, "load", real_load)

    lat, lon, _ = read_gps_exif(image)
    assert lat == pytest.approx(12.9716, abs=1e-3)
    assert lon == pytest.approx(77.5946, abs=1e-3)


@pytest.fixture
def short_video(tmp_path: Path) -> Path:
    video = tmp_path / "clip.mkv"
    subprocess.run(
        [
            generator_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
            "testsrc=size=320x180:rate=10:duration=3", "-c:v", "ffv1", str(video),
        ],
        check=True,
    )
    return video


@pytest.mark.parametrize(
    "error",
    [ImportError("ultralytics is required for moving-object masks"), MaskingFailed("YOLO weights 'yolov8n.pt' could not be loaded")],
    ids=["missing-package", "model-load-failure"],
)
def test_mask_step_skips_with_the_error_text_when_the_model_is_unavailable(short_video: Path, tmp_path: Path, monkeypatch, error) -> None:
    import pipeline.masks as masks

    def unavailable(_frames):
        raise error

    monkeypatch.setattr(masks, "generate_moving_object_masks", unavailable)
    progress: list[str] = []
    with pytest.warns(UserWarning, match=re.escape(str(error))):
        result = extract_frames(
            ExtractConfig(
                video_path=short_video,
                output_dir=tmp_path / "work",
                fps=4.0,
                blur_threshold=1.0,
                min_retained_frames=1,
                generate_masks=True,
            ),
            progress=lambda stage, pct, message: progress.append(message),
        )

    assert result.mask_paths == []
    assert result.frames, "extraction should still finish without masks"
    assert any("optional model not available" in m and str(error) in m for m in progress)


def test_mask_step_propagates_unexpected_errors_instead_of_hiding_them(short_video: Path, tmp_path: Path, monkeypatch) -> None:
    import pipeline.masks as masks

    def broken(_frames):
        raise RuntimeError("detector crashed mid-frame")

    monkeypatch.setattr(masks, "generate_moving_object_masks", broken)
    with pytest.raises(RuntimeError, match="detector crashed mid-frame"):
        extract_frames(
            ExtractConfig(
                video_path=short_video,
                output_dir=tmp_path / "work",
                fps=4.0,
                blur_threshold=1.0,
                min_retained_frames=1,
                generate_masks=True,
            )
        )
