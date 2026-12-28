"""Unit tests for datasets.py. They run offline; no dataset is downloaded."""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datasets  # noqa: E402


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.d = datasets.load()

    def test_every_file_has_md5_bytes_and_https_url(self) -> None:
        for ds in self.d["datasets"]:
            for f in ds["files"]:
                self.assertRegex(f["md5"], r"^[0-9a-f]{32}$", f["name"])
                self.assertGreater(f["bytes"], 0, f["name"])
                self.assertTrue(f["url"].startswith("https://zenodo.org/"), f["name"])

    def test_every_dataset_states_licence_and_truth(self) -> None:
        for ds in self.d["datasets"]:
            self.assertIn(ds["licence"], {"CC-BY-4.0"}, ds["id"])
            self.assertIsInstance(ds["truthAvailable"], bool, ds["id"])
            self.assertTrue(ds["attribution"], ds["id"])

    def test_path5_md5_matches_the_benchmark_readme(self) -> None:
        readme = (Path(datasets.HERE) / "README.md").read_text(encoding="utf-8")
        ds = datasets.by_id(self.d, "path5")
        mp4 = next(f for f in ds["files"] if f["name"] == "Path5.mp4")
        self.assertIn(mp4["md5"], readme)

    def test_unknown_dataset_is_an_error(self) -> None:
        with self.assertRaises(KeyError):
            datasets.by_id(self.d, "nope")


class CheckTests(unittest.TestCase):
    def test_missing_wrong_size_and_wrong_md5_are_reported(self) -> None:
        payload = b"posEye"
        spec = {"name": "x.bin", "bytes": len(payload), "md5": datasets.hashlib.md5(payload).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(datasets.check_file(root / "x.bin", spec), "missing")
            (root / "x.bin").write_bytes(payload[:3])
            self.assertIn("size", datasets.check_file(root / "x.bin", spec))
            (root / "x.bin").write_bytes(b"XXXXXX")
            self.assertEqual(datasets.check_file(root / "x.bin", spec), "MD5 differs")
            (root / "x.bin").write_bytes(payload)
            self.assertIsNone(datasets.check_file(root / "x.bin", spec))


class FetchTests(unittest.TestCase):
    def test_bad_download_is_removed_and_fails(self) -> None:
        good = b"0123456789"
        ds = {"id": "t", "files": [{"name": "a.bin", "bytes": len(good),
                                    "md5": datasets.hashlib.md5(good).hexdigest(), "url": "https://zenodo.org/x"}]}
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                datasets.fetch(ds, Path(tmp), opener=lambda url: io.BytesIO(b"corrupted!!"))
            self.assertFalse((Path(tmp) / "a.bin").exists())
            self.assertFalse((Path(tmp) / "a.bin.part").exists())

    def test_good_download_is_kept(self) -> None:
        good = b"0123456789"
        ds = {"id": "t", "files": [{"name": "a.bin", "bytes": len(good),
                                    "md5": datasets.hashlib.md5(good).hexdigest(), "url": "https://zenodo.org/x"}]}
        with tempfile.TemporaryDirectory() as tmp:
            datasets.fetch(ds, Path(tmp), opener=lambda url: io.BytesIO(good))
            self.assertEqual((Path(tmp) / "a.bin").read_bytes(), good)

    def test_fetch_refuses_without_yes(self) -> None:
        self.assertEqual(datasets.main(["fetch", "path5", "/tmp/never-used"]), 2)


if __name__ == "__main__":
    unittest.main()
