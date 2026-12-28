"""Checks the committed synthetic-small fixture: hashes, deterministic rebuild, and the height labels."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE / "synthetic-small"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "heights"))
import make_fixture  # noqa: E402
import score_heights  # noqa: E402


class FixtureTests(unittest.TestCase):
    def test_committed_files_match_their_hashes(self) -> None:
        spec = json.loads((ROOT / "fixture.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["schema"], "poseye.benchmark-fixture")
        self.assertEqual(spec["schemaVersion"], make_fixture.VERSION)
        for rel, digest in spec["files"].items():
            self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), digest, rel)

    def test_rebuild_is_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fx"
            make_fixture.build(ROOT / "truth.json", out)
            a = json.loads((ROOT / "fixture.json").read_text(encoding="utf-8"))["files"]
            b = json.loads((out / "fixture.json").read_text(encoding="utf-8"))["files"]
            self.assertEqual(a, b)

    def test_height_labels_match_the_claims(self) -> None:
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        for run in manifest["runs"]:
            folder = ROOT / run["folder"]
            count, residuals = score_heights.camera_height_residuals(
                folder / "shots.geojson", folder / "telemetry.srt")
            self.assertEqual(count, run["frames"])
            self.assertEqual(len(residuals), run["frames"])
            label = score_heights.verdict(float(residuals.std()), len(residuals))
            self.assertEqual(label, run["claimedLabel"], run["id"])

    def test_truth_is_exact_for_the_good_run(self) -> None:
        truth = json.loads((ROOT / "truth.json").read_text(encoding="utf-8"))
        good = json.loads((ROOT / "runs/good/shots.geojson").read_text(encoding="utf-8"))
        for feat, fr in zip(good["features"], truth["frames"]):
            self.assertAlmostEqual(feat["properties"]["translation"][2] - make_fixture.ABS_BASE, fr["true"][2], places=6)


if __name__ == "__main__":
    unittest.main()
