"""Telemetry is longitude then latitude in the SRT, and easting then northing on the map. A swap puts the flight elsewhere."""
from __future__ import annotations

from pathlib import Path

from rasterio.crs import CRS

from orchestrator.geomap import _track


def test_a_london_flight_lands_at_its_utm_easting_and_northing(tmp_path: Path):
    srt = tmp_path / "flight.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\n[latitude: 51.5] [longitude: -0.1] [abs_alt: 50.0]\n\n"
        "2\n00:00:01,000 --> 00:00:02,000\n[latitude: 51.501] [longitude: -0.1] [abs_alt: 50.0]\n",
        encoding="utf-8",
    )
    (line,) = _track(srt, CRS.from_epsg(32630), 1.0)  # UTM zone 30N
    easting, northing = line[0]
    # Central London in zone 30N is near easting 701 km and northing 5 709 km. Swapped, neither value fits.
    assert 700_000 < easting < 702_500
    assert 5_709_000 < northing < 5_710_000
    assert line[1][1] > northing, "moving north must increase northing"
