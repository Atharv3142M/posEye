"""Tests for report.py with synthetic records. Offline."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report  # noqa: E402
import test_result_schema as tr  # noqa: E402


def rec(**over):
    r = tr.good_record()
    r.update(over)
    return r


class ReportTests(unittest.TestCase):
    def write(self, root: Path, name: str, record: dict) -> None:
        d = root / name
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps(record), encoding="utf-8")

    def test_failures_are_listed_and_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "a", rec(preset="fast", outcome="ok", engineSeconds=100, enginePeakGB=2.0))
            self.write(root, "b", rec(preset="fast", outcome="engine-failed", engineExit=1, engineSeconds=5))
            self.write(root, "c", rec(preset="balanced", outcome="ok", engineSeconds=300))
            text = report.render(report.load(root))
            self.assertIn("| b | fast | engine-failed |", text)
            self.assertIn("| fast | 2 | 1 | 1 | 0 |", text)
            self.assertIn("| balanced | 1 | 1 | 0 | 0 |", text)

    def test_records_from_other_schemas_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "old", {"preset": "fast", "engineExit": 0})
            self.assertEqual(report.load(root), [])
            self.assertIn("No records found.", report.render([]))

    def test_invalid_record_is_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = rec(outcome="ok", engineExit=3)
            self.write(root, "bad", bad)
            text = report.render(report.load(root))
            self.assertIn("invalid record", text)

    def test_gis_and_gps_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, "g", rec(preset="fast", outcome="ok", gps={"rmseM": 1.2, "maxM": 3.4},
                                      gis={"orthophoto": {"valid": True}}))
            text = report.render(report.load(root))
            self.assertIn("3.4 m", text)
            self.assertIn("| valid |", text)


if __name__ == "__main__":
    unittest.main()
