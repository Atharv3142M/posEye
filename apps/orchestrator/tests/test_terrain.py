"""Heights on the map, checked against surfaces whose heights and slopes are known."""
from __future__ import annotations

import io
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import Affine, from_origin

import orchestrator.main as main_mod
from orchestrator import terrain
from orchestrator.jobs import JobStore
from orchestrator.manifest import file_sha256

UTM = CRS.from_epsg(32652)
LEFT, TOP, CELL, EMPTY = 476000.0, 4046100.0, 0.5, -9999.0
COLORS = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in terrain.COLORS]


def _write(work_dir: Path, layer: str, z: np.ndarray, *, overviews=(), **changes) -> Path:
    path = work_dir / "odm" / "odm_dem" / f"{layer}.tif"
    path.parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"crs": UTM, "transform": from_origin(LEFT, TOP, CELL, CELL), "nodata": EMPTY, "dtype": "float32", "count": 1, **changes}
    with rasterio.open(path, "w", driver="GTiff", height=z.shape[0], width=z.shape[1], tiled=True, blockxsize=256, blockysize=256, **kwargs) as dst:
        for band in range(kwargs["count"]):
            dst.write(z.astype(kwargs["dtype"]), band + 1)
        if overviews:
            dst.build_overviews(overviews, Resampling.nearest)
    return path


def _plane(rows=300, columns=400, east=0.0, north=0.0, base=100.0) -> np.ndarray:
    """Heights rising by `east` and `north` metres per metre, from `base` at the top left corner."""
    r, c = np.mgrid[:rows, :columns] + 0.5
    return base + c * CELL * east - r * CELL * north


def _tile(work_dir: Path, layer="dsm", *, left=LEFT, top=TOP, size=256 * CELL, low=0.0, high=200.0, shaded=False, style=None, interval=1.0) -> np.ndarray:
    png = terrain.height_tile(work_dir, layer, style or ("shaded" if shaded else "height"), left=left, top=top, width=size, height=size, low=low, high=high, interval=interval)
    return np.asarray(Image.open(io.BytesIO(png)))


def test_heights_are_read_unchanged_from_the_cell_at_a_place(tmp_path):
    z = _plane(east=0.1, north=0.2)
    z[10, 20] = 123.456
    z[11, 20] = EMPTY
    _write(tmp_path, "dsm", z)
    at = lambda row, column: terrain.heights_at(tmp_path, LEFT + (column + 0.5) * CELL, TOP - (row + 0.5) * CELL)["dsm"]["height"]
    assert at(10, 20) == pytest.approx(123.456, abs=1e-4)
    assert terrain.heights_at(tmp_path, LEFT, TOP)["dtm"] is None, "no DTM was made"
    assert at(11, 20) is None, "an empty cell has no height, not -9999"
    assert at(0, 0) == pytest.approx(z[0, 0], abs=1e-4)
    for outside in ((-1, 0), (0, -1), (300, 0), (0, 400), (10**7, 0)):
        assert at(*outside) is None, outside


def test_not_a_number_is_empty_too(tmp_path):
    z = _plane()
    z[0, 0] = np.nan
    _write(tmp_path, "dtm", z)
    assert terrain.heights_at(tmp_path, LEFT + 0.1, TOP - 0.1)["dtm"]["height"] is None
    assert _tile(tmp_path, "dtm")[0, 0, 3] == 0


def test_both_layers_share_one_range_that_stray_points_do_not_stretch(tmp_path):
    ground, surface = _plane(base=100), _plane(base=100)
    surface[:, 200:] = 120
    surface[0, 0], surface[0, 1], ground[5, 5] = 9000, -500, EMPTY
    _write(tmp_path, "dsm", surface)
    _write(tmp_path, "dtm", ground)
    found = terrain.describe_heights(tmp_path, UTM)
    assert (found["low"], found["high"]) == (100, 120) and not found["problems"]
    assert found["dsm"] == {"cell": CELL, "left": LEFT, "top": TOP, "right": LEFT + 200, "bottom": TOP - 150}
    assert found["droneAltitude"] is None


def test_flat_ground_still_has_a_range(tmp_path):
    _write(tmp_path, "dsm", _plane())
    found = terrain.describe_heights(tmp_path, UTM)
    assert found["high"] > found["low"] == 100


@pytest.mark.parametrize("references, expected", [({"absolute": 9}, True), ({"relative": 9}, False), ({"unknown": 9}, False), ({}, None), (None, None)])
def test_it_says_whether_the_drone_recorded_real_altitudes(tmp_path, references, expected):
    assert terrain.describe_heights(tmp_path, UTM, {"inputs": {"telemetry": {"altitudeReferences": references}}})["droneAltitude"] is expected
    assert terrain.describe_heights(tmp_path, UTM, {"inputs": {"telemetry": None}})["droneAltitude"] is None


def test_colours_follow_the_legend_and_empty_cells_stay_clear(tmp_path):
    z = _plane(base=0)
    z[:, 100:200], z[:, 200:256] = 100, 500
    z[50:60, :] = EMPTY
    _write(tmp_path, "dsm", z)
    before = file_sha256(tmp_path / "odm" / "odm_dem" / "dsm.tif")
    for shaded in (False, True):
        tile = _tile(tmp_path, shaded=shaded)
        assert tuple(tile[5, 5]) == (*COLORS[0], 255) and tuple(tile[5, 150]) == (*COLORS[4], 255), "level ground keeps the legend's colour"
        assert tuple(tile[5, 230]) == (*COLORS[-1], 255), "above the range takes the last colour"
        assert not tile[50:60].any() and (tile[49, :, 3] == 255).all() and (tile[60, :, 3] == 255).all()
        assert (tile[49, 5] == tile[5, 5]).all(), "a gap does not cast a shadow"
    assert file_sha256(tmp_path / "odm" / "odm_dem" / "dsm.tif") == before


@pytest.mark.parametrize("east, north", [(0.5, 0.0), (0.0, 0.5), (-0.7, 0.3), (0.2, -1.5)])
def test_shading_matches_the_angle_between_the_ground_and_the_light(east, north):
    # The brightness of a plane is the cosine between its normal and a light from the north-west, 45 degrees up.
    normal = np.array([-east, -north, 1]) / math.sqrt(1 + east**2 + north**2)
    expected = max(0.0, float(normal @ np.array([-0.5, 0.5, math.sqrt(0.5)])))
    assert terrain._shade(_plane(20, 20, east, north), CELL, CELL) == pytest.approx(expected, abs=1e-9)


def test_slopes_to_the_north_west_are_lighter_than_slopes_away(tmp_path):
    _write(tmp_path, "dsm", _plane(east=0.5, north=-0.5, base=0))
    _write(tmp_path, "dtm", _plane(east=-0.5, north=0.5, base=0))
    flat = np.array(COLORS[-1])
    lit = _tile(tmp_path, "dsm", low=-9000, high=-8000, shaded=True)[100, 100, :3]
    dark = _tile(tmp_path, "dtm", low=-9000, high=-8000, shaded=True)[100, 100, :3]
    assert (lit >= flat).all() and lit.sum() > flat.sum() and (dark < flat).all()


def test_tiles_meet_without_a_seam_at_any_zoom_and_offset(tmp_path):
    """Neighbouring tiles must equal one picture cut in two, although their edges fall inside cells."""
    r, c = np.mgrid[:1200, :1200]
    _write(tmp_path, "dsm", 100 + 20 * np.sin(r / 40) * np.cos(c / 55), overviews=(2, 4))
    for pixel in (0.61, 1.9, 4.3):
        at = lambda column: _tile(tmp_path, left=LEFT + 13.37 + column * pixel, top=TOP - 7.7, size=256 * pixel, low=80, high=120, shaded=True)
        assert np.abs(at(0)[:, 100:].astype(int) - at(100)[:, :-100]).max() <= 1, pixel


SLOPES = [(0.5, 0.0), (0.0, -0.25), (0.3, 0.4), (-1.0, 0.0)]


@pytest.mark.parametrize("east, north", SLOPES)
def test_slope_is_the_steepness_of_the_ground_at_every_zoom(tmp_path, east, north):
    _write(tmp_path, "dsm", _plane(1024, 1024, east, north), overviews=(2, 4))
    expected = math.degrees(math.atan(math.hypot(east, north)))
    assert terrain.heights_at(tmp_path, LEFT + 50.3, TOP - 60.7)["dsm"]["slopeDeg"] == pytest.approx(expected, abs=0.01)
    color = terrain._paint(np.array([expected]), 0, terrain.SLOPE_TOP, terrain.SLOPE_COLORS)[0]
    for pixel in (0.05, 0.4, 1.7):
        tile = _tile(tmp_path, left=LEFT + 20.3, top=TOP - 20.9, size=256 * pixel, style="slope")
        assert np.abs(tile[..., :3] - color).max() <= 1 and (tile[..., 3] == 255).all(), pixel
    far = _tile(tmp_path, size=256 * 9, style="slope")  # 512 m lie in the first 57 pixels
    assert np.abs(far[10:40, 10:40, :3] - color).max() <= 1 and not far[70:].any()


def test_slope_does_not_show_the_noise_of_single_cells(tmp_path):
    z = _plane(400, 400, east=0.2) + np.random.default_rng(1).normal(0, 0.05, (400, 400))
    _write(tmp_path, "dsm", z, transform=from_origin(LEFT, TOP, 0.05, 0.05))
    found = [terrain.heights_at(tmp_path, LEFT + 3 + i, TOP - 10)["dsm"]["slopeDeg"] for i in range(12)]
    # The plane rises 0.2 per half metre of _plane, so 2 m per metre at these cells.
    assert found == pytest.approx([math.degrees(math.atan(2))] * 12, abs=0.5)


def test_a_slope_read_out_uses_every_cell(tmp_path):
    z = np.random.default_rng(2).normal(100, 0.3, (512, 512))
    _write(tmp_path, "dsm", z, transform=from_origin(LEFT, TOP, 0.05, 0.05), overviews=(2, 4, 8))
    metres = z[:500, :500].reshape(25, 20, 25, 20).mean(axis=(1, 3))
    east, north = terrain._gradient(metres, 1, 1)
    found = terrain.heights_at(tmp_path, LEFT + 10.5, TOP - 7.5)["dsm"]["slopeDeg"]
    assert found == pytest.approx(math.degrees(math.atan(math.hypot(east[6, 9], north[6, 9]))), abs=1e-3)


def test_slope_is_unknown_beside_a_gap_and_heights_are_not(tmp_path):
    z = _plane(east=0.5)
    z[40:42, 40:42] = EMPTY  # exactly one square metre
    _write(tmp_path, "dsm", z)
    beside = terrain.heights_at(tmp_path, LEFT + 21.5, TOP - 20.5)["dsm"]
    assert beside["slopeDeg"] is None and beside["height"] is not None
    assert terrain.heights_at(tmp_path, LEFT + 22.5, TOP - 20.5)["dsm"]["slopeDeg"] is not None


def _dark(tile: np.ndarray) -> np.ndarray:
    return (tile[..., 3] > 120) & (tile[..., 0] < 130)


@pytest.mark.parametrize("pixel", [0.1, 0.5, 2.0])
def test_contours_lie_at_multiples_of_the_interval(tmp_path, pixel):
    # Rising 0.1 m per metre to the east from 100 m: a 2 m interval puts lines 20 m apart, starting at the edge.
    _write(tmp_path, "dsm", _plane(1024, 1024, east=0.1), overviews=(2, 4))
    left = LEFT + 10
    dark = _dark(_tile(tmp_path, left=left, top=TOP - 10, size=256 * pixel, style="contours", interval=2))[:200]
    assert (dark == dark[0]).all(), "straight lines, north to south"
    starts = np.flatnonzero(np.diff(np.r_[False, dark[0], False].astype(int)))
    middles = 10 + (starts[::2] + starts[1::2]) / 2 * pixel
    expected = np.arange(20, 10 + 256 * pixel, 20)
    assert middles == pytest.approx(expected[:len(middles)], abs=pixel) and len(middles) >= len(expected) - 1
    if pixel == 0.5:
        index = _tile(tmp_path, left=left, top=TOP - 10, size=128, style="contours", interval=2)[0, :, 3]
        assert index[175:186].astype(int).sum() > index[155:166].astype(int).sum(), "110 m is the fifth 2 m step from 100 m"


def test_contours_need_a_slope_and_heights(tmp_path):
    _write(tmp_path, "dsm", _plane(base=100))  # level, exactly on a multiple
    gap = _plane(east=0.1)
    gap[:, 100:120] = EMPTY
    _write(tmp_path, "dtm", gap)
    assert not _tile(tmp_path, style="contours")[..., 3].any()
    assert not _tile(tmp_path, "dtm", style="contours")[:, 102:118, 3].any()


def test_a_profile_holds_the_stored_heights_along_the_line(tmp_path):
    surface = _plane(east=0.1)
    surface[:, 100:104] = 150  # a wall 2 m wide
    surface[:, 200:210] = EMPTY
    files = {"dsm": _write(tmp_path, "dsm", surface)}
    along, found = terrain.line_heights(files, [(LEFT + 0.25, TOP - 20.25), (LEFT + 120.25, TOP - 20.25)])
    assert found["length"] == 120 and found["distance"][1] == CELL and found["dtm"] is None and len(found["dsm"]) == len(found["distance"]) == 241
    assert found["dsm"][100:104] == [150] * 4 and found["dsm"][200:210] == [None] * 10
    assert found["dsm"][99] == pytest.approx(surface[40, 99], abs=1e-4) and found["dsm"][240] == pytest.approx(surface[40, 240], abs=1e-4)
    assert along["dtm"] is None and along["dsm"]["lengthM"] is None and along["dsm"]["missing"] == pytest.approx(10 / 241, abs=1e-6)
    slanted = terrain.line_heights(files, [(LEFT - 10, TOP + 10), (LEFT + 20, TOP - 30)])[1]
    assert slanted["length"] == 50 and slanted["dsm"][0] is None and slanted["dsm"][-1] is not None
    assert len(terrain.line_heights(files, [(LEFT, TOP), (LEFT + 10**6, TOP)])[1]["dsm"]) == terrain.PROFILE_POINTS + 1


def test_a_profile_follows_every_corner_of_the_line(tmp_path):
    surface = _plane(east=0.5, north=0.2)
    files = {"dsm": _write(tmp_path, "dsm", surface)}
    corners = [(LEFT + 10, TOP - 10), (LEFT + 40, TOP - 50), (LEFT + 40, TOP - 50.6), (LEFT + 90, TOP - 50.6)]
    _, found = terrain.line_heights(files, corners)
    assert found["length"] == pytest.approx(50 + 0.6 + 50) and found["distance"][-1] == pytest.approx(found["length"])
    for (x, y), at in zip(corners, (0, 50, 50.6, 100.6)):
        i = int(np.argmin(np.abs(np.array(found["distance"]) - at)))
        assert found["distance"][i] == pytest.approx(at)
        assert found["dsm"][i] == pytest.approx(100 + 0.5 * (x - LEFT) - 0.2 * (TOP - y), abs=0.4), "a cell is half a metre wide"
    assert (np.diff(found["distance"]) > 0).all()


def test_a_zoomed_out_tile_reads_the_smaller_copies(tmp_path):
    path = _write(tmp_path, "dsm", np.full((2048, 2048), 100.0), overviews=(2, 4, 8))
    with rasterio.open(path, "r+") as dst:
        dst.write(np.full((1, 2048, 2048), 200, "float32"))  # the copies keep 100, which shows where a tile came from
    assert terrain._heights(path, LEFT, TOP, 16 * CELL, 16 * CELL)[1:129, 1:129] == pytest.approx(100)
    assert terrain._heights(path, LEFT, TOP, CELL, CELL)[1:-1, 1:-1] == pytest.approx(200)


@pytest.mark.parametrize("changes, reason", [
    ({"crs": None}, "no position"),
    ({"crs": CRS.from_epsg(32632)}, "another coordinate system"),
    ({"nodata": None}, "empty"),
    ({"dtype": "uint8", "nodata": 0}, "not hold heights"),
    ({"count": 2}, "not hold heights"),
    ({"transform": Affine(0.5, 0.1, LEFT, 0.1, -0.5, TOP)}, "rotated"),
])
def test_a_file_that_would_need_a_guess_is_left_out_with_the_reason(tmp_path, changes, reason):
    _write(tmp_path, "dsm", _plane(), **changes)
    _write(tmp_path, "dtm", _plane())
    found = terrain.describe_heights(tmp_path, UTM)
    assert found["dsm"] is None and reason in found["problems"]["dsm"]
    assert found["dtm"] and "dtm" not in found["problems"]


def test_empty_and_damaged_files_are_left_out(tmp_path):
    _write(tmp_path, "dsm", np.full((50, 50), EMPTY))
    (tmp_path / "odm" / "odm_dem" / "dtm.tif").write_bytes(b"II*\0" + b"\0" * 100)
    found = terrain.describe_heights(tmp_path, UTM)
    assert found["dsm"] is None and found["dtm"] is None and set(found["problems"]) == {"dsm", "dtm"}


def test_heights_in_an_unknown_unit_are_not_drawn(tmp_path):
    feet = CRS.from_epsg(2277)
    _write(tmp_path, "dsm", _plane(), crs=feet)
    found = terrain.describe_heights(tmp_path, feet)
    assert found["dsm"] is None and "unit" in found["problems"]["dsm"]


def test_the_service_draws_heights_of_finished_projects(tmp_path, tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    client = TestClient(main_mod.app)
    _write(tmp_path, "dsm", _plane())
    geo = tmp_path / "odm" / "odm_georeferencing"
    geo.mkdir()
    (geo / "proj.txt").write_text("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs", encoding="utf-8")
    fixture = Path(__file__).parent / "fixtures" / "odm_3.6.2" / "shots.geojson"
    shutil.copy(fixture, geo / "shots.geojson")
    job = store.create(tmp_path / "video.mp4")
    shutil.copytree(tmp_path, job.work_dir, dirs_exist_ok=True)
    url = f"/jobs/{job.id}/map"
    area = {"left": LEFT, "top": TOP, "width": 128, "height": 128, "low": 0, "high": 200}
    assert client.get(f"{url}/heights/dsm/shaded", params=area).status_code == 409
    job.stage, job.is_georeferenced = "ready", True
    found = client.get(url).json()["heights"]
    assert found["dsm"]["cell"] == CELL and found["dtm"] is None and found["colors"][0] == "#440154"
    png = client.get(f"{url}/heights/dsm/shaded", params=area)
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert client.get(f"{url}/heights", params={"x": LEFT + 1, "y": TOP - 1}).json() == {"dsm": {"height": 100, "slopeDeg": 0}, "dtm": None}
    for layer in ("dtm", "model", "orthophoto"):
        assert client.get(f"{url}/heights/{layer}/shaded", params=area).status_code == 404, layer
    assert client.get(f"{url}/heights/dsm/other", params=area).status_code == 404
    assert client.get(f"{url}/heights/dsm/contours", params={**area, "interval": 0}).status_code == 422
    for bad in ({"width": 0}, {"height": -1}, {"left": "nan"}, {"high": 0}, {"top": "inf"}):
        assert client.get(f"{url}/heights/dsm/shaded", params={**area, **bad}).status_code == 422, bad
