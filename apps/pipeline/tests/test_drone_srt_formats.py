"""Telemetry as real drones write it.

Entries marked "sample" are copied from https://github.com/JuanIrache/DJI_SRT_Parser/tree/master/samples
(MIT, Copyright (c) 2018 JuanIrache; npm package dji_srt_parser 1.3.10). DJI's spacing and spelling are kept.
"""
from pathlib import Path

import piexif
import pytest
from PIL import Image

from pipeline.exif import write_gps_exif
from pipeline.srt import describe, parse_srt, sample_at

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


BRACKETS = "[iso : 100] [shutter : 1/500.0] [fnum : 280] [ev : 0] [ct : 5500] [color_md : default] [focal_len : 240] "


@pytest.mark.parametrize("body, position, absolute, relative, reference, clock", [
    # Mavic Pro, first firmware (sample old_format.SRT). Month and day have no leading zero.
    ("HOME(149.0251,-20.2532) 2017.8.5 14:11:51\nGPS(149.0251,-20.2533,16) Hb:1.9 Hs:1.9\nISO:100 TV:60 EV: 0 IR:F2.8",
     (-20.2533, 149.0251), None, 1.9, "relative", "2017-08-05T14:11:51"),
    # Mavic Pro (sample mavic_pro.SRT)
    ("HOME(149.0251,-20.2532) 2017.08.05 14:11:51\nGPS(149.0251,-20.2533,16) BAROMETER:1.9\nISO:100 Shutter:60 EV: Fnum:2.2",
     (-20.2533, 149.0251), None, 1.9, "relative", "2017-08-05T14:11:51"),
    # Phantom 4 Pro (sample p4p_sample.SRT)
    ("F/3.2, SS 160, ISO 100, EV 0, GPS (8.2090, 47.4692, 18), D 49.21m, H 45.60m, H.S 0.00m/s, V.S 0.00m/s ",
     (47.4692, 8.2090), None, 45.6, "relative", None),
    # Phantom 4 RTK (sample p4_rtk.SRT). HOME has an altitude of its own, which is not the drone's.
    ("F/5.6, SS 400, ISO 100, EV 0, GPS (-58.851745, -34.237922, 15), HOME (-58.847509, -34.232707, -57.98m), D 698.70m, "
     "H 85.80m, H.S 0.00m/s, V.S 0.00m/s, F.PRY (2.7°, -7.0°, 110.1°), G.PRY (-24.4°, 0.0°, 110.4°)",
     (-34.237922, -58.851745), None, 85.8, "relative", None),
    # Phantom 4 RTK with a correction signal writes RTK for GPS (zenodo.org/records/23249633, CC BY 4.0).
    ("F/3.5, SS 320, ISO 100, EV -0.7, RTK (126.952051, 37.455979, 28), HOME (126.952025, 37.455954, 35.78m), D 3.60m, "
     "H 16.18m, H.S 0.00m/s, V.S 0.00m/s, F.PRY (-3.3°, 1.0°, -165.5°), G.PRY (-44.7°, 0.0°, -164.6°)",
     (37.455979, 126.952051), None, 16.18, "relative", None),
    # Mavic Mini (sample mavic_mini.SRT)
    ("F/2.8, SS 30.15, ISO 260, EV -1.7, GPS (-121.7458, 48.0771, 17), D 221.21m, H 200.70m, H.S n/a, V.S n/a ",
     (48.0771, -121.7458), None, 200.7, "relative", None),
    # Matrice 300 (sample matrice_300.srt)
    ("2022.06.21 16:06:17\nGPS(36.6146,-6.1120,0.0M) BAROMETER:0.3M",
     (36.6146, -6.1120), None, 0.3, "relative", "2022-06-21T16:06:17"),
    # Mavic 2 Zoom (sample m2zoom.SRT): plain "altitude" is absolute; the ground there is at 215 m.
    ('<font size="36">FrameCnt : 1, DiffTime : 16ms\n2020-04-02 15:19:58,720,764\n' + BRACKETS +
     "[latitude : 31.452012] [longtitude : 74.398751] [altitude: 213.983002] </font>",
     (31.452012, 74.398751), 213.983002, None, "absolute", "2020-04-02T15:19:58.720000"),
    # Mavic Air 2 (sample mavic_air2.srt): the same word is height above take-off; the ground there is at 198 m.
    ('<font size="36">SrtCnt : 1, DiffTime : 16ms\n2022-05-01 15:01:58,531,716\n' + BRACKETS +
     "[latitude: 41.420684] [longitude: 2.162162] [altitude: 27.300000] </font>",
     (41.420684, 2.162162), None, 27.3, "relative", "2022-05-01T15:01:58.531000"),
    # Air 2S (sample air2s.srt)
    ('<font size="36">SrtCnt : 1, DiffTime : 33ms\n2022-08-07 13:40:40,774,808\n' + BRACKETS +
     "[latitude: 41.424724] [longitude: 2.234156] [altitude: 117.000000] </font>",
     (41.424724, 2.234156), None, 117.0, "relative", "2022-08-07T13:40:40.774000"),
    # Mavic 3 (sample MAVIC3.srt)
    ('<font size="28">FrameCnt: 1, DiffTime: 20ms\n2021-12-25 12:27:52.373\n[iso: 220] [shutter: 1/8000.0] [fnum: 3.2] [ev: 0] '
     "[ct: 5115] [color_md : default] [focal_len: 24.00] [latitude: 3.41531] [longitude: -3.37440] [rel_alt: -2.400 abs_alt: 0.401] </font>",
     (3.41531, -3.3744), 0.401, -2.4, "absolute", "2021-12-25T12:27:52.373000"),
    # Mavic Air (sample mavic_air.SRT) writes no position at all.
    ('<font size="36">FrameCnt : 1, DiffTime : 39ms\n2018-02-19 08:04:51,265,847\n[iso : 100] [shutter : 1/240.0] [fnum : 280] [ev : 0] [ct : 5627] </font>',
     (None, None), None, None, "unknown", "2018-02-19T08:04:51.265000"),
    # Autel, punctuation of a real EVO file with other digits. East of Greenwich; the ExifTool example above is west.
    ("HOME(E: 11.500000, N: 48.100000) 2024-05-17 15:11:16\nGPS(E: 11.501000, N: 48.101000, 319.15m) \nISO:100 SHUTTER:40 EV:0.0 F-NUM:2.8 ",
     (48.101, 11.501), 319.15, None, "absolute", "2024-05-17T15:11:16"),
])
def test_position_height_and_clock_of_each_drone(tmp_path, body, position, absolute, relative, reference, clock):
    s = _one(tmp_path, body)
    assert (s.latitude, s.longitude) == position
    assert (s.altitude, s.relative_altitude, s.altitude_ref) == (absolute, relative, reference)
    assert (s.timestamp.isoformat() if s.timestamp else None) == clock


def _flight(tmp_path: Path, *bodies: str):
    path = tmp_path / "flight.srt"
    path.write_text("\n\n".join(f"{i}\n00:00:{i:02},000 --> 00:00:{i + 1:02},000\n{b}" for i, b in enumerate(bodies)), encoding="utf-8")
    return parse_srt(path)


def test_stills_between_one_second_entries_get_their_own_position(tmp_path):
    samples = _flight(tmp_path, "GPS(11.0000,48.0000,16) BAROMETER:10.0", "GPS(11.0004,48.0008,16) BAROMETER:12.0", "GPS(0.0,0.0,0) BAROMETER:12.0")
    at = [sample_at(samples, t) for t in (0, 0.25, 0.5, 1.0)]
    assert [round(s.latitude, 6) for s in at] == [48.0, 48.0002, 48.0004, 48.0008]
    assert [round(s.longitude, 6) for s in at] == [11.0, 11.0001, 11.0002, 11.0004]
    assert at[2].relative_altitude == 11.0 and at[2].altitude is None
    assert sample_at(samples, 1.6).latitude == 48.0008, "the next entry has no fix, so the last position is kept"


def test_a_missing_height_or_the_date_line_does_not_spoil_a_position(tmp_path):
    height = _flight(tmp_path, "GPS(E: 11.0, N: 48.0, 300.0m)", "GPS(E: 11.0, N: 48.0)")
    assert sample_at(height, 0.5).altitude == 300.0, "one still without altitude makes the engine ignore all of them"
    line = _flight(tmp_path, "GPS(179.9999,-17.0,16)", "GPS(-179.9999,-17.0,16)")
    assert sample_at(line, 0.5).longitude == 179.9999


def test_coarse_positions_are_reported(tmp_path):
    assert describe(_flight(tmp_path, "GPS(11.0000,48.1234,16)"))["positionDecimals"] == 4
    assert describe(_flight(tmp_path, "GPS(0.0,0.0,0)"))["positionDecimals"] is None


def test_drone_clock_is_not_presented_as_utc(tmp_path):
    sample = _one(tmp_path, DJI_BRACKETS)
    assert sample.timestamp.isoformat() == "2025-08-18T14:37:56.406000"
    image = tmp_path / "frame.jpg"
    Image.new("RGB", (8, 8)).save(image)
    write_gps_exif(image, sample.latitude, sample.longitude, timestamp=sample.timestamp)
    exif = piexif.load(str(image))
    assert exif["Exif"][piexif.ExifIFD.DateTimeOriginal] == b"2025:08:18 14:37:56"
    assert piexif.GPSIFD.GPSTimeStamp not in exif["GPS"], "EXIF defines GPS time as UTC; the SRT does not say which zone it uses"
