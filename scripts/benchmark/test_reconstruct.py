"""Tests for reconstruct.measure: it must write result.json from run.json without a new engine run. Runs offline."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reconstruct  # noqa: E402


class MeasureTest(unittest.TestCase):
    def make_work(self, root, engine_exit):
        work = root / "work"
        work.mkdir()
        run = {"result": {"video": "clip.mp4", "fps": 3, "engineExit": engine_exit, "kept": 2,
                          "preset": "balanced", "engineArgs": [], "extractSeconds": 1, "engineSeconds": 2},
               "keptSamples": [0, 10]}
        (work / "run.json").write_text(json.dumps(run))
        video = root / "clip.mp4"
        video.write_bytes(b"not really a video")
        return work, video

    def test_writes_result_from_run_json_with_explicit_video_and_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work, video = self.make_work(root, engine_exit=0)
            reconstruct.measure(work, video=video, engine_exit=1)
            res = json.loads((work / "result.json").read_text())
            self.assertEqual(res["outcome"], "engine-failed")
            self.assertEqual(res["videoName"], "clip.mp4")
            self.assertEqual(res["kept"], 2)

    def test_engine_exit_defaults_to_run_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work, video = self.make_work(root, engine_exit=0)
            reconstruct.measure(work, video=video)
            res = json.loads((work / "result.json").read_text())
            self.assertEqual(res["outcome"], "no-output")


if __name__ == "__main__":
    unittest.main()
