"""Tests for validate_gis.py using rasterio-made files in a temp folder. Offline."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parent))
import validate_gis as vg  # noqa: E402


def write_tif(path: Path, crs, origin=(500000.0, 5700000.0), res=10.0, overviews=False, tiled=False):
    data = np.arange(64, dtype="uint8").reshape(1, 8, 8)
    profile = dict(driver="GTiff", width=8, height=8, count=1, dtype="uint8",
                   transform=from_origin(origin[0], origin[1], res, res))
    if crs is not None:
        profile["crs"] = CRS.from_epsg(crs) if isinstance(crs, int) else crs
    if tiled:
        profile.update(tiled=True, blockxsize=16, blockysize=16)
    with rasterio.open(path, "w", **profile) as ds:
        ds.write(data)
        if overviews:
            from rasterio.enums import Resampling
            ds.build_overviews([2], Resampling.nearest)


class RasterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_projected_metre_raster_passes(self):
        p = self.dir / "ok.tif"
        write_tif(p, 32630)
        r = vg.check_raster(p)
        self.assertTrue(r["valid"], r["problems"])
        self.assertEqual(r["epsg"], 32630)
        self.assertEqual(r["units"], "metre")

    def test_missing_crs_fails(self):
        p = self.dir / "nocrs.tif"
        write_tif(p, None)
        r = vg.check_raster(p)
        self.assertFalse(r["valid"])
        self.assertIn("no CRS", r["problems"])

    def test_geographic_raster_reports_degrees_and_checks_range(self):
        p = self.dir / "geo.tif"
        write_tif(p, 4326, origin=(-4.1, 51.5), res=0.0001)
        r = vg.check_raster(p)
        self.assertTrue(r["valid"], r["problems"])
        self.assertEqual(r["units"], "degree")

    def test_cog_requires_tiles_and_overviews(self):
        plain = self.dir / "plain.tif"
        write_tif(plain, 32630)
        r = vg.check_raster(plain, cog=True)
        self.assertFalse(r["valid"])
        self.assertTrue(any("tiled" in x for x in r["problems"]))
        self.assertTrue(any("overviews" in x for x in r["problems"]))

    def test_cog_passes_when_tiled_with_overviews(self):
        p = self.dir / "cog.tif"
        write_tif(p, 32630, tiled=True, overviews=True)
        self.assertTrue(vg.check_raster(p, cog=True)["valid"])


class VectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_wgs84_geojson_passes(self):
        p = self.dir / "a.geojson"
        p.write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-4.1, 51.5]}, "properties": {}}]}))
        self.assertTrue(vg.check_geojson(p)["valid"])

    def test_out_of_range_geojson_fails(self):
        p = self.dir / "bad.geojson"
        p.write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [500000, 5700000]}, "properties": {}}]}))
        r = vg.check_geojson(p)
        self.assertFalse(r["valid"])

    def test_not_a_feature_collection_fails(self):
        p = self.dir / "x.geojson"
        p.write_text(json.dumps({"type": "Feature"}))
        self.assertFalse(vg.check_geojson(p)["valid"])

    def test_cli_exit_status(self):
        p = self.dir / "ok.geojson"
        p.write_text(json.dumps({"type": "FeatureCollection", "features": []}))
        self.assertEqual(vg.main([str(p)]), 0)
        q = self.dir / "bad.geojson"
        q.write_text(json.dumps({"type": "nope"}))
        self.assertEqual(vg.main([str(q)]), 1)


if __name__ == "__main__":
    unittest.main()
