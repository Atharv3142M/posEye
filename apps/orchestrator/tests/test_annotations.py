"""Measurements on the map, checked against shapes whose lengths and areas are known, and the files they are exported to."""
from __future__ import annotations

import csv
import io
import json
import math
import sqlite3
import struct

import numpy as np
import pytest
from fastapi.testclient import TestClient
from rasterio.crs import CRS
from rasterio.transform import from_origin

import orchestrator.main as main_mod
from orchestrator import annotations, terrain
from orchestrator.jobs import JobStore
from test_terrain import CELL, EMPTY, LEFT, TOP, UTM, _plane, _write

SQUARE = [(LEFT + 20, TOP - 20), (LEFT + 60, TOP - 20), (LEFT + 60, TOP - 50), (LEFT + 20, TOP - 50)]  # 40 m by 30 m
FROM = {"savedBy": "test", "project": {"id": "p", "name": "Wehr Süd"}, "positionsFrom": "drone GPS", "heightFiles": {"dsm": "ab", "dtm": None}}


def _measure(work_dir, kind, points, crs=UTM):
    return annotations.measure(work_dir, crs, kind, points)[0]


def test_lengths_and_areas_of_known_shapes(tmp_path):
    line = _measure(tmp_path, "line", [(LEFT, TOP), (LEFT + 3, TOP + 4), (LEFT + 3, TOP + 16)])
    assert line == {"lengthM": 17, "dsm": None, "dtm": None}
    assert _measure(tmp_path, "area", SQUARE) == {"areaM2": 1200, "perimeterM": 140, "dsm": None, "dtm": None}
    assert _measure(tmp_path, "area", SQUARE[::-1])["areaM2"] == 1200, "the direction does not matter"
    concave = [(LEFT, TOP), (LEFT + 10, TOP), (LEFT + 10, TOP + 10), (LEFT + 5, TOP + 2), (LEFT, TOP + 10)]
    assert _measure(tmp_path, "area", concave)["areaM2"] == pytest.approx(60, abs=1e-9)
    circle = [(LEFT + 50 * math.cos(a), TOP + 50 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 361)[:-1]]
    assert _measure(tmp_path, "area", circle)["areaM2"] == pytest.approx(180 * 2500 * math.sin(math.radians(1)), rel=1e-9)


def test_a_small_area_keeps_its_digits_although_coordinates_are_in_the_millions(tmp_path):
    x, y = 476000.123, 4046100.456
    centimetre = [(x, y), (x + 0.01, y), (x + 0.01, y + 0.01), (x, y + 0.01)]
    assert _measure(tmp_path, "area", centimetre)["areaM2"] == pytest.approx(1e-4, rel=1e-6)


def test_lengths_are_metres_whatever_the_unit_of_the_coordinates(tmp_path):
    feet = CRS.from_epsg(2277)  # Texas Central, US survey feet
    x, y = 3_100_000.0, 10_070_000.0
    foot = 1200 / 3937
    assert _measure(tmp_path, "line", [(x, y), (x + 1000, y)], feet)["lengthM"] == pytest.approx(1000 * foot)
    assert _measure(tmp_path, "area", [(x, y), (x + 100, y), (x + 100, y + 100)], feet)["areaM2"] == pytest.approx(5000 * foot**2)


@pytest.mark.parametrize("east, north", [(0.0, 0.0), (0.5, 0.0), (0.3, -0.4), (-1.0, 1.0)])
def test_a_plane_is_longer_and_larger_by_its_slope(tmp_path, east, north):
    _write(tmp_path, "dsm", _plane(400, 400, east, north))
    steeper = math.sqrt(1 + east**2 + north**2)
    found = _measure(tmp_path, "area", SQUARE)["dsm"]
    assert found == {"areaM2": pytest.approx(1200 * steeper, rel=1e-5), "missing": 0}
    # Up, across and back again, with one leg shorter than the metre that heights are averaged over.
    corners = [(LEFT + 20, TOP - 20), (LEFT + 80, TOP - 20), (LEFT + 80, TOP - 100), (LEFT + 80, TOP - 97), (LEFT + 20, TOP - 97)]
    expected = sum(math.hypot(math.dist(a, b), east * (b[0] - a[0]) + north * (b[1] - a[1])) for a, b in zip(corners, corners[1:]))
    assert _measure(tmp_path, "line", corners)["dsm"]["lengthM"] == pytest.approx(expected, rel=0.004)


def test_a_dome_has_the_area_of_a_sphere_cap(tmp_path):
    """Radius 100 m, cut off 60 m from its middle: 2 * pi * r * h, where the flat circle is only pi * 60**2."""
    r, c = np.mgrid[:600, :600] + 0.5
    away = np.hypot(r * 0.25 - 75, c * 0.25 - 75)
    _write(tmp_path, "dtm", np.sqrt(np.maximum(100.0**2 - away**2, 0)), transform=from_origin(LEFT, TOP, 0.25, 0.25))
    circle = [(LEFT + 75 + 60 * math.cos(a), TOP - 75 + 60 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 361)[:-1]]
    assert _measure(tmp_path, "area", circle)["dtm"]["areaM2"] == pytest.approx(2 * math.pi * 100 * (100 - 80), rel=1e-3)
    across = [(LEFT + 15, TOP - 75), (LEFT + 135, TOP - 75)]
    assert _measure(tmp_path, "line", across)["dtm"]["lengthM"] == pytest.approx(2 * 100 * math.asin(0.6), rel=2e-3)


def test_noise_of_single_cells_does_not_lengthen_anything(tmp_path):
    _write(tmp_path, "dsm", 100 + np.random.default_rng(3).normal(0, 0.05, (1300, 1300)), transform=from_origin(LEFT, TOP, 0.05, 0.05))
    assert _measure(tmp_path, "area", SQUARE)["dsm"]["areaM2"] == pytest.approx(1200, rel=1e-3)
    assert _measure(tmp_path, "line", SQUARE[:2])["dsm"]["lengthM"] == pytest.approx(40, rel=1e-3)


@pytest.mark.parametrize("size", [0.05, 0.4, 3.0])
def test_areas_smaller_than_one_square_metre_follow_the_slope_too(tmp_path, size):
    _write(tmp_path, "dsm", _plane(400, 400, east=1.0))
    x, y = LEFT + 30.3, TOP - 30.7
    assert _measure(tmp_path, "area", [(x, y), (x + size, y), (x + size, y + size), (x, y + size)])["dsm"]["areaM2"] == pytest.approx(size**2 * math.sqrt(2), rel=1e-4)


def test_gaps_are_reported_and_not_guessed_at(tmp_path):
    z = _plane(400, 400, east=0.5)
    z[60:80, 40:80] = EMPTY  # 20 m by 10 m of the square
    _write(tmp_path, "dsm", z)
    area, line = _measure(tmp_path, "area", SQUARE), _measure(tmp_path, "line", [(LEFT + 25, TOP - 25), (LEFT + 25, TOP - 45)])
    assert area["areaM2"] == 1200 and area["dsm"]["areaM2"] is None
    assert 200 / 1200 < area["dsm"]["missing"] < 1.3 * 200 / 1200, "the squares beside the gap have no slope either"
    assert line["lengthM"] == 20 and line["dsm"]["lengthM"] is None and line["dsm"]["missing"] == pytest.approx(0.5, abs=0.03)
    outside = [(x + 5000, y) for x, y in SQUARE]
    assert _measure(tmp_path, "area", outside)["dsm"] == {"areaM2": None, "missing": 1}
    assert _measure(tmp_path, "line", outside)["dsm"] == {"lengthM": None, "missing": 1}
    assert _measure(tmp_path, "note", outside[:1])["dsm"] == {"heightM": None}


def test_heights_the_map_leaves_out_are_not_measured_on(tmp_path):
    _write(tmp_path, "dsm", _plane(), crs=CRS.from_epsg(32632))
    _write(tmp_path, "dtm", _plane())
    found = _measure(tmp_path, "note", [(LEFT + 5, TOP - 5)])
    assert found == {"dsm": None, "dtm": {"heightM": 100}}


BOWTIE = [(LEFT, TOP), (LEFT + 10, TOP + 10), (LEFT + 10, TOP), (LEFT, TOP + 10)]


@pytest.mark.parametrize("kind, points, reason", [
    ("line", [(LEFT, TOP)], "too few"), ("area", SQUARE[:2], "too few"), ("note", [], "too few"),
    ("line", [(LEFT + i, TOP) for i in range(501)], "more than 500"),
    ("line", [(LEFT, TOP), (LEFT, TOP), (LEFT + 1, TOP)], "same place"), ("area", [*SQUARE, SQUARE[0]], "same place"),
    ("area", BOWTIE, "crosses"),
    ("area", [(LEFT, TOP), (LEFT + 10, TOP), (LEFT + 5, TOP)], "crosses"),
    ("area", [(LEFT, TOP), (LEFT + 10, TOP), (LEFT + 10, TOP + 10), (LEFT + 5, TOP), (LEFT, TOP + 10)], "crosses"),
    ("note", [(1e30, TOP)], "outside"),
])
def test_a_drawing_without_a_clear_meaning_is_refused(tmp_path, kind, points, reason):
    with pytest.raises(annotations.AnnotationError, match=reason):
        _measure(tmp_path, kind, points)


def test_drawings_are_kept_with_their_coordinate_system(tmp_path):
    _write(tmp_path, "dsm", _plane())
    first = annotations.add(tmp_path, UTM, FROM, "area", SQUARE)
    second = annotations.add(tmp_path, UTM, FROM, "area", SQUARE[:3])
    assert [first["name"], second["name"]] == ["Area 1", "Area 2"]
    annotations.describe(tmp_path, UTM, FROM, first["id"], "Überlauf", "two\nlines")
    annotations.remove(tmp_path, UTM, FROM, second["id"])
    saved = json.loads((tmp_path / "annotations.json").read_text(encoding="utf-8"))
    assert saved["schemaVersion"] == 1 and saved["crs"]["epsg"] == 32652 and saved["project"] == FROM["project"] and saved["heightFiles"] == FROM["heightFiles"]
    (item,) = annotations.read(tmp_path, UTM)["items"]
    assert (item["name"], item["note"]) == ("Überlauf", "two\nlines") and item["points"] == [list(p) for p in SQUARE] and item["measured"]["areaM2"] == 1200
    assert annotations.add(tmp_path, UTM, FROM, "area", SQUARE)["name"] == "Area 1", "the first free number"
    with pytest.raises(KeyError):
        annotations.remove(tmp_path, UTM, FROM, second["id"])
    # The same system written the way ODM does, without a name or code.
    assert annotations.read(tmp_path, CRS.from_string("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs"))["items"]


@pytest.mark.parametrize("change, reason", [
    (lambda d: "{", "damaged"), (lambda d: json.dumps([]), "damaged"),
    (lambda d: json.dumps({**d, "schemaVersion": 2}), "newer version"),
    (lambda d: json.dumps({**d, "crs": {}}), "damaged"),
    (lambda d: json.dumps({**d, "items": [{"id": "a"}]}), "damaged"),
    (lambda d: json.dumps({**d, "crs": {"wkt": CRS.from_epsg(32632).to_wkt()}}), "another coordinate system"),
])
def test_a_file_that_cannot_be_used_is_never_overwritten(tmp_path, change, reason):
    annotations.add(tmp_path, UTM, FROM, "note", SQUARE[:1])
    path = tmp_path / "annotations.json"
    path.write_text(change(json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8")
    before = path.read_bytes()
    for attempt in (lambda: annotations.read(tmp_path, UTM), lambda: annotations.add(tmp_path, UTM, FROM, "note", SQUARE[:1])):
        with pytest.raises(annotations.AnnotationsUnusable, match=reason):
            attempt()
    assert path.read_bytes() == before


@pytest.fixture
def three(tmp_path):
    _write(tmp_path, "dsm", _plane(400, 400, east=0.5))
    for kind, points in (("note", SQUARE[:1]), ("line", SQUARE[:3]), ("area", SQUARE)):  # the square runs clockwise
        annotations.add(tmp_path, UTM, FROM, kind, points)
    annotations.describe(tmp_path, UTM, FROM, annotations.read(tmp_path, UTM)["items"][2]["id"], 'Überlauf, "Süd"', "")
    return tmp_path


def test_geojson_is_in_longitude_and_latitude_and_names_where_it_came_from(three):
    data = json.loads(annotations.export(three, UTM, "measurements.geojson", {}))
    note, line, area = data["features"]
    assert [f["geometry"]["type"] for f in data["features"]] == ["Point", "LineString", "Polygon"]
    # EPSG:32652 has its middle at 129 E. Independent of PROJ: 1 degree of longitude is about 90 km at 36.56 N.
    lon, lat = note["geometry"]["coordinates"]
    assert (lon, lat) == (pytest.approx(129 - 23.98 / 89.5, abs=2e-3), pytest.approx(36.56, abs=0.02))
    (ring,) = area["geometry"]["coordinates"]
    assert ring[0] == ring[-1] and len(ring) == 5
    assert annotations._signed_area(ring[:-1]) > 0, "anticlockwise, as RFC 7946 asks"
    assert area["properties"]["area_m2"] == 1200 and area["properties"]["surface_area_m2"] == pytest.approx(1200 * math.sqrt(1.25), rel=1e-5)
    assert line["properties"]["length_m"] == 70 and line["properties"]["ground_length_m"] is None
    assert data["poseye"]["crs"]["epsg"] == 32652 and data["poseye"]["project"] == FROM["project"]


def test_csv_opens_as_a_table_with_exact_coordinates(three):
    raw = annotations.export(three, UTM, "measurements.csv", {})
    assert raw.startswith(b"\xef\xbb\xbf")
    note, line, area = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    assert area["name"] == 'Überlauf, "Süd"' and float(area["area_m2"]) == 1200 and area["length_m"] == ""
    assert note["geometry_wkt"] == "POINT (476020.0000 4046080.0000)" and note["crs"] == "EPSG:32652" and float(note["surface_height_m"]) == pytest.approx(110.125)
    assert line["geometry_wkt"].startswith("LINESTRING (476020.0000 4046080.0000, ") and line["positions_from"] == "drone GPS"


def test_geopackage_keeps_the_projects_own_coordinates(three):
    con = sqlite3.connect(":memory:")
    con.deserialize(annotations.export(three, UTM, "measurements.gpkg", {}))
    assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",) and not con.execute("PRAGMA foreign_key_check").fetchall()
    assert con.execute("PRAGMA application_id").fetchone()[0] == int.from_bytes(b"GPKG", "big")
    assert con.execute("SELECT table_name, min_x, max_y, srs_id FROM gpkg_contents ORDER BY table_name DESC").fetchall() == [
        ("notes", LEFT + 20, TOP - 20, 32652), ("lines", LEFT + 20, TOP - 20, 32652), ("areas", LEFT + 20, TOP - 20, 32652)]
    name, area, blob = con.execute("SELECT name, area_m2, geom FROM areas").fetchone()
    assert name == 'Überlauf, "Süd"' and area == 1200
    assert blob[:8] == b"GP\x00\x01" + struct.pack("<i", 32652) and struct.unpack("<BIII", blob[8:21]) == (1, 3, 1, 5)
    assert struct.unpack("<2d", blob[21:37]) == (LEFT + 20, TOP - 50)


def test_the_service_measures_keeps_and_exports(tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    client = TestClient(main_mod.app)
    job = store.create(tmp_path_factory.mktemp("in") / "video.mp4", name="Weir")
    _write(job.work_dir, "dsm", _plane(400, 400))
    geo = job.work_dir / "odm" / "odm_georeferencing"
    geo.mkdir()
    (geo / "proj.txt").write_text("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs", encoding="utf-8")
    url = f"/jobs/{job.id}/map"
    line = {"type": "line", "points": SQUARE[:2]}
    assert client.post(f"{url}/annotations", json=line).status_code == 409, "not finished"
    job.stage, job.is_georeferenced = "ready", True
    assert client.get(f"{url}/annotations").json() == [] and client.get(f"/jobs/{job.id}/assets/measurements.csv").status_code == 404
    found = client.post(f"{url}/measure", json=line).json()
    assert found["measured"]["lengthM"] == 40 and found["profile"]["dsm"] == [100] * 81
    assert client.get(f"{url}/annotations").json() == [], "measuring alone keeps nothing"
    item = client.post(f"{url}/annotations", json=line).json()
    changed = client.post(f"{url}/annotations/{item['id']}", json={"name": "Crest", "note": ""}).json()
    assert changed["name"] == "Crest" and client.get(f"{url}/annotations").json() == [changed]
    for asset in annotations.EXPORTS:
        assert b"Crest" in client.get(f"/jobs/{job.id}/assets/{asset}").content, asset
    bowtie = client.post(f"{url}/annotations", json={"type": "area", "points": BOWTIE})
    assert bowtie.status_code == 422 and "crosses" in bowtie.json()["detail"]
    for bad in ({"type": "circle", "points": SQUARE}, {"type": "line", "points": [[1, 2, 3], [4, 5, 6]]}, {"type": "line", "points": [["a", 1], [2, 3]]}):
        assert client.post(f"{url}/annotations", json=bad).status_code == 422, bad
    assert client.post(f"{url}/measure", content='{"type": "note", "points": [[NaN, 1]]}').status_code == 422
    assert client.post(f"{url}/annotations/{item['id']}", json={"name": "", "note": ""}).status_code == 422
    assert client.delete(f"{url}/annotations/{item['id']}").status_code == 200
    assert client.delete(f"{url}/annotations/{item['id']}").status_code == 404
    (job.work_dir / "annotations.json").write_text("{", encoding="utf-8")
    assert "damaged" in client.get(f"{url}/annotations").json()["detail"]


# Volumes: the surfaces are flat or stepped by known amounts, and the outline covers 40 by 30 m, so every answer is known exactly.
def _flat(height: float, **kw) -> np.ndarray:
    return np.full((400, 400), height, dtype=float)


def test_fill_above_a_level_plane_is_the_height_times_the_outline(tmp_path):
    _write(tmp_path, "dsm", _flat(102))
    found = annotations.volume(tmp_path, UTM, SQUARE, "dsm", 100.0)
    assert found["fillM3"] == pytest.approx(2 * 1200) and found["cutM3"] == 0 and found["netM3"] == pytest.approx(2400)
    assert found["areaM2"] == pytest.approx(1200) and found["missing"] == 0 and found["base"] == {"heightM": 100.0}


def test_cut_and_fill_are_counted_apart(tmp_path):
    z = _flat(102)
    z[:, 80:] = 97  # the outline is split at 40 m from its left edge: 20 m by 30 m on each side
    _write(tmp_path, "dsm", z)
    found = annotations.volume(tmp_path, UTM, SQUARE, "dsm", 100.0)
    assert found["fillM3"] == pytest.approx(2 * 600) and found["cutM3"] == pytest.approx(3 * 600)
    assert found["netM3"] == pytest.approx(-600)


def test_a_stockpile_is_the_surface_above_the_ground_below_it(tmp_path):
    _write(tmp_path, "dsm", _flat(105))
    _write(tmp_path, "dtm", _flat(100))
    assert annotations.volume(tmp_path, UTM, SQUARE, "dsm", "dtm")["fillM3"] == pytest.approx(5 * 1200)
    cut = annotations.volume(tmp_path, UTM, SQUARE, "dtm", "dsm")
    assert cut["cutM3"] == pytest.approx(5 * 1200) and cut["fillM3"] == 0


def test_a_difference_within_the_tolerance_is_the_engine_noise(tmp_path):
    _write(tmp_path, "dsm", _flat(100.03))
    found = annotations.volume(tmp_path, UTM, SQUARE, "dsm", 100.0)
    assert found["fillM3"] == 0 and found["cutM3"] == 0
    assert found["toleranceM3"] == pytest.approx(terrain.VOLUME_TOLERANCE_M * 1200)


def test_cells_of_different_size_and_offset_line_up(tmp_path):
    _write(tmp_path, "dsm", _flat(102))
    dtm = np.full((800, 800), 100.0)
    _write(tmp_path, "dtm", dtm, transform=from_origin(LEFT + 0.25, TOP - 0.25, 0.25, 0.25))
    assert annotations.volume(tmp_path, UTM, SQUARE, "dsm", "dtm")["fillM3"] == pytest.approx(2 * 1200, rel=1e-6)


def test_a_gap_of_whole_squares_is_counted_and_a_large_one_is_not_known(tmp_path):
    z = _flat(102)
    z[80:82, 50:60] = EMPTY  # five whole squares of the outline
    _write(tmp_path, "dsm", z)
    found = annotations.volume(tmp_path, UTM, SQUARE, "dsm", 100.0)
    assert found["missing"] == pytest.approx(5 / 1200) and found["fillM3"] == pytest.approx(2 * 1195)
    z[90:140, 40:80] = EMPTY  # a sixth of the outline is empty
    _write(tmp_path, "dsm", z)
    assert annotations.volume(tmp_path, UTM, SQUARE, "dsm", 100.0)["fillM3"] is None


@pytest.mark.parametrize("surface, base, message", [
    ("dsm", "dsm", "different surface"),
    ("dsm", "dtm", "DTM"),
    ("dtm", 100.0, "DTM"),
    ("dsm", float("nan"), "not a number"),
    ("dsm", 100.0, "at least three"),
])
def test_a_volume_that_cannot_mean_anything_is_refused(tmp_path, surface, base, message):
    _write(tmp_path, "dsm", _flat(102))
    points = SQUARE[:2] if message == "at least three" else SQUARE
    with pytest.raises(annotations.AnnotationError, match=message):
        annotations.volume(tmp_path, UTM, points, surface, base)


def test_the_service_measures_a_volume_and_keeps_nothing(tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    client = TestClient(main_mod.app)
    job = store.create(tmp_path_factory.mktemp("in") / "video.mp4", name="Pile")
    _write(job.work_dir, "dsm", _flat(102))
    geo = job.work_dir / "odm" / "odm_georeferencing"
    geo.mkdir()
    (geo / "proj.txt").write_text("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs", encoding="utf-8")
    job.stage, job.is_georeferenced = "ready", True
    url = f"/jobs/{job.id}/map/volume"
    found = client.post(url, json={"surface": "dsm", "base": {"type": "plane", "heightM": 100}, "points": SQUARE}).json()
    assert found["fillM3"] == pytest.approx(2400)
    assert client.post(url, json={"surface": "dsm", "base": {"type": "plane"}, "points": SQUARE}).status_code == 422
    assert client.post(url, json={"surface": "dsm", "base": {"type": "layer"}, "points": SQUARE}).status_code == 422
    assert client.post(url, json={"surface": "dsm", "base": {"type": "layer", "layer": "dsm"}, "points": SQUARE}).status_code == 422
    assert client.get(f"/jobs/{job.id}/map/annotations").json() == []


def test_a_volume_is_kept_with_its_area_and_goes_into_the_exports(tmp_path):
    _write(tmp_path, "dsm", _flat(102))
    area = annotations.add(tmp_path, UTM, FROM, "area", SQUARE)
    assert "volume" not in area
    saved = annotations.save_volume(tmp_path, UTM, FROM, area["id"], "dsm", 100.0)
    assert saved["fillM3"] == pytest.approx(2400) and saved["uncertaintyM3"] == pytest.approx(terrain.VERTICAL_ERROR_M * 1200)
    kept = annotations.read(tmp_path, UTM)["items"][0]["volume"]
    assert kept["fillM3"] == pytest.approx(2400) and kept["savedAt"]
    rows = list(csv.DictReader(io.StringIO(annotations.export(tmp_path, UTM, "measurements.csv", {}).decode("utf-8-sig"))))
    assert rows[0]["fill_m3"] == "2400.0" and rows[0]["volume_base"] == "plane at 100.0 m" and rows[0]["volume_surface"] == "dsm"
    con = sqlite3.connect(":memory:")
    con.deserialize(annotations.export(tmp_path, UTM, "measurements.gpkg", {}))
    fill, base = con.execute("SELECT fill_m3, volume_base FROM areas").fetchone()
    assert fill == pytest.approx(2400) and base == "plane at 100.0 m"
    annotations.remove_volume(tmp_path, UTM, FROM, area["id"])
    assert "volume" not in annotations.read(tmp_path, UTM)["items"][0]


def test_a_volume_goes_only_on_an_area_and_a_gone_area_is_reported(tmp_path):
    _write(tmp_path, "dsm", _flat(102))
    line = annotations.add(tmp_path, UTM, FROM, "line", SQUARE[:2])
    with pytest.raises(annotations.AnnotationError, match="Only an area"):
        annotations.save_volume(tmp_path, UTM, FROM, line["id"], "dsm", 100.0)
    with pytest.raises(KeyError):
        annotations.save_volume(tmp_path, UTM, FROM, "nope", "dsm", 100.0)


def _map_client(tmp_path_factory, monkeypatch, statuses):
    """A finished, georeferenced project whose eligibility statuses are given, so the endpoints can be tried without a real flight."""
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    monkeypatch.setattr(main_mod, "_statuses_of", lambda job_id: statuses)
    job = store.create(tmp_path_factory.mktemp("in") / "video.mp4", name="Pile")
    _write(job.work_dir, "dsm", _flat(102))
    geo = job.work_dir / "odm" / "odm_georeferencing"
    geo.mkdir()
    (geo / "proj.txt").write_text("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs", encoding="utf-8")
    job.stage, job.is_georeferenced = "ready", True
    return TestClient(main_mod.app), job


RELATIVE = {"distance": "relative", "area": "relative", "volume": "relative"}


def test_an_invalid_volume_is_refused_and_nothing_is_saved(tmp_path_factory, monkeypatch):
    client, job = _map_client(tmp_path_factory, monkeypatch, {**RELATIVE, "volume": "invalid"})
    body = {"surface": "dsm", "base": {"type": "plane", "heightM": 100}, "points": SQUARE}
    refused = client.post(f"/jobs/{job.id}/map/volume", json=body)
    assert refused.status_code == 409 and "withheld" in refused.json()["detail"]
    assert "fillM3" not in refused.text and "2400" not in refused.text
    area = client.post(f"/jobs/{job.id}/map/annotations", json={"type": "area", "points": SQUARE}).json()
    assert client.post(f"/jobs/{job.id}/map/annotations/{area['id']}/volume", json={"surface": "dsm", "base": {"type": "plane", "heightM": 100}}).status_code == 409
    listed = client.get(f"/jobs/{job.id}/map/annotations").json()
    assert "volume" not in listed[0] and "withheld" not in listed[0]
    assert "volume" not in annotations.read(job.work_dir, UTM)["items"][0]


def test_an_invalid_distance_withholds_lengths_but_keeps_the_drawing_and_relative_areas(tmp_path_factory, monkeypatch):
    client, job = _map_client(tmp_path_factory, monkeypatch, {**RELATIVE, "distance": "invalid"})
    line = {"type": "line", "points": SQUARE[:2]}
    assert client.post(f"/jobs/{job.id}/map/measure", json=line).status_code == 409
    saved = client.post(f"/jobs/{job.id}/map/annotations", json=line).json()
    assert saved["measured"] == {} and saved["withheld"] == ["distance"] and saved["points"] == [list(p) for p in SQUARE[:2]]
    assert client.get(f"/jobs/{job.id}/map/annotations").json()[0]["measured"] == {}
    area = client.post(f"/jobs/{job.id}/map/measure", json={"type": "area", "points": SQUARE})
    assert area.status_code == 200 and area.json()["measured"]["areaM2"] == pytest.approx(1200)


def test_numbers_saved_before_a_status_turned_invalid_are_not_shown_or_exported(tmp_path, monkeypatch):
    _write(tmp_path, "dsm", _flat(102))
    annotations.add(tmp_path, UTM, FROM, "area", SQUARE)
    annotations.save_volume(tmp_path, UTM, FROM, annotations.read(tmp_path, UTM)["items"][0]["id"], "dsm", 100.0)
    statuses = {"distance": "relative", "area": "invalid", "volume": "invalid"}
    item = annotations.withhold(annotations.read(tmp_path, UTM)["items"][0], statuses)
    assert item["measured"] == {} and "volume" not in item and item["withheld"] == ["area", "volume"]
    assert item["points"] == [list(p) for p in SQUARE] and item["name"] == "Area 1"
    csv_text = annotations.export(tmp_path, UTM, "measurements.csv", statuses).decode("utf-8-sig")
    assert "2400" not in csv_text and "1200" not in csv_text and "Area 1" in csv_text
    con = sqlite3.connect(":memory:")
    con.deserialize(annotations.export(tmp_path, UTM, "measurements.gpkg", statuses))
    assert con.execute("SELECT area_m2, fill_m3 FROM areas").fetchone() == (None, None)


def test_relative_numbers_stay_viewable_and_exportable(tmp_path):
    _write(tmp_path, "dsm", _flat(102))
    annotations.add(tmp_path, UTM, FROM, "area", SQUARE)
    relative = {"distance": "relative", "area": "relative", "volume": "unverified"}
    item = annotations.withhold(annotations.read(tmp_path, UTM)["items"][0], relative)
    assert item["measured"]["areaM2"] == pytest.approx(1200) and "withheld" not in item
    csv_text = annotations.export(tmp_path, UTM, "measurements.csv", relative).decode("utf-8-sig")
    assert "1200.0" in csv_text
