"""The 2D map: positions, tiles and what it refuses to show. Expected positions come from the engine, not from posEye."""
from __future__ import annotations

import io
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from pipeline.exif import write_gps_exif
from rasterio.transform import Affine, from_origin

import orchestrator.main as main_mod
from orchestrator import geomap
from orchestrator.jobs import JobStore
from orchestrator.manifest import file_sha256

SHOTS = Path(__file__).parent / "fixtures" / "odm_3.6.2" / "shots.geojson"
UTM52N = "EPSG:32652"


def _shots() -> list[dict]:
    return json.loads(SHOTS.read_text(encoding="utf-8"))["features"]


def _ortho(path: Path, width=700, height=500, *, crs=UTM52N, transform=None, bands=4, dtype="uint8") -> np.ndarray:
    """Left half red, right half blue, with a transparent strip along the top."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.zeros((bands, height, width), dtype)
    data[0, :, :width // 2] = 200
    if bands > 2:
        data[2, :, width // 2:] = 200
    if bands == 4:
        data[3, 50:] = 255
        data[:3, :50] = 0
    kwargs = {"photometric": "RGB", "alpha": "YES"} if bands == 4 else {}
    with rasterio.open(path, "w", driver="GTiff", width=width, height=height, count=bands, dtype=dtype, crs=crs,
                       transform=transform or from_origin(300000, 4000000, 0.05, 0.05), tiled=True, blockxsize=256, blockysize=256, **kwargs) as dst:
        dst.write(data)
    return data


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A finished project's folder: real engine camera file, frames tagged with the same positions, picture around them."""
    geo = tmp_path / "odm" / "odm_georeferencing"
    geo.mkdir(parents=True)
    (geo / "proj.txt").write_text("+proj=utm +zone=52 +datum=WGS84 +units=m +no_defs +type=crs", encoding="utf-8")
    (tmp_path / "odm" / "odm_report").mkdir()
    shutil.copy(SHOTS, tmp_path / "odm" / "odm_report" / "shots.geojson")
    frames = tmp_path / "extract" / "frames"
    frames.mkdir(parents=True)
    for shot in _shots():
        path = frames / shot["properties"]["filename"]
        Image.new("RGB", (8, 8)).save(path)
        lon, lat = shot["geometry"]["coordinates"][:2]
        write_gps_exif(path, lat, lon)
    x, y = _shots()[0]["properties"]["translation"][:2]
    _ortho(tmp_path / "odm" / "odm_orthophoto" / "odm_orthophoto.tif", transform=from_origin(x - 10, y + 10, 0.05, 0.05))
    return tmp_path


def _pixels(work_dir: Path, *at: int) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(geomap.tile(work_dir, *at))))


def test_gps_lands_where_the_engine_puts_the_same_position(project):
    """The engine's file holds each camera twice, as longitude and latitude and in the project's CRS."""
    found = geomap.describe_map(project)
    assert found["crs"]["epsg"] == 32652 and found["crs"]["gpsDatum"] and found["crs"]["unitToMetre"] == 1.0
    assert len(found["frames"]) == len(_shots())
    for frame in found["frames"]:
        assert frame["gps"] == pytest.approx(frame["solved"], abs=0.01), "EXIF stores a ten-thousandth of a second, 3 mm"
        assert frame["offsetM"] < 0.01
    assert found["offsets"]["count"] == len(_shots())


def test_true_north_is_measured_from_grid_north(project):
    # Textbook convergence of zone 52 (central meridian 129 E), positive where grid north lies east of true north.
    lon, lat = _shots()[0]["geometry"]["coordinates"][:2]
    convergence = math.degrees(math.atan(math.tan(math.radians(lon - 129)) * math.sin(math.radians(lat))))
    assert geomap.describe_map(project)["crs"]["trueNorthDeg"] == pytest.approx(-convergence, abs=0.01)


def test_frames_without_gps_or_without_a_solved_camera_are_kept_apart(project):
    frames = project / "extract" / "frames"
    Image.new("RGB", (8, 8)).save(frames / "image_999998.jpg")
    Image.new("RGB", (8, 8)).save(frames / "image_999999.jpg")
    lon, lat = _shots()[0]["geometry"]["coordinates"][:2]
    write_gps_exif(frames / "image_999999.jpg", lat, lon)
    gone = _shots()[0]["properties"]["filename"]
    (frames / gone).unlink()
    by_name = {f["name"]: f for f in geomap.describe_map(project, manifest={"frames": {"samples": [{"file": gone, "timeS": 1.5}]}})["frames"]}
    assert by_name["image_999998.jpg"] == {"name": "image_999998.jpg", "timeS": None, "gps": None, "solved": None, "offsetM": None,
                                          "height": None, "headingDeg": None, "pitchDeg": None}
    assert by_name["image_999999.jpg"]["gps"] and by_name["image_999999.jpg"]["solved"] is None
    assert by_name[gone]["solved"] and by_name[gone]["gps"] is None and by_name[gone]["timeS"] == 1.5


def _rotation(right: list[float], down: list[float], ahead: list[float]) -> list[float]:
    """OpenSfM's rotation for a camera with these axes, each given as east, north, up."""
    turn = np.array([right, down, ahead], float)
    angle = math.acos((np.trace(turn) - 1) / 2)
    return list(np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]]) / (2 * math.sin(angle)) * angle)


def test_camera_directions():
    s = math.sqrt(0.5)
    assert geomap._looking(_rotation([0, -1, 0], [0, 0, -1], [1, 0, 0])) == pytest.approx((90, 0), abs=0.01), "level, east"
    assert geomap._looking(_rotation([0, 1, 0], [s, 0, -s], [-s, 0, -s])) == pytest.approx((270, -45), abs=0.01), "west, half down"
    # A camera facing east, tilted one degree past straight down. The top of its picture is still east.
    c, t = math.cos(math.radians(1)), math.sin(math.radians(1))
    assert geomap._looking(_rotation([0, -1, 0], [-c, 0, t], [-t, 0, -c])) == pytest.approx((90, -89), abs=0.01)


def test_the_engines_cameras_look_along_the_flight(project):
    """This drone flew forward with its camera tilted down."""
    found = geomap.describe_map(project)
    frames = [f for f in found["frames"] if f["solved"]]
    first, last = frames[0], frames[-1]
    course = math.degrees(math.atan2(last["solved"][0] - first["solved"][0], last["solved"][1] - first["solved"][1]))
    for frame in frames:
        assert abs(frame["headingDeg"] - course) < 15 and -40 < frame["pitchDeg"] < -10, frame
        assert 150 < frame["height"] < 156


def test_the_model_offset_comes_from_the_engine(project):
    assert geomap.describe_map(project)["modelOffset"] is None
    coords = project / "odm" / "odm_georeferencing" / "coords.txt"
    coords.write_text("WGS84 UTM 52N\n476294 4046050\n112.0 41.9 153.0\n", encoding="utf-8")
    assert geomap.describe_map(project)["modelOffset"] == [476294, 4046050]
    coords.write_text("WGS84 UTM 52N\nnot a number\n", encoding="utf-8")
    assert geomap.describe_map(project)["modelOffset"] is None


def _srt(path: Path, cues: list[tuple[int, float | None]]) -> Path:
    path.write_text("\n".join(
        f"{i}\n00:00:{s:02d},000 --> 00:00:{s + 1:02d},000\n" + (f"[latitude: {lat}] [longitude: 128.0]\n" if lat else "no fix\n")
        for i, (s, lat) in enumerate(cues, 1)), encoding="utf-8")
    return path


def test_the_flight_path_breaks_where_positions_are_missing(project):
    _srt(project / geomap.TELEMETRY_FILE, [(0, 36.0), (1, 36.0001), (2, 36.0001), (3, 36.0002), (4, None), (5, None), (6, None), (7, 36.0009), (8, 36.001)])
    track = geomap.describe_map(project)["track"]
    assert [len(line) for line in track] == [3, 2], "one repeated position dropped, no line across the gap"
    assert track[0][1][1] - track[0][0][1] == pytest.approx(11.1, abs=0.1)


def test_a_telemetry_file_outside_the_project_counts_only_when_unchanged(project, tmp_path_factory):
    srt = _srt(tmp_path_factory.mktemp("card") / "flight.srt", [(0, 36.0), (1, 36.001)])
    used = {"inputs": {"telemetry": {"sha256": file_sha256(srt)}}}
    assert geomap.describe_map(project, srt_path=srt, manifest=used)["track"]
    assert geomap.describe_map(project, srt_path=srt)["track"] == [], "nothing recorded says this is the file"
    _srt(srt, [(0, 40.0), (1, 40.001)])
    assert geomap.describe_map(project, srt_path=srt, manifest=used)["track"] == []
    srt.unlink()
    assert geomap.describe_map(project, srt_path=srt, manifest=used)["track"] == []


def test_tiles_show_the_picture_at_its_place_and_leave_the_export_untouched(project):
    source = project / "odm" / "odm_orthophoto" / "odm_orthophoto.tif"
    before = file_sha256(source)
    ortho = geomap.describe_map(project)["orthophoto"]
    assert (ortho["width"], ortho["height"], ortho["levels"], ortho["pixelWidth"], ortho["pixelHeight"]) == (700, 500, 2, 0.05, 0.05)

    first = _pixels(project, 0, 0, 0)
    assert first.shape == (256, 256, 4)
    assert first[49, 10, 3] == 0 and tuple(first[50, 10]) == (200, 0, 0, 255)
    middle = _pixels(project, 0, 1, 0)
    assert tuple(middle[100, 350 - 256 - 1]) == (200, 0, 0, 255) and tuple(middle[100, 350 - 256]) == (0, 0, 200, 255)
    corner = _pixels(project, 0, 2, 1)
    assert corner[499 - 256, 699 - 512, 3] == 255 and not corner[500 - 256:].any() and not corner[:, 700 - 512:].any()
    whole = _pixels(project, 2, 0, 0)
    assert tuple(whole[60, 80]) == (200, 0, 0, 255) and tuple(whole[60, 95]) == (0, 0, 200, 255) and not whole[:, 175:].any()
    edge = whole[12, 40]
    assert edge[3] == 0 or edge[0] >= 190, "half-covered pixels must not turn dark"
    for outside in ((0, 3, 0), (0, 0, 2), (2, 1, 0), (0, -1, 0), (0, 10**9, 0)):
        # Outside the picture the map still asks for a tile: an empty image, never an error body the browser refuses.
        assert not np.asarray(Image.open(io.BytesIO(geomap.tile(project, *outside))))[..., 3].any(), outside
    assert geomap.tile(project, 31, 0, 0) is None and geomap.tile(project, -1, 0, 0) is None

    assert file_sha256(source) == before and [p.name for p in source.parent.iterdir()] == [source.name]


def test_the_hair_uneven_pixels_of_a_real_orthophoto_are_kept_as_they_are(project):
    real = Affine(0.07999876116168081, 0, 475950.8998834018, 0, -0.07999678242684914, 4046331.751714586)  # Path5, Fast
    _ortho(project / "odm" / "odm_orthophoto" / "odm_orthophoto.tif", transform=real)
    ortho = geomap.describe_map(project)["orthophoto"]
    assert (ortho["pixelWidth"], ortho["pixelHeight"], ortho["left"], ortho["top"]) == (real.a, -real.e, real.c, real.f)


def test_a_project_without_an_orthophoto_still_names_its_coordinate_system(project):
    shutil.rmtree(project / "odm" / "odm_orthophoto")
    found = geomap.describe_map(project)
    assert found["orthophoto"] is None and found["orthophotoProblem"] is None
    assert found["crs"]["name"] == "WGS 84 / UTM zone 52N"


@pytest.mark.parametrize("change, reason", [
    ({"crs": None}, "no position"),
    ({"dtype": "uint16"}, "ordinary colour"),
    ({"bands": 1}, "ordinary colour"),
    ({"transform": Affine(0.05, 0.01, 300000, 0.01, -0.05, 4000000)}, "rotated"),
    ({"transform": Affine(0.05, 0, 300000, 0, -0.06, 4000000)}, "uneven"),
])
def test_a_picture_that_cannot_be_placed_exactly_is_left_out(project, change, reason):
    _ortho(project / "odm" / "odm_orthophoto" / "odm_orthophoto.tif", **{"bands": 3, **change})
    found = geomap.describe_map(project)
    assert found["orthophoto"] is None and reason in found["orthophotoProblem"]
    assert found["frames"], "positions are still shown"


def test_units_other_than_metres_are_converted_and_named(project):
    # NAD83 / Texas Central (US survey feet): the same offset must come out in metres.
    x0, y0 = 3000000, 10000000
    _ortho(project / "odm" / "odm_orthophoto" / "odm_orthophoto.tif", crs="EPSG:2277", transform=from_origin(x0, y0, 0.2, 0.2))
    frame = project / "extract" / "frames"
    shutil.rmtree(frame)
    frame.mkdir()
    Image.new("RGB", (8, 8)).save(frame / "a.jpg")
    (lon,), (lat,) = geomap.reproject("EPSG:2277", geomap.GEOGRAPHIC, [x0], [y0])
    write_gps_exif(frame / "a.jpg", lat, lon)
    (project / "odm" / "odm_report" / "shots.geojson").write_text(json.dumps(
        {"features": [{"properties": {"filename": "a.jpg", "translation": [x0 + 100, y0, 0]}}]}), encoding="utf-8")
    found = geomap.describe_map(project)
    assert found["crs"]["unit"] == "US survey foot" and found["crs"]["gpsDatum"] is False
    assert found["offsets"]["maxM"] == pytest.approx(30.48, abs=0.05)


def test_a_damaged_picture_leaves_the_positions(project):
    source = project / "odm" / "odm_orthophoto" / "odm_orthophoto.tif"
    source.write_bytes(b"II*\0" + b"\0" * 100)
    found = geomap.describe_map(project)
    assert "could not be read" in found["orthophotoProblem"] and found["frames"]


def test_the_service_only_maps_finished_projects_with_a_position(project, tmp_path_factory, monkeypatch):
    store = JobStore(tmp_path_factory.mktemp("jobs"))
    monkeypatch.setattr(main_mod, "store", store)
    client = TestClient(main_mod.app)
    job = store.create(project / "video.mp4")
    shutil.copytree(project, job.work_dir, dirs_exist_ok=True)
    url = f"/jobs/{job.id}/map"
    assert client.get("/jobs/unknown/map").status_code == 404
    assert client.get(url).status_code == 409
    job.stage = "ready"
    refused = client.get(url)
    assert refused.status_code == 409 and "no position on Earth" in refused.json()["detail"], "ODM invents coordinates for such projects"
    job.is_georeferenced = True
    assert client.get(url).json()["orthophoto"]["width"] == 700
    png = client.get(f"{url}/tiles/0/0/0")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    edge = client.get(f"{url}/tiles/0/9/9")
    assert edge.status_code == 200 and edge.headers["content-type"] == "image/png"
    assert client.get(f"{url}/tiles/31/0/0").status_code == 404
