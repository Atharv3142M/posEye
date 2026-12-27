"""Telemetry as real drones write it. Coordinate order follows ExifTool and DJI_SRT_Parser."""
from pathlib import Path

import piexif
import pytest
from PIL import Image

from pipeline.exif import write_gps_exif
from pipeline.srt import parse_srt

# First cue of Path5.srt, https://zenodo.org/records/17990832 (CC BY 4.0). The spelling is DJI's.
DJI_BRACKETS = """<font size="36">FrameCnt: 1, DiffTime: 33ms
2025-08-18 14:37:56,406,744
[iso : 110] [shutter : 1/640.0] [fnum : 280] [ev : 0.3] [ct : 5611] [color_md : default] [focal_len : 240] [latitude: 36.558487] [longtitude: 128.730704] [rel_alt: 40.033 abs_alt: 153.179] [Drone: Yaw:93.3, Pitch:5.0, Roll:-0.6] </font>"""


def _one(tmp_path: Path, body: str):
    path = tmp_path / "flight.srt"
    path.write_text(f"1\n00:00:00,000 --> 00:00:00,033\n{body}\n", encoding="utf-8")
    [sample] = parse_srt(path)
    return sample


@pytest.mark.parametrize("body, expected", [
    (DJI_BRACKETS, (36.558487, 128.730704, 153.179)),
    # Older DJI: longitude first, and the third number counts satellites.
    ("GPS(149.0251,-20.2533,16) BAROMETER:1.9", (-20.2533, 149.0251, None)),
    ("F/3.5, SS 1000, ISO 100, EV 0, GPS (8.6499, 53.1665, 18), D 24.26m, H 6.00m", (53.1665, 8.6499, None)),
    # Matrice 300: latitude first, recognisable by the precision suffix.
    ("GPS(53.1665, 8.6499, 0.0M)", (53.1665, 8.6499, None)),
    ("GPS(W: 109.339287, N: 40.768574, 2371.76m)", (40.768574, -109.339287, 2371.76)),
    # The drone writes zeros until it has a fix.
    ("[latitude: 0.000000] [longitude: 0.000000] [rel_alt: 0.0 abs_alt: 0.0]", (None, None, 0.0)),
])
def test_coordinates_and_altitude(tmp_path, body, expected):
    sample = _one(tmp_path, body)
    assert (sample.latitude, sample.longitude, sample.altitude) == expected


def test_drone_clock_is_not_presented_as_utc(tmp_path):
    sample = _one(tmp_path, DJI_BRACKETS)
    assert sample.timestamp.isoformat() == "2025-08-18T14:37:56.406000"
    image = tmp_path / "frame.jpg"
    Image.new("RGB", (8, 8)).save(image)
    write_gps_exif(image, sample.latitude, sample.longitude, timestamp=sample.timestamp)
    exif = piexif.load(str(image))
    assert exif["Exif"][piexif.ExifIFD.DateTimeOriginal] == b"2025:08:18 14:37:56"
    assert piexif.GPSIFD.GPSTimeStamp not in exif["GPS"], "EXIF defines GPS time as UTC; the SRT does not say which zone it uses"
