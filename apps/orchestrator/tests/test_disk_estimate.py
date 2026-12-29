"""Disk estimate: calibrated on measured runs, approximate, and never refuses on a guess."""
import shutil
import subprocess
from pathlib import Path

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


def test_refusal_is_based_on_the_low_end_so_an_ordinary_video_is_not_refused():
    # high end 40 GB, low end (29 percent of frames) about 12 GB
    high, low = 40 * GB, 12 * GB
    assert de.assess(high, 13 * GB, low).verdict == de.WARN  # fits after filtering, may not without it
    assert de.assess(high, 11 * GB, low).verdict == de.REFUSE  # below even the low end
    tight = de.assess(high, 30 * GB, low)
    assert tight.verdict == de.WARN and "approximate" in tight.message and "you can go on" in tight.message
    assert de.assess(high, 60 * GB, low).verdict == de.OK


def test_without_a_low_end_the_single_estimate_is_used():
    assert de.assess(40 * GB, 10 * GB).verdict == de.REFUSE
    assert de.assess(40 * GB, 30 * GB).verdict == de.REFUSE  # no low end given: the high end is the bar
    assert de.assess(40 * GB, 45 * GB).verdict == de.OK


def test_the_low_end_is_the_keep_rate_of_the_high_end():
    low, high = de.estimate_range(60, 3, 3840, 2160)
    assert low < high
    assert low == de.estimate_bytes(60, 3, 3840, 2160, keep=de.KEEP_LOW)
    assert high == de.estimate_bytes(60, 3, 3840, 2160)


def test_the_plan_reports_both_ends_and_the_free_space(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace

    import pipeline.probe as probe

    monkeypatch.setattr(probe, "probe_video", lambda _p: SimpleNamespace(duration_s=60.0, width=3840, height=2160))
    _free(monkeypatch, 20 * GB)
    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x")
    plan = de.project_disk(video, 3.0, tmp_path)
    low, high = de.estimate_range(60.0, 3.0, 3840, 2160)
    assert plan["lowBytes"] == low and plan["highBytes"] == high
    assert plan["freeBytes"] == 20 * GB
    assert plan["verdict"] == de.OK and plan["message"] == ""


def test_the_plan_is_none_for_a_video_that_cannot_be_probed(tmp_path: Path, monkeypatch):
    video = tmp_path / "not-a-video.mp4"
    video.write_bytes(b"x")
    _free(monkeypatch, 1 * GB)
    assert de.project_disk(video, 3.0, tmp_path) is None


import io

import orchestrator.cli as cli
from pipeline.ffmpeg import ffmpeg_for_tests, resolve_ffmpeg


def _clip(path: Path, seconds: int = 60) -> None:
    # mpeg4 is built into every FFmpeg. The LGPL minimal build has no libx264, and its default MP4 encoder fails.
    subprocess.run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=3840x2160:rate=3", "-t", str(seconds), "-r", "3", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", str(path)],
                   check=True, timeout=300)


def _free(monkeypatch, free_bytes: int) -> None:
    from collections import namedtuple

    Usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: Usage(free_bytes, 0, free_bytes))


@pytest.mark.skipif(ffmpeg_for_tests() is None, reason="needs ffmpeg")
def test_a_real_clip_is_probed_and_refused_when_the_disk_clearly_cannot_hold_it(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    _clip(video)
    _free(monkeypatch, 6 * GB)  # above the floor
    monkeypatch.setattr(de, "estimate_range", lambda *a: (30 * GB, 30 * GB))  # what a long 4K clip would need
    problem, warning = de.check_project_disk(video, 3.0, tmp_path)
    assert problem and "about 30 GB" in problem and warning is None


@pytest.mark.skipif(ffmpeg_for_tests() is None, reason="needs ffmpeg")
def test_a_tight_disk_gives_a_warning_and_the_run_goes_on(tmp_path: Path, monkeypatch):
    video = tmp_path / "flight.mp4"
    _clip(video)
    _free(monkeypatch, 6 * GB)
    monkeypatch.setattr(de, "estimate_range", lambda *a: (4 * GB, 8 * GB))  # fits the low end, not the high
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


def test_the_endpoint_gives_both_ends_free_space_and_a_plain_verdict(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    from orchestrator import main as main_mod

    video = tmp_path / "flight.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(de, "project_disk", lambda *a: {"lowBytes": 12 * GB, "highBytes": 40 * GB, "freeBytes": 13 * GB,
                                                        "verdict": de.WARN, "message": "approximate"})
    res = TestClient(main_mod.app).post("/probe/disk", json={"videoPath": str(video), "fps": 3})
    assert res.status_code == 200
    assert res.json()["estimate"]["verdict"] == de.WARN and res.json()["estimate"]["freeBytes"] == 13 * GB


def test_the_endpoint_says_null_when_the_video_cannot_be_probed(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    from orchestrator import main as main_mod

    video = tmp_path / "bad.mp4"
    video.write_bytes(b"x")
    res = TestClient(main_mod.app).post("/probe/disk", json={"videoPath": str(video)})
    assert res.status_code == 200 and res.json() == {"estimate": None}


def test_the_endpoint_refuses_a_missing_video(tmp_path: Path):
    from fastapi.testclient import TestClient

    from orchestrator import main as main_mod

    res = TestClient(main_mod.app).post("/probe/disk", json={"videoPath": str(tmp_path / "gone.mp4")})
    assert res.status_code == 400
