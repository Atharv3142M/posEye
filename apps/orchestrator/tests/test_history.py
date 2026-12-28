"""Site history: two projects of one site compared cell by cell, and the pairs that must be refused."""
from __future__ import annotations

import io
import math
from pathlib import Path

import numpy as np
import pytest
import rasterio
from PIL import Image
from rasterio.crs import CRS
from rasterio.transform import from_origin

import hashlib
import json

from orchestrator import annotations, history

UTM = CRS.from_epsg(32652)
LEFT, TOP, CELL = 476000.0, 4046100.0, 0.5
ROWS, COLUMNS = 300, 400  # 150 m by 200 m
PROVENANCE = {"savedBy": "test", "project": {"id": "t", "name": "t"}, "inputs": {}, "outputs": []}


def _ground(x, y):
    """Gentle rolling ground with features of several sizes, so that a shifted copy does not look the same.
    Its slope stays under STEEP_M_PER_M, so the ground is measured; steep ground has its own tests."""
    return 100 + 0.7 * np.sin(x / 7.0) + 0.6 * np.cos(y / 5.0) + 0.15 * np.sin(x / 2.3 + y / 3.1)


def _project(root: Path, z: np.ndarray, *, left=LEFT, top=TOP, cell=CELL, crs=UTM, name="dsm.tif") -> Path:
    work = root / "project"
    (work / "odm" / "odm_georeferencing").mkdir(parents=True, exist_ok=True)
    (work / "odm" / "odm_georeferencing" / "proj.txt").write_text(crs.to_string(), encoding="utf-8")
    path = work / "odm" / "odm_dem" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", height=z.shape[0], width=z.shape[1], count=1, dtype="float32", crs=crs,
                       transform=from_origin(left, top, cell, cell), nodata=-9999.0) as dst:
        dst.write(z.astype("float32"), 1)
    # The project's recorded camera-height check, passing. Without it (or the solved cameras) a comparison cannot confirm heights.
    (work / "project_manifest.json").write_text(json.dumps({"alignment": {"heightAgreement": {"status": "ok"}}}), encoding="utf-8")
    return work


def _grid(left=LEFT, top=TOP, cell=CELL, rows=ROWS, columns=COLUMNS):
    r, c = np.mgrid[:rows, :columns] + 0.5
    return left + c * cell, top - r * cell


def _surface(**shift) -> np.ndarray:
    x, y = _grid(**shift) if shift else _grid()
    return _ground(x, y)


def _pair(tmp_path, before: np.ndarray, after: np.ndarray, **after_kw) -> tuple[Path, Path]:
    return _project(tmp_path / "before", before), _project(tmp_path / "after", after, **after_kw)


def test_identical_surfaces_show_no_change(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z.copy())
    found = history.compare(before, after)
    assert found["change"]["fillM3"] == 0 and found["change"]["cutM3"] == 0 and found["change"]["netM3"] == 0
    assert found["alignment"]["offsetM"] == [0.0, 0.0]


def test_engine_noise_below_the_threshold_is_not_a_change(tmp_path):
    rng = np.random.default_rng(1)
    z = _surface()
    before, after = _pair(tmp_path, z, z + rng.normal(0, 0.05, z.shape))
    change = history.compare(before, after)["change"]
    assert change["fillM3"] == 0 and change["cutM3"] == 0, "noise of 5 cm is not a change"


def test_a_stockpile_is_fill_and_its_volume_is_its_height_times_its_area(tmp_path):
    z = _surface()
    raised = z.copy()
    x, y = _grid()
    inside = (np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)  # 20 m by 20 m
    raised[inside] += 3.0
    before, after = _pair(tmp_path, z, raised)
    change = history.compare(before, after)["change"]
    assert change["fillM3"] == pytest.approx(1200.0, rel=0.02)
    assert change["cutM3"] == pytest.approx(0.0, abs=1e-6)


def test_an_excavation_is_cut(tmp_path):
    z = _surface()
    dug = z.copy()
    x, y = _grid()
    dug[(np.abs(x - (LEFT + 100)) < 5) & (np.abs(y - (TOP - 75)) < 5)] -= 3.0  # 10 m by 10 m, 3 m deep
    before, after = _pair(tmp_path, z, dug)
    change = history.compare(before, after)["change"]
    assert change["cutM3"] == pytest.approx(300.0, rel=0.02) and change["fillM3"] == pytest.approx(0.0, abs=1e-6)


def test_a_second_flight_moved_on_the_ground_is_refused(tmp_path):
    z = _surface()
    x, y = _grid()
    shifted = _ground(x - 1.0, y)  # the same ground, but the engine placed every height 1 m east of where it is
    before, after = _pair(tmp_path, z, shifted)
    with pytest.raises(history.HistoryError, match="does not line up"):
        history.compare(before, after)


def test_another_coordinate_system_is_refused(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z, crs=CRS.from_epsg(32633))
    with pytest.raises(history.HistoryError, match="coordinate systems"):
        history.compare(before, after)


def test_another_scale_is_refused(tmp_path):
    z = _surface()
    before = _project(tmp_path / "before", z)
    after = _project(tmp_path / "after", z[::2, ::2], cell=2 * CELL)
    with pytest.raises(history.HistoryError, match="different cell sizes"):
        history.compare(before, after)


def test_flights_that_do_not_overlap_are_refused(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z, left=LEFT + 5000)
    with pytest.raises(history.HistoryError, match="hardly overlap"):
        history.compare(before, after)


def test_a_project_without_a_surface_is_refused(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z, name="dtm.tif")
    with pytest.raises(history.HistoryError, match="no surface heights"):
        history.compare(before, after)


def test_areas_saved_in_the_earlier_flight_get_their_volume_in_the_later_one(tmp_path):
    z = _surface()
    raised = z.copy()
    x, y = _grid()
    raised[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += 3.0
    before, after = _pair(tmp_path, z, raised)
    crs = history.project_grid(before)[0]
    square = [(LEFT + 80, TOP - 55), (LEFT + 120, TOP - 55), (LEFT + 120, TOP - 95), (LEFT + 80, TOP - 95)]  # 40 m by 40 m around the stockpile
    annotations.add(before, crs, PROVENANCE, "area", square)
    (area,) = history.compare(before, after)["areas"]
    assert area["name"] == "Area 1"
    assert area["fillM3"] == pytest.approx(1200.0, rel=0.02)


def test_the_heatmap_is_red_where_it_rose_and_clear_where_it_did_not(tmp_path):
    z = _surface()
    raised = z.copy()
    x, y = _grid()
    raised[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += 3.0
    before, after = _pair(tmp_path, z, raised)
    pixels = np.asarray(Image.open(io.BytesIO(history.heatmap(before, after))))
    rows, columns = np.nonzero(pixels[..., 3] == 255)
    assert rows.size and (pixels[rows, columns, 0] > pixels[rows, columns, 2]).all(), "the stockpile is red"
    assert pixels.shape[:2] == (ROWS * CELL, COLUMNS * CELL), "one pixel per metre, the square the change is measured on"
    assert tuple(pixels[50, 50, :3]) == (150, 150, 150) and pixels[50, 50, 3] == 110, "unchanged ground is grey: indeterminate, not proof of no change"
    assert tuple(pixels[0, 0, :3]) == (225, 190, 90), "the edge of the overlap is not measured, so it is amber"


FIXTURES = Path(__file__).parent / "fixtures" / "history"


def test_dry_ground_of_a_repeat_flight_is_not_shown_as_changed():
    """Two identical runs of one 14 s clip, 60 m of dry ground. At the default threshold nothing here may count as a change;
    at 14 cm about 13% of it would be painted, which is why the default is 2 m. See tests/fixtures/history/README.md."""
    found = history.compare(FIXTURES / "run-a", FIXTURES / "run-b")
    assert found["change"]["thresholdM"] == history.THRESHOLD_M == 2.0
    assert found["change"]["volumes"] == "withheld", "this ground is steep and rough, so its volumes are not known"
    assert (found["cells"]["raisedM2"] + found["cells"]["loweredM2"]) / found["overlapM2"] < 0.01
    pixels = np.asarray(Image.open(io.BytesIO(history.heatmap(FIXTURES / "run-a", FIXTURES / "run-b"))))
    assert np.mean(pixels[..., 3] == 255) < 0.01, "no dry-ground cell is painted as a change"
    assert np.mean(pixels[..., 3] == 110) > 0.9, "the rest is grey (indeterminate) or amber (not measured)"
    at_14 = history.compare(FIXTURES / "run-a", FIXTURES / "run-b", 0.14)["cells"]
    at_2 = history.compare(FIXTURES / "run-a", FIXTURES / "run-b")["cells"]
    assert at_14["raisedM2"] + at_14["loweredM2"] > at_2["raisedM2"] + at_2["loweredM2"], "a smaller threshold reads more of the same ground as changed"


def test_a_height_offset_between_flights_is_reported_and_volumes_withheld(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z + 7.66)
    found = history.compare(before, after)
    assert found["alignment"]["heightCheck"] == "check"
    assert found["alignment"]["heightDifferenceM"] == pytest.approx(7.66, abs=0.01)
    assert found["change"]["fillM3"] is None and found["change"]["netM3"] is None
    assert "differ by 7.66 m" in found["change"]["withheldReason"]
    shown = history.compare(before, after, show_unchecked=True)
    assert shown["change"]["netM3"] is not None and shown["change"]["withheldReason"] is None
    assert "differ by 7.66 m" in shown["change"]["caution"]


def test_a_tilt_between_flights_is_reported_and_volumes_withheld(tmp_path):
    z = _surface()
    x, _ = _grid()
    before, after = _pair(tmp_path, z, z + 0.041 * (x - LEFT))  # 41 mm per metre along x
    found = history.compare(before, after)
    assert found["alignment"]["heightCheck"] == "check"
    assert found["alignment"]["tiltMPerM"][0] == pytest.approx(0.041, abs=0.002)
    assert found["change"]["cutM3"] is None


def test_a_small_repeat_offset_passes_the_height_check(tmp_path):
    z = _surface()
    x, _ = _grid()
    before, after = _pair(tmp_path, z, z - 0.07 + 0.001 * (x - LEFT))  # 7 cm offset and 1 mm per m tilt, as in the repeat runs
    found = history.compare(before, after)
    assert found["alignment"]["heightCheck"] == "ok"
    assert found["change"]["withheldReason"] is None
    assert found["change"]["fillM3"] is not None


def test_a_large_excavation_on_level_ground_does_not_fail_the_height_check(tmp_path):
    z = _surface()
    x, y = _grid()
    dug = z.copy()
    dug[(np.abs(x - (LEFT + 60)) < 12) & (np.abs(y - (TOP - 60)) < 12)] -= 4.0  # a 24 m by 24 m pit, 4 m deep
    before, after = _pair(tmp_path, z, dug)
    found = history.compare(before, after)
    assert found["alignment"]["heightCheck"] == "ok"
    assert abs(found["alignment"]["heightDifferenceM"]) < 0.05
    assert found["change"]["cutM3"] is not None and found["change"]["cutM3"] > 0


def test_a_large_stockpile_on_level_ground_does_not_fail_the_height_check(tmp_path):
    z = _surface()
    x, y = _grid()
    moved = z.copy()
    moved[(np.abs(x - (LEFT + 100)) < 30) & (np.abs(y - (TOP - 80)) < 30)] += 6.0  # a 60 m by 60 m stockpile, 6 m high
    before, after = _pair(tmp_path, z, moved)
    found = history.compare(before, after)
    assert found["alignment"]["heightCheck"] == "ok"


def test_identical_surfaces_are_indeterminate_not_unchanged(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z.copy())
    found = history.compare(before, after)
    cells = found["cells"]
    assert cells["indeterminateM2"] + cells["notMeasuredM2"] == pytest.approx(found["overlapM2"]), "every known cell is under the threshold or not measured"
    assert cells["notMeasuredM2"] < 0.1 * found["overlapM2"], "only the edge of the overlap is not measured"
    assert cells["raisedM2"] == 0 and cells["loweredM2"] == 0 and cells["unknownM2"] == 0


def test_noise_under_the_threshold_is_counted_as_indeterminate(tmp_path):
    rng = np.random.default_rng(2)
    z = _surface()
    before, after = _pair(tmp_path, z, z + rng.normal(0, 0.05, z.shape))
    found = history.compare(before, after)
    assert found["cells"]["indeterminateM2"] + found["cells"]["notMeasuredM2"] == pytest.approx(found["overlapM2"])
    assert found["cells"]["raisedM2"] == 0 and found["cells"]["loweredM2"] == 0


def test_a_stockpile_is_counted_as_raised_and_not_indeterminate(tmp_path):
    z = _surface()
    raised = z.copy()
    x, y = _grid()
    raised[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += 3.0
    before, after = _pair(tmp_path, z, raised)
    found = history.compare(before, after)
    assert found["cells"]["raisedM2"] == pytest.approx(400.0)
    assert found["cells"]["indeterminateM2"] + found["cells"]["notMeasuredM2"] == pytest.approx(found["overlapM2"] - 400.0)


def test_missing_heights_withhold_volumes_and_the_change_raster(tmp_path):
    z = _surface()
    gap = z.copy()
    gap[:60, :] = -9999.0  # a strip 30 m high across the top of the overlap, about 15% of it
    raised = z.copy()
    raised[150:170, 150:170] += 3.0
    before, after = _pair(tmp_path, z, gap)
    found = history.compare(before, after)
    assert found["missing"] > history.MISSING_MAX
    assert found["change"]["netM3"] is None and found["change"]["volumes"] == "withheld"
    assert "no heights" in found["change"]["withheldReason"]
    check = {c["name"]: c["status"] for c in found["validation"]}
    assert check["missingData"] == "withheld"
    with pytest.raises(history.HistoryError, match="no heights"):
        history.change_raster(before, after)


def test_a_height_offset_withholds_the_change_raster_until_shown(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z + 7.66)
    with pytest.raises(history.HistoryError, match="differ by 7.66 m"):
        history.change_raster(before, after)
    assert history.change_raster(before, after, show_unchecked=True)[:2] in (b"II", b"MM")


def test_the_change_raster_is_a_georeferenced_geotiff_with_its_classes(tmp_path):
    import rasterio

    z = _surface()
    raised = z.copy()
    x, y = _grid()
    raised[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += 3.0
    before, after = _pair(tmp_path, z, raised)
    path = tmp_path / "change.tif"
    path.write_bytes(history.change_raster(before, after))
    with rasterio.open(path) as src:
        assert src.crs.to_epsg() == 32652
        assert src.transform.a == pytest.approx(1.0) and src.transform.c == pytest.approx(LEFT), "one metre squares"
        assert src.transform.f == pytest.approx(TOP)
        assert src.tags()["dsmSha256Before"] == hashlib.sha256((before / "odm" / "odm_dem" / "dsm.tif").read_bytes()).hexdigest()
        change, cls = src.read(1), src.read(2)
    assert change.max() == pytest.approx(3.0, abs=1e-3)
    assert set(np.unique(cls)) == {1, 2, 4}, "indeterminate, raised and not measured at the edge; nothing unknown"
    assert (cls == 2).sum() == 400, "a 20 m by 20 m stockpile on 1 m squares"


def test_the_evidence_names_the_surfaces_by_hash_and_no_file_paths(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z.copy())
    found = history.compare(before, after)
    evidence = found["evidence"]
    assert evidence["inputs"]["before"]["dsmSha256"] == hashlib.sha256((before / "odm" / "odm_dem" / "dsm.tif").read_bytes()).hexdigest()
    assert evidence["rules"]["alignCellM"] == history.ALIGN_CELL_M
    assert str(tmp_path) not in json.dumps(found), "a shared report must not carry folder names"


def test_a_project_without_a_vertical_datum_is_marked_for_checking_but_not_withheld(tmp_path):
    z = _surface()
    before, after = _pair(tmp_path, z, z.copy())
    found = history.compare(before, after)
    check = {c["name"]: c["status"] for c in found["validation"]}
    assert check["verticalDatum"] == "check"
    assert found["change"]["volumes"] == "shown"


def _stockpile(z: np.ndarray, height: float) -> np.ndarray:
    """The base surface with a 20 m by 20 m stockpile of `height` added in the middle."""
    x, y = _grid()
    out = z.copy()
    out[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += height
    return out


def test_a_series_gives_each_step_and_each_against_the_first(tmp_path):
    base = _surface()
    raised = _stockpile(base, 3.0)  # 1200 m3 added to the first project
    x, y = _grid()
    pit = raised.copy()
    pit[(np.abs(x - (LEFT + 150)) < 5) & (np.abs(y - (TOP - 120)) < 5)] -= 3.0  # a 10 m by 10 m pit, 3 m deep: 300 m3 cut
    works = [_project(tmp_path / f"p{i}", z) for i, z in enumerate((base, raised, pit))]
    found = history.series(works)
    assert found["projects"] == 3
    first, second = found["steps"]
    assert first["refused"] is None and first["fillM3"] == pytest.approx(1200.0, rel=0.02)
    assert second["cutM3"] == pytest.approx(300.0, rel=0.02) and second["fillM3"] == pytest.approx(0.0, abs=1e-6)
    cumulative = found["sinceFirst"][-1]
    assert cumulative["netM3"] == pytest.approx(900.0, rel=0.03), "1200 added and 300 cut since the first project"


def _rugged(x, y):
    """Ground with relief enough for a sideways line-up to be checked: a shift of a metre changes the heights clearly."""
    return 100 + 3 * np.sin(x / 7.0) + 2 * np.cos(y / 5.0) + 0.5 * np.sin(x / 2.3 + y / 3.1)


def test_a_series_refuses_the_step_that_does_not_line_up_and_keeps_the_others(tmp_path):
    x, y = _grid()
    base = _rugged(x, y)
    raised = base.copy()
    raised[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += 3.0
    moved = _rugged(*_grid(left=LEFT + 6.0))  # the third flight is registered 6 m away on the ground, beyond the 1 m search
    works = [_project(tmp_path / f"p{i}", z) for i, z in enumerate((base, raised, moved))]
    found = history.series(works)
    assert found["steps"][0]["refused"] is None
    assert "beyond the search" in found["steps"][1]["refused"]
    assert found["sinceFirst"][1]["refused"] is not None


def test_a_series_needs_two_projects(tmp_path):
    work = _project(tmp_path / "p0", _surface())
    with pytest.raises(history.HistoryError, match="at least two"):
        history.series([work])


def test_rough_ground_is_not_measured_and_its_volumes_are_withheld(tmp_path):
    x, y = _grid()
    rng = np.random.default_rng(3)
    bumps = np.kron(rng.normal(0, 0.8, (ROWS // 2, COLUMNS // 2)), np.ones((2, 2)))  # 1 m bumps of 0.8 m: rough, not just steep
    rugged = _rugged(x, y) + bumps
    before, after = _pair(tmp_path, rugged, rugged + rng.normal(0, 0.05, rugged.shape))
    found = history.compare(before, after)
    assert found["cells"]["notMeasuredM2"] > 0.5 * found["overlapM2"]
    assert found["cells"]["raisedM2"] + found["cells"]["loweredM2"] == 0, "no change is stated on ground that cannot be measured"
    assert found["change"]["volumes"] == "withheld" and "not measured" in found["change"]["withheldReason"]


def _plane(x, y, slope=0.7):
    """Ground that rises at `slope` metres per metre along x: steep, but smooth, so a plane has no roughness."""
    return 100 + slope * (x - LEFT)


def _stockpile_with_steep_sides(x, y, height=3.0, side=0.7):
    """A 20 m by 20 m top, `height` high, whose sides fall at `side` metres per metre to the ground."""
    dx = np.maximum(np.abs(x - (LEFT + 100)) - 10, 0)
    dy = np.maximum(np.abs(y - (TOP - 75)) - 10, 0)
    return np.maximum(height - side * np.maximum(dx, dy), 0.0)


def test_a_stockpile_with_steep_sides_is_found_with_its_volume(tmp_path):
    x, y = _grid()
    added = _stockpile_with_steep_sides(x, y)
    before, after = _pair(tmp_path, _plane(x, y), _plane(x, y) + added)
    found = history.compare(before, after, threshold=0.5)
    per_metre = added.reshape(ROWS // 2, 2, COLUMNS // 2, 2).mean(axis=(1, 3))  # the 1 m squares the comparison measures
    truth = per_metre[per_metre >= 0.5].sum()  # each 1 m square of at least the threshold, times 1 m2
    assert found["change"]["volumes"] == "shown"
    assert found["change"]["fillM3"] == pytest.approx(truth, rel=0.05), "the sides count, not just the top"
    # On this slope the limit grows to about 0.6 m (0.7 m per m times the 0.5 m line-up cell, plus the 14 cm spread), so squares that
    # rise 0.5 to 0.6 m stay indeterminate; that is the designed behaviour, and the rest of the rise is counted.
    raised = found["cells"]["raisedM2"]
    assert float((per_metre >= 0.6).sum()) <= raised <= float((per_metre >= 0.5).sum()), \
        "the squares found lie between those that rose past the steepest limit and those that rose past the threshold"


def test_a_cut_face_on_steep_ground_is_found(tmp_path):
    x, y = _grid()
    dug = _plane(x, y).copy()
    block = (np.abs(x - (LEFT + 120)) < 10) & (np.abs(y - (TOP - 60)) < 10)
    dug[block] -= 4.0  # a 20 m by 20 m pit, 4 m deep, cut into a slope of 0.7
    before, after = _pair(tmp_path, _plane(x, y), dug)
    found = history.compare(before, after)
    assert found["cells"]["loweredM2"] == pytest.approx(400.0, rel=0.02)
    assert found["change"]["cutM3"] == pytest.approx(1600.0, rel=0.02)


def test_an_unchanged_steep_surface_with_a_small_shift_is_not_flagged(tmp_path):
    x, y = _grid()
    z = _plane(x, y)
    before, after = _pair(tmp_path, z, z + 0.2)  # the whole slope 20 cm higher in the later flight
    found = history.compare(before, after)
    assert found["cells"]["raisedM2"] == 0 and found["cells"]["loweredM2"] == 0
    assert found["cells"]["indeterminateM2"] > 0.9 * found["overlapM2"]


def test_a_stable_ground_check_that_fails_makes_the_result_provisional(tmp_path):
    z = np.full((ROWS, COLUMNS), 100.0)  # level ground, so the check has cells to judge
    flat = z.copy()
    x, y = _grid()
    rng = np.random.default_rng(4)
    blocks = rng.random((ROWS // 2, COLUMNS // 2)) < 0.05  # 5% of 1 m squares jump 3 m on ground that should not change
    flat[np.kron(blocks, np.ones((2, 2), bool))] += 3.0
    before, after = _pair(tmp_path, z, flat)
    found = history.compare(before, after)
    assert found["provisional"] is True
    assert {c["name"]: c["status"] for c in found["validation"]}["stableGround"] == "check"


def test_a_stable_ground_check_that_passes_is_not_provisional(tmp_path):
    z = np.full((ROWS, COLUMNS), 100.0)
    before, after = _pair(tmp_path, z, z.copy())
    found = history.compare(before, after)
    assert found["provisional"] is False
    assert {c["name"]: c["status"] for c in found["validation"]}["stableGround"] == "ok"


def test_without_enough_level_ground_the_stable_check_cannot_pass(tmp_path):
    x, y = _grid()
    z = _rugged(x, y)  # steep and rough everywhere: no ground is level enough to judge
    before, after = _pair(tmp_path, z, z.copy())
    found = history.compare(before, after)
    assert found["provisional"] is True
    assert {c["name"]: c["status"] for c in found["validation"]}["stableGround"] == "check"


def test_each_series_step_says_whether_it_is_provisional(tmp_path):
    level = np.full((ROWS, COLUMNS), 100.0)
    works = [_project(tmp_path / f"p{i}", level) for i in range(3)]
    found = history.series(works)
    assert all(step["provisional"] is False for step in found["steps"])


def test_a_comparison_without_any_height_check_does_not_confirm_heights(tmp_path):
    before, after = _pair(tmp_path, _surface(), _surface())
    (after / "project_manifest.json").unlink()
    found = history.compare(before, after)
    assert found["change"]["volumes"] == "withheld"
    assert found["change"]["withheldReason"] == "The camera heights of the after project could not be checked, so its heights are not confirmed."
