"""Flight replay: every frame's outcome, in step with the flight path. Expected values come from the engine's own camera file."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pipeline.exif import write_gps_exif

import orchestrator.main as main_mod
from orchestrator.jobs import JobStore
from orchestrator.replay import REASONS, ReplayUnavailable, describe_replay

SHOTS = Path(__file__).parent / "fixtures" / "odm_3.6.2" / "shots.geojson"


def _features() -> list[dict]:
    return json.loads(SHOTS.read_text(encoding="utf-8"))["features"]


def _srt(path: Path, seconds: int) -> Path:
    """One cue per second at a fixed fix, so every time inside the range has a position."""
    path.write_text("\n".join(
        f"{i}\n00:00:{s:02d},000 --> 00:00:{s + 1:02d},000\n[latitude: 36.0] [longitude: 128.0]\n"
        for i, s in enumerate(range(seconds), 1)), encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    geo = tmp_path / "odm" / "odm_georeferencing"
    geo.mkdir(parents=True)
    (geo / "proj.txt").write_text("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs +type=crs", encoding="utf-8")
    (tmp_path / "odm" / "odm_report").mkdir()
    shutil.copy(SHOTS, tmp_path / "odm" / "odm_report" / "shots.geojson")
    frames = tmp_path / "extract" / "frames"
    frames.mkdir(parents=True)
    for shot in _features():
        path = frames / shot["properties"]["filename"]
        Image.new("RGB", (8, 8)).save(path)
        lon, lat = shot["geometry"]["coordinates"][:2]
        write_gps_exif(path, lat, lon)
    _srt(tmp_path / "telemetry.srt", 30)
    return tmp_path


def _samples(names: list[str]) -> dict:
    """Kept frames first, then one dropped frame of each kind, all at times inside the telemetry."""
    rows = [{"index": i + 1, "timeS": float(i), "outcome": "kept", "file": name, "sharpness": 900.0, "movement": 0.1}
            for i, name in enumerate(names)]
    base = len(rows)
    rows += [
        {"index": base + 1, "timeS": 10.5, "outcome": "blurred", "sharpness": 12.0},
        {"index": base + 2, "timeS": 11.5, "outcome": "little-movement", "sharpness": 900.0, "movement": 0.001},
        {"index": base + 3, "timeS": 12.5, "outcome": "unreadable"},
    ]
    return {"frames": {"samples": rows}}


def _kept(project: Path) -> list[str]:
    return [f["properties"]["filename"] for f in _features()[:3]]


def test_each_frame_says_what_happened_to_it(project):
    names = _kept(project)
    replay = describe_replay(project, _samples(names), srt_path=None, georeferenced=False)
    assert replay["counts"] == {"kept": 3, "blurred": 1, "little-movement": 1, "unreadable": 1}
    by_outcome = {row["outcome"]: row for row in replay["samples"] if row["outcome"] != "kept"}
    assert by_outcome["blurred"]["reason"] == REASONS["blurred"] and by_outcome["blurred"]["sharpness"] == 12.0
    assert by_outcome["little-movement"]["reason"] == REASONS["little-movement"]
    assert by_outcome["unreadable"]["name"] is None
    assert replay["duration"] == 12.5


def test_without_a_position_on_earth_only_time_and_outcome_are_shown(project):
    replay = describe_replay(project, _samples(_kept(project)), srt_path=project / "telemetry.srt", georeferenced=False)
    assert replay["georeferenced"] is False
    assert "no position on Earth" in replay["notice"]
    assert all(row["gps"] is None and row["solved"] is None and row["height"] is None for row in replay["samples"])
    assert all(row["timeS"] is not None for row in replay["samples"])


def test_kept_frames_carry_the_camera_the_engine_placed(project):
    names = _kept(project)
    replay = describe_replay(project, _samples(names), srt_path=project / "telemetry.srt", georeferenced=True)
    kept = [row for row in replay["samples"] if row["outcome"] == "kept"]
    for row, feature in zip(kept, _features()[:3]):
        assert row["name"] == feature["properties"]["filename"]
        assert row["solved"] == pytest.approx(feature["properties"]["translation"][:2])
        assert row["height"] == pytest.approx(feature["properties"]["translation"][2])


def test_dropped_frames_still_sit_on_the_flight_path(project):
    replay = describe_replay(project, _samples(_kept(project)), srt_path=project / "telemetry.srt", georeferenced=True)
    dropped = [row for row in replay["samples"] if row["outcome"] != "kept"]
    assert dropped and all(row["gps"] is not None and row["solved"] is None for row in dropped)
    assert replay["notice"] is None


def test_a_frame_outside_the_telemetry_has_no_position(project):
    (project / "telemetry.srt").unlink()  # the kept copy would win over the original, so only the short file is here
    short = _srt(project / "short.srt", 5)
    replay = describe_replay(project, _samples(_kept(project)), srt_path=short, georeferenced=True)
    late = [row for row in replay["samples"] if row["timeS"] >= 10]
    assert late and all(row["gps"] is None for row in late)


def test_a_project_without_a_frame_record_is_refused(project):
    with pytest.raises(ReplayUnavailable):
        describe_replay(project, None, srt_path=None, georeferenced=False)
    with pytest.raises(ReplayUnavailable):
        describe_replay(project, {"frames": {"samples": []}}, srt_path=None, georeferenced=False)


def test_the_service_replays_finished_projects_and_serves_only_kept_pictures(project, tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    monkeypatch.setattr(store, "save_manifest", lambda job, **_: _samples(_kept(project)))
    client = TestClient(main_mod.app)
    job = store.create(project / "video.mp4")
    shutil.copytree(project, job.work_dir, dirs_exist_ok=True)
    url = f"/jobs/{job.id}/replay"
    assert client.get("/jobs/unknown/replay").status_code == 404
    assert client.get(url).status_code == 409
    job.stage = "ready"
    body = client.get(url).json()
    assert body["counts"]["kept"] == 3 and body["georeferenced"] is False
    picture = f"{url}/frames/{_kept(project)[0]}"
    assert client.get(picture).headers["content-type"] == "image/jpeg", "a picture is shown without a position too"
    job.is_georeferenced = True
    assert client.get(url).json()["georeferenced"] is True
    assert client.get(picture).headers["content-type"] == "image/jpeg"
    for name in ("../telemetry.srt", "video.mp4", "image_1.jpg", "odm/odm_report/shots.geojson"):
        assert client.get(f"{url}/frames/{name}").status_code == 404
    assert client.get(f"{url}/frames/image_000999.jpg").status_code == 404


def test_the_video_is_read_in_place_with_ranges_so_the_player_can_seek(project, tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    monkeypatch.setattr(store, "save_manifest", lambda job, **_: _samples(_kept(project)))
    client = TestClient(main_mod.app)
    video = tmp_path_factory.mktemp("footage") / "flight.mp4"
    video.write_bytes(bytes(range(256)) * 4)  # 1024 bytes, every byte value in order
    job = store.create(video)
    shutil.copytree(project, job.work_dir, dirs_exist_ok=True)
    url = f"/jobs/{job.id}/replay/video"
    assert client.get(url).status_code == 409, "not finished yet"
    job.stage = "ready"
    whole = client.get(url)
    assert whole.status_code == 200 and whole.headers["content-type"] == "video/mp4" and whole.content == video.read_bytes()
    assert whole.headers["accept-ranges"] == "bytes"
    part = client.get(url, headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == video.read_bytes()[10:20]
    assert part.headers["content-range"] == "bytes 10-19/1024"
    tail = client.get(url, headers={"Range": "bytes=-4"})
    assert tail.status_code == 206 and tail.content == video.read_bytes()[-4:]
    open_end = client.get(url, headers={"Range": "bytes=1000-"})
    assert open_end.status_code == 206 and open_end.content == video.read_bytes()[1000:]
    assert client.get(url, headers={"Range": "bytes=2000-3000"}).status_code == 416
    assert client.get(url, headers={"Range": "nonsense"}).status_code == 416
    video.unlink()
    moved = client.get(url)
    assert moved.status_code == 409 and "no longer where the project was made" in moved.json()["detail"]


def test_a_video_format_is_named_and_unknown_ones_are_served_as_bytes(tmp_path):
    from orchestrator.replay import video_media_type

    assert video_media_type(tmp_path / "a.MOV") == "video/quicktime"
    assert video_media_type(tmp_path / "a.mkv") == "application/octet-stream"


def test_the_replay_shows_frames_as_the_last_run_used_them(tmp_path):
    """A frame left out at the last run shows as left out, and a frame put back shows as kept with its own picture."""
    from orchestrator.replay import describe_replay

    samples = [
        {"index": 1, "timeS": 0.0, "outcome": "kept", "file": "image_000001.jpg", "sharpness": 300},
        {"index": 2, "timeS": 0.33, "outcome": "little-movement", "sharpness": 200},
        {"index": 3, "timeS": 0.67, "outcome": "kept", "file": "image_000002.jpg", "sharpness": 310},
    ]
    manifest = {
        "frames": {"samples": samples},
        "overridesAtRun": [{"index": 3, "action": "exclude", "reason": "smeared"}, {"index": 2, "action": "include", "reason": "sharp"}],
        "overrides": [],  # set since the last run: not shown until the project is processed again
    }
    body = describe_replay(tmp_path, manifest, srt_path=None, georeferenced=False)
    rows = {r["index"]: r for r in body["samples"]}
    assert rows[3]["outcome"] == "left-out" and rows[3]["name"] is None and rows[3]["override"] == "exclude"
    assert rows[2]["outcome"] == "kept" and rows[2]["name"] == "forced_000002.jpg" and rows[2]["override"] == "include"
    assert rows[1]["outcome"] == "kept" and rows[1]["override"] is None
    assert body["counts"] == {"kept": 2, "left-out": 1}
