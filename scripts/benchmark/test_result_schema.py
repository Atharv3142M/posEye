"""Tests for result_schema.py: valid and invalid records, provenance, and hashing. Runs offline."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import result_schema as rs  # noqa: E402

IMAGE = "opendronemap/nodeodm@sha256:" + "f" * 64


def good_record(**over):
    rec = {
        "schema": rs.SCHEMA, "schemaVersion": 1, "command": ["reconstruct.py", "a.mp4"],
        "repoSha": "a" * 40, "repoDirty": False, "nodeodmImage": IMAGE,
        "videoName": "a.mp4", "videoSha256": "b" * 64, "videoBytes": 10,
        "preset": "balanced", "engineArgs": [], "engineExit": 0, "extractSeconds": 3,
        "engineSeconds": 120, "workBytes": 500, "outcome": "ok",
    }
    rec.update(over)
    return rec


class ValidateTests(unittest.TestCase):
    def test_good_record_has_no_problems(self) -> None:
        self.assertEqual(rs.validate(good_record()), [])

    def test_missing_and_wrong_type_fields_are_reported(self) -> None:
        rec = good_record()
        del rec["videoSha256"]
        rec["engineExit"] = "0"
        problems = rs.validate(rec)
        self.assertIn("missing videoSha256", problems)
        self.assertIn("engineExit has the wrong type", problems)

    def test_bool_is_not_an_int(self) -> None:
        self.assertIn("engineExit has the wrong type", rs.validate(good_record(engineExit=True)))

    def test_ok_outcome_needs_zero_exit(self) -> None:
        self.assertTrue(rs.validate(good_record(engineExit=2)))

    def test_unpinned_image_is_rejected(self) -> None:
        self.assertIn("nodeodmImage is not pinned by digest",
                      rs.validate(good_record(nodeodmImage="opendronemap/nodeodm:latest")))

    def test_bad_shas_are_rejected(self) -> None:
        self.assertTrue(rs.validate(good_record(videoSha256="xyz")))
        self.assertTrue(rs.validate(good_record(repoSha="abc")))
        self.assertEqual(rs.validate(good_record(repoSha="unknown")), [])

    def test_dumps_refuses_an_invalid_record(self) -> None:
        with self.assertRaises(ValueError):
            rs.dumps(good_record(outcome="maybe"))


class ProvenanceTests(unittest.TestCase):
    def test_hash_matches_hashlib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "v.bin"
            f.write_bytes(b"posEye" * 1000)
            self.assertEqual(rs.sha256_file(f), hashlib.sha256(f.read_bytes()).hexdigest())

    def test_provenance_fields_are_complete_and_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            (work / "sub").mkdir(parents=True)
            (work / "sub" / "x.txt").write_bytes(b"12345")
            video = Path(tmp) / "clip.mp4"
            video.write_bytes(b"video")
            prov = rs.provenance(video, ["reconstruct.py", "clip.mp4"], IMAGE, work)
            rec = good_record(**prov, engineExit=0, extractSeconds=1, engineSeconds=2, preset="fast", engineArgs=[])
            self.assertEqual(prov["workBytes"], 5)
            self.assertEqual(prov["videoBytes"], 5)
            self.assertEqual(rs.validate(rec), [])


if __name__ == "__main__":
    unittest.main()
