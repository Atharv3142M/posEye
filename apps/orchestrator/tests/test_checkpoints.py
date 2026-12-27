"""Independent checkpoints: the geometry against known cameras and a real run, and that the engine never gets them."""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from orchestrator import checkpoints
from orchestrator.checkpoints import CheckpointError, check_independent, compare
from orchestrator.gcp import validate_gcp_file
from orchestrator.jobs import JobStore
from orchestrator.main import app
from test_gcp_workflow import GOOD_GCP, _FakeNodeODM, _paused_job, env  # noqa: F401

REAL = Path(__file__).parent / "fixtures" / "checkpoints"
SIZE = (4000, 3000)
BROWN = {"projection_type": "brown", "focal_x": 0.85, "focal_y": 0.86, "c_x": 0.004, "c_y": -0.003, "k1": -0.05, "k2": 0.02, "k3": -0.004, "p1": 0.001, "p2": -0.002}
PERSPECTIVE = {"projection_type": "perspective", "focal": 0.9, "k1": -0.02, "k2": 0.01}
PLACE = np.array([600100.0, 5277000.0, 250.0])


def _pixel(shot: dict, lens: dict, point: np.ndarray) -> tuple[float, float]:
    """Written out from OpenSfM's camera_projections_functions.h, camera_distortions_functions.h and features.py, apart from the code under test."""
    import cv2
    x, y, z = cv2.Rodrigues(np.array(shot["rotation"]))[0] @ (point - np.array(shot["translation"]))
    u, v = x / z, y / z
    r2 = u * u + v * v
    k1, k2, k3, p1, p2 = (lens.get(k, 0) for k in ("k1", "k2", "k3", "p1", "p2"))
    radial = 1 + k1 * r2 + k2 * r2 ** 2 + k3 * r2 ** 3
    a = u * radial + 2 * p1 * u * v + p2 * (r2 + 2 * u * u)
    b = v * radial + 2 * p2 * u * v + p1 * (r2 + 2 * v * v)
    a, b = a * lens.get("focal_x", lens.get("focal")) + lens.get("c_x", 0), b * lens.get("focal_y", lens.get("focal")) + lens.get("c_y", 0)
    return a * max(SIZE) + SIZE[0] / 2 - 0.5, b * max(SIZE) + SIZE[1] / 2 - 0.5


def _flight(tmp_path: Path, lens: dict, spread: float = 15.0) -> tuple[Path, dict[str, dict]]:
    """Four cameras 60 m above the place, looking down with a slight tilt."""
    shots = {}
    for i in range(4):
        tilt = 0.05 * (i - 1.5)
        shots[f"f{i}.jpg"] = {"filename": f"f{i}.jpg", "camera": "v2 cam", "rotation": [math.pi - tilt, tilt / 2, 0.02 * i],
                              "translation": list(PLACE + [spread * (i - 1.5), spread * (i % 2), 60.0])}
    (tmp_path / "odm_georeferencing").mkdir()
    (tmp_path / "odm_report").mkdir()
    (tmp_path / "odm_georeferencing" / "proj.txt").write_text("+proj=utm +zone=33 +datum=WGS84 +units=m +no_defs")
    (tmp_path / "odm_report" / "shots.geojson").write_text(json.dumps({"features": [{"properties": s} for s in shots.values()]}))
    (tmp_path / "cameras.json").write_text(json.dumps({"cam": lens}))
    return tmp_path, shots


def _point(shots: dict, lens: dict, seen: np.ndarray, surveyed: np.ndarray, name: str = "c1", frames: int = 4) -> dict:
    return {"name": name, "xyz": tuple(surveyed), "marks": [(n, *_pixel(s, lens, seen)) for n, s in list(shots.items())[:frames]]}


SIZES = {f"f{i}.jpg": SIZE for i in range(4)}


@pytest.mark.parametrize("lens", [BROWN, PERSPECTIVE])
def test_a_known_error_is_found_with_its_direction(tmp_path, lens):
    odm, shots = _flight(tmp_path, lens)
    seen = [PLACE + [3, -4, 1], PLACE + [-8, 5, 0]]
    off = np.array([0.30, -0.10, 0.50])  # the model lies this far from the survey
    result = compare(odm, SIZES, "EPSG:32633", [_point(shots, lens, s, s - off, f"c{i}") for i, s in enumerate(seen)])
    for row in result["checkpointReport"]["points"]:
        assert [row["dx"], row["dy"], row["dz"]] == pytest.approx(off, abs=1e-5)
        assert row["pixelRms"] < 0.01 and row["framesUsed"] == 4 and 0 < row["marking3D"] < 0.2
    stats = result["checkpoints"]
    assert (stats["count"], stats["rmsX"], stats["rmsY"], stats["rmsZ"]) == (2, pytest.approx(0.3, abs=1e-5), pytest.approx(0.1, abs=1e-5), pytest.approx(0.5, abs=1e-5))
    assert stats["rms3D"] == pytest.approx(math.sqrt(0.35), abs=1e-5)
    assert result["checkpointValidation"] == "evaluated"


def test_surveys_in_other_coordinate_systems_are_converted(tmp_path):
    from rasterio.warp import transform
    odm, shots = _flight(tmp_path, BROWN)
    (lon,), (lat,) = transform("EPSG:32633", "EPSG:4326", [PLACE[0]], [PLACE[1]])
    result = compare(odm, SIZES, "EPSG:4326", [_point(shots, BROWN, PLACE, np.array([lon, lat, PLACE[2]]))])
    assert result["checkpoints"]["max3D"] < 1e-4
    result = compare(odm, SIZES, "WGS84 UTM 33N", [_point(shots, BROWN, PLACE, PLACE)])
    assert result["checkpoints"]["max3D"] < 1e-4


def test_what_cannot_be_measured_is_named_and_not_counted(tmp_path):
    odm, shots = _flight(tmp_path, BROWN)
    good = _point(shots, BROWN, PLACE, PLACE, "good")
    once = _point(shots, BROWN, PLACE, PLACE, "once", frames=1)
    lost = {**good, "name": "lost", "marks": [("f0.jpg", *good["marks"][0][1:]), ("not_placed.jpg", 10.0, 10.0)]}
    crossed = {**good, "name": "crossed", "marks": [("f0.jpg", 0.0, 1500.0), ("f3.jpg", 3999.0, 1500.0)]}
    behind = {**crossed, "name": "behind", "marks": [("f0.jpg", 3999.0, 1500.0), ("f3.jpg", 0.0, 1500.0)]}
    report = compare(odm, {**SIZES, "not_placed.jpg": SIZE}, "EPSG:32633", [good, once, lost, crossed, behind])
    rows = {p["id"]: p for p in report["checkpointReport"]["points"]}
    assert rows["good"]["problem"] is None
    assert "fewer than two" in rows["once"]["problem"] and "fewer than two" in rows["lost"]["problem"]
    assert sum("do not meet in front" in (rows[n]["problem"] or "") for n in ("crossed", "behind")) == 1  # one of the two pairs of rays runs apart
    assert "dx" not in rows["once"]
    assert report["checkpoints"]["count"] == sum(p["problem"] is None for p in rows.values()) and report["checkpointReport"]["submitted"] == 5


def test_almost_equal_views_are_refused(tmp_path):
    odm, shots = _flight(tmp_path, BROWN, spread=0.1)
    result = compare(odm, SIZES, "EPSG:32633", [_point(shots, BROWN, PLACE, PLACE)])
    assert result["checkpoints"] is None and result["checkpointValidation"] == "failed"
    assert "same direction" in result["checkpointReport"]["points"][0]["problem"]


def test_a_mark_on_the_wrong_spot_is_pointed_out(tmp_path):
    odm, shots = _flight(tmp_path, BROWN)
    p = _point(shots, BROWN, PLACE, PLACE)
    p["marks"][1] = (p["marks"][1][0], p["marks"][1][1] + 80, p["marks"][1][2])
    report = compare(odm, SIZES, "EPSG:32633", [p])["checkpointReport"]
    assert len(report["warnings"]) == 1 and "wrong spot" in report["warnings"][0]
    assert report["points"][0]["marking3D"] > 0.5  # and the figure for the marks themselves grows with it


@pytest.mark.parametrize("change, reason", [
    (lambda odm: (odm / "odm_report" / "shots.geojson").unlink(), "no camera positions"),
    (lambda odm: (odm / "cameras.json").write_text("[]"), "no camera positions"),
    (lambda odm: (odm / "odm_georeferencing" / "proj.txt").write_text("EPSG:4326"), "not in metres"),
    (lambda odm: (odm / "odm_georeferencing" / "proj.txt").write_text("EPSG:2225"), "not in metres"),  # US survey feet
])
def test_unusable_results_say_why(tmp_path, change, reason):
    odm, shots = _flight(tmp_path, BROWN)
    change(odm)
    with pytest.raises(CheckpointError, match=reason):
        compare(odm, SIZES, "EPSG:32633", [_point(shots, BROWN, PLACE, PLACE)])


def test_unknown_lens_models_are_not_guessed(tmp_path):
    odm, shots = _flight(tmp_path, BROWN)
    (odm / "cameras.json").write_text(json.dumps({"cam": {"projection_type": "fisheye", "focal": 0.5}}))
    report = compare(odm, SIZES, "EPSG:32633", [_point(shots, BROWN, PLACE, PLACE)])
    assert report["checkpoints"] is None and "fisheye" in report["checkpointReport"]["points"][0]["problem"]


# --- a real run --------------------------------------------------------------

def _real(name: str, role: str) -> tuple[str, list[dict]]:
    frames = [{"name": f"image_{i:06d}.jpg", "role": "frame", "width": 2736, "height": 1824} for i in range(1, 44)]
    v = validate_gcp_file(REAL / name, {"files": frames}, role)
    assert v.ok, v.errors
    return v.summary["crsHeader"], v.points


REAL_SIZES = {f"image_{i:06d}.jpg": (2736, 1824) for i in range(1, 44)}


def test_held_out_points_of_the_qualification_flight():
    """Issue #20: held-out surveyed points of the 0.2.0 qualification dataset give a repeatable error."""
    result = compare(REAL, REAL_SIZES, *_real("checkpoints.txt", "checkpoint"), *_real("gcp_list.txt", "control"))
    found = {p["id"]: [p["dx"], p["dy"], p["dz"]] for p in result["checkpointReport"]["points"]}
    assert found["gcp3"] == pytest.approx([-0.018, 0.104, 0.389], abs=0.001)
    assert found["gcp4"] == pytest.approx([0.102, -0.081, 1.040], abs=0.001)
    assert result["checkpoints"]["count"] == 2 and result["checkpoints"]["rms3D"] == pytest.approx(0.794, abs=0.001)
    assert result["checkpointReport"]["conversionGapM"] < 0.001 and result["checkpointReport"]["warnings"] == []


def test_the_method_agrees_with_the_engine_on_its_own_control_points():
    """The engine measures its control points itself, before it converts the model to the map projection. The two may differ by millimetres."""
    engine = {f["properties"]["id"]: f["properties"]["error"]
              for f in json.loads((REAL / "odm_georeferencing" / "ground_control_points.geojson").read_text())["features"]}
    rows = compare(REAL, REAL_SIZES, *_real("gcp_list.txt", "control"))["checkpointReport"]["points"]
    assert len(rows) == 3
    for row in rows:
        assert [row["dx"], row["dy"], row["dz"]] == pytest.approx(engine[row["id"]], abs=0.01)


def test_a_different_conversion_by_the_engine_is_reported(tmp_path):
    shutil.copytree(REAL, tmp_path / "odm")
    path = tmp_path / "odm" / "odm_georeferencing" / "ground_control_points.geojson"
    data = json.loads(path.read_text())
    data["features"][0]["geometry"]["coordinates"][2] += 0.5
    path.write_text(json.dumps(data))
    report = compare(tmp_path / "odm", REAL_SIZES, *_real("checkpoints.txt", "checkpoint"), *_real("gcp_list.txt", "control"))["checkpointReport"]
    assert report["conversionGapM"] == pytest.approx(0.5, abs=0.001) and "0.50 m apart" in report["warnings"][0]


# --- kept apart from the control points ------------------------------------------

A = {"name": "a", "xyz": (544256.7, 5320919.9, 5.0)}


def test_a_point_cannot_have_both_roles():
    assert check_independent("EPSG:32615", [A], "EPSG:32615", [{"name": "b", "xyz": (544300.0, 5320919.9, 5.0)}]) == []
    assert "both a control point and a checkpoint" in check_independent("EPSG:32615", [A], "EPSG:32615", [{"name": "a", "xyz": (544300.0, 5320919.9, 5.0)}])[0]
    # Typed again with fewer decimals, or in another coordinate system, it is still the same target.
    assert "same place" in check_independent("EPSG:32615", [A], "EPSG:32615", [{"name": "b", "xyz": (544256.74, 5320919.9, 5.0)}])[0]
    from rasterio.warp import transform
    (lon,), (lat,) = transform("EPSG:32615", "EPSG:4326", [544256.7], [5320919.9])
    assert "same place" in check_independent("EPSG:32615", [A], "EPSG:4326", [{"name": "b", "xyz": (lon, lat, 5.0)}])[0]


def test_unusable_coordinate_systems_are_refused_before_the_engine_runs():
    assert "not known" in check_independent(None, [], "EPSG:999999", [A])[0]
    assert "order of X and Y" in check_independent(None, [], "EPSG:4326", [A])[0]
    # Latitude and longitude in the wrong order are a valid place, only not here.
    place = {"name": "a", "xyz": (16.476, 47.643, 460.0)}
    assert check_independent(None, [], "EPSG:4326", [place], (16.475, 47.642)) == []
    assert "km from the flight" in check_independent(None, [], "EPSG:4326", [{**place, "xyz": (47.643, 16.476, 460.0)}], (16.475, 47.642))[0]


CHECK = (
    "EPSG:32615\n"
    "544280.0 5320935.0 6 15 17 image_000001.jpg chk1\n"
    "544280.0 5320935.0 6 25 27 image_000002.jpg chk1\n"
)


@pytest.fixture
def check(env):  # noqa: F811
    path = env.tmp / "my checks.txt"
    path.write_text(CHECK, encoding="utf-8")
    return path


def test_the_engine_never_gets_the_checkpoints(env, check):  # noqa: F811
    store, job = _paused_job(env)
    v = store.submit_gcp(job, env.gcp, check)
    assert v.ok, v.errors
    assert job.gcp["pointCount"] == 3 and job.gcp["checkpointCount"] == 1 and job.gcp["check"]["pointRole"] == "checkpoint"
    store.resume_with_gcp(job)
    assert job.stage == "ready", job.message
    call = _FakeNodeODM.calls[0]
    assert call["extras"] == [("gcp_list.txt", GOOD_GCP)] and not any(n.endswith(".txt") for n in call["images"])
    assert "chk1" not in json.dumps(call)
    # This stand-in for the engine reports no cameras. That is said, and the model is kept.
    assert job.accuracy["checkpointValidation"] == "failed" and "no camera positions" in job.accuracy["checkpointReport"]["problem"]
    assert job.accuracy["checkpoints"] is None and job.accuracy["controlPoints"]
    assert job.georeferencing["checkpointValidationStatus"] == "unvalidated"
    saved = JobStore(env.root).get(job.id)
    assert saved.gcp["check"]["sha256"] == job.gcp["check"]["sha256"] and saved.accuracy == job.accuracy


def test_the_result_is_kept_with_the_project_and_its_record(env, check, monkeypatch):  # noqa: F811
    store, job = _paused_job(env)
    assert store.submit_gcp(job, env.gcp, check).ok
    asked = []
    real = compare(REAL, REAL_SIZES, *_real("checkpoints.txt", "checkpoint"))
    monkeypatch.setattr(checkpoints, "compare", lambda *a: asked.append(a) or real)
    store.resume_with_gcp(job)
    (_, sizes, header, points, control_header, control), = asked
    assert (header, control_header) == ("EPSG:32615", "EPSG:32615") and sizes["image_000001.jpg"] == (64, 48)
    assert [p["name"] for p in points] == ["chk1"] and [p["name"] for p in control] == ["gcp1", "gcp2", "gcp3"]
    assert job.accuracy["checkpoints"]["count"] == 2 and job.accuracy["accuracyKind"] == "control_residuals"
    assert job.georeferencing["checkpointValidationStatus"] == "evaluated"
    record = json.loads((job.work_dir / "project_manifest.json").read_text())
    assert record["checkpoints"] == {"sha256": job.gcp["check"]["sha256"], "crsHeader": "EPSG:32615", "pointCount": 1, "observationCount": 2}
    assert record["result"]["checkpointError"]["rms3D"] == pytest.approx(0.794, abs=0.001)
    assert "5320935" not in json.dumps(record)  # the record holds no coordinates


def test_checkpoints_alone_test_a_project_placed_by_gps(env, check):  # noqa: F811
    store, job = _paused_job(env)
    _FakeNodeODM.geojson = None
    assert store.submit_gcp(job, None, check).ok
    options = {o["name"] for o in store._engine_options(job)}
    store.resume_with_gcp(job)
    assert job.stage == "ready" and _FakeNodeODM.calls[0]["extras"] == []
    assert "skip-report" not in options  # the report holds the cameras
    assert job.gcp["pointCount"] == 0 and "engineResiduals" not in job.gcp
    assert job.georeferencing["metricScaleStatus"] == "approximate_consumer_gps"
    assert json.loads((job.work_dir / "project_manifest.json").read_text())["groundControl"] is None


def test_checkpoints_alone_need_gps(env, check):  # noqa: F811
    store, job = _paused_job(env)
    job.geotagged = 0
    assert "GPS" in store.submit_gcp(job, None, check).errors[0] and job.stage == "awaiting_gcp"
    assert "Choose a file" in store.submit_gcp(job, None, None).errors[0]


def test_a_refused_checkpoint_file_leaves_nothing_behind(env, check):  # noqa: F811
    store, job = _paused_job(env)
    check.write_text(CHECK.replace("chk1", "gcp1"), encoding="utf-8")
    v = store.submit_gcp(job, env.gcp, check)
    assert "both a control point" in v.errors[0] and job.stage == "awaiting_gcp"
    assert not list(job.work_dir.glob("*.txt"))


def test_a_checkpoint_file_changed_later_is_not_used(env, check):  # noqa: F811
    store, job = _paused_job(env)
    assert store.submit_gcp(job, env.gcp, check).ok
    kept = job.work_dir / "checkpoints.txt"
    kept.write_text(CHECK.replace(" 6 ", " 9 "), encoding="utf-8")
    store.resume_with_gcp(job)
    assert job.stage == "ready" and "has changed" in job.accuracy["checkpointReport"]["problem"]


# --- the tagger's service ----------------------------------------------------------

@pytest.fixture
def client(env, monkeypatch):  # noqa: F811
    store, job = _paused_job(env)
    monkeypatch.setattr("orchestrator.main.store", store)
    return TestClient(app), job


POINTS = [{"id": "g1", "x": 544256.7, "y": 5320919.9, "z": 5, "role": "control"}, {"id": "c1", "x": 544280.0, "y": 5320935.0, "z": 6, "role": "checkpoint"},
          {"id": "unmarked", "x": 1, "y": 2, "z": 3, "role": "checkpoint"}]
MARKS = [{"pointId": p, "frame": f"image_00000{i}.jpg", "px": 10 + i, "py": 12} for p in ("g1", "c1") for i in (1, 2, 3)]


def test_export_writes_each_role_to_its_own_file(client):
    api, job = client
    body = {"crsHeader": "EPSG:32615", "points": POINTS, "observations": MARKS}
    res = api.post(f"/jobs/{job.id}/gcp/export", json=body).json()
    assert res["ok"], res
    control, check = Path(res["path"]).read_text(), Path(res["checkPath"]).read_text()
    assert "g1" in control and "c1" not in control and "c1" in check and "g1" not in check
    assert res["summary"]["pointCount"] == 1 and res["checkSummary"]["pointCount"] == 1
    assert any(w.startswith("unmarked: not marked") for w in res["warnings"])

    # A failed export keeps the last good files; one without checkpoints removes theirs.
    bad = api.post(f"/jobs/{job.id}/gcp/export", json={**body, "points": [POINTS[0], {**POINTS[1], "x": POINTS[0]["x"], "y": POINTS[0]["y"]}]}).json()
    assert not bad["ok"] and "same place" in bad["errors"][0] and Path(res["checkPath"]).read_text() == check
    res = api.post(f"/jobs/{job.id}/gcp/export", json={**body, "points": [{**p, "role": "control"} for p in POINTS]}).json()
    assert res["ok"] and res["checkPath"] is None and [p.name for p in Path(res["path"]).parent.iterdir()] == ["gcp_list.txt"]
    res = api.post(f"/jobs/{job.id}/gcp/export", json={**body, "points": [{**p, "role": "checkpoint"} for p in POINTS]}).json()
    assert res["ok"] and res["path"] is None
    started = []
    from orchestrator import main
    main.store.resume_with_gcp = lambda j: started.append(j.id)
    assert api.post(f"/jobs/{job.id}/gcp", json={"checkPath": res["checkPath"]}).status_code == 200


def test_unfinished_marks_survive_a_restart(client, env):  # noqa: F811
    api, job = client
    url = f"/jobs/{job.id}/gcp/draft"
    assert api.get(url).json() == {"draft": None, "note": None}
    draft = {"crsHeader": "EPSG:326", "points": [{"key": "p1", "id": "GCP1", "x": "54425", "y": "", "z": "-", "role": "checkpoint"}],
             "observations": [{"pointKey": "p1", "frame": "image_000001.jpg", "px": 1.25, "py": 2}], "nextKey": 2}
    assert api.post(url, json=draft).status_code == 200
    from orchestrator import main
    main.store = JobStore(env.root)
    assert api.get(url).json() == {"draft": draft, "note": None}

    # A file that cannot be read is set aside, never overwritten.
    folder = job.work_dir / "gcp_tagger"
    (folder / "tag_draft.json").write_text('{"schema": "poseye.tag-draft", "schemaVersion": 99}')
    res = api.get(url).json()
    assert res["draft"] is None and "could not be read" in res["note"]
    assert any("99" in p.read_text() for p in folder.glob("tag_draft.unreadable-*.json"))
    assert api.post(url, json={**draft, "points": [{**draft["points"][0], "role": "maybe"}]}).status_code == 422
