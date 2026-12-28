"""Disk estimate: calibrated on measured runs, approximate, and never refuses on a guess."""
import pytest

from orchestrator import disk_estimate as de
from orchestrator.disk_estimate import GB, MB


def test_the_path5_4k_run_is_estimated_within_a_factor_of_three():
    # Measured: 64 s at 3 fps, 4K, 166 frames kept, project folder 287 MB while extracting.
    est = de.estimate_bytes(64.03, 3, 3840, 2160)
    assert 0.4 * GB < est < 4 * GB  # sampled 192 frames, all counted as kept (upper bound)
    measured_peak = 2 * 287 * MB  # frames twice, while running; outputs are small here
    assert est > measured_peak / 3


def test_longer_or_higher_fps_or_bigger_pictures_need_more_space():
    base = de.estimate_bytes(60, 3, 1920, 1080)
    assert de.estimate_bytes(120, 3, 1920, 1080) > base
    assert de.estimate_bytes(60, 6, 1920, 1080) > base
    assert de.estimate_bytes(60, 3, 3840, 2160) > base


def test_unknown_or_zero_inputs_are_refused_not_guessed():
    with pytest.raises(ValueError):
        de.estimate_bytes(0, 3, 1920, 1080)
    with pytest.raises(ValueError):
        de.estimate_bytes(60, None, 1920, 1080)  # type: ignore[arg-type]


def test_below_the_floor_is_refused_whatever_the_estimate():
    assert de.assess(1 * GB, 4 * GB).verdict == de.REFUSE


def test_clearly_not_enough_is_refused_and_tight_is_a_warning_that_can_go_on():
    need = 40 * GB
    assert de.assess(need, 10 * GB).verdict == de.REFUSE  # less than half
    tight = de.assess(need, 30 * GB)
    assert tight.verdict == de.WARN and "approximate" in tight.message
    assert de.assess(need, 60 * GB).verdict == de.OK


import io
import shutil
import subprocess
from pathlib import Path

import orchestrator.cli as cli


def _clip(path: Path, seconds: int = 60) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=size=3840x2160:rate=3:duration={seconds}", "-c:v", "libx264", "-preset",
                    "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)


def _free(monkeypatch, free_bytes: int) -> None:
    from collections import namedtuple

    Usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: Usage(free_bytes, 0, free_bytes))


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_a_real_clip_is_probed_and_refused_when_the_disk_clearly_cannot_hold_it(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    _clip(video)
    _free(monkeypatch, 6 * GB)  # above the floor
    monkeypatch.setattr(de, "estimate_bytes", lambda *a: 30 * GB)  # what a long 4K clip would need
    problem, warning = de.check_project_disk(video, 3.0, tmp_path)
    assert problem and "needs roughly 30 GB" in problem and warning is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_a_tight_disk_gives_a_warning_and_the_run_goes_on(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    _clip(video)
    _free(monkeypatch, 6 * GB)
    monkeypatch.setattr(de, "estimate_bytes", lambda *a: 8 * GB)
    problem, warning = de.check_project_disk(video, 3.0, tmp_path)
    assert problem is None and warning and "approximate" in warning


def test_an_unprobeable_video_gives_neither_refusal_nor_warning(tmp_path: Path, monkeypatch):
    video = tmp_path / "not-a-video.mp4"
    video.write_bytes(b"x")
    _free(monkeypatch, 1 * GB)
    assert de.check_project_disk(video, 3.0, tmp_path) == (None, None)


def test_the_cli_refuses_with_the_reason_and_exit_3(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(cli, "_preflight", lambda _d: None)
    monkeypatch.setattr(de, "check_project_disk", lambda *a: ("This project needs roughly 40 GB", None))
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(["run", str(video), "--projects-dir", str(tmp_path / "p")], out=out, err=err)
    assert code == cli.EXIT_REFUSED and "needs roughly 40 GB" in err.getvalue()
