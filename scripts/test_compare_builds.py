"""Tests for the repeat-build gate in compare_builds.py. Run: python -m unittest scripts/test_compare_builds.py"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "compare_builds.py")


def write(root, rel, data=b"x", mtime=None):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.a = os.path.join(self.tmp, "a")
        self.b = os.path.join(self.tmp, "b")
        for root in (self.a, self.b):
            write(root, "posEye.exe", b"exe", mtime=1000)
            write(root, "resources/app.asar", b"app", mtime=1000)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def gate(self):
        report = os.path.join(self.tmp, "report.txt")
        result = subprocess.run([sys.executable, TOOL, "gate", self.a, self.b, report], capture_output=True, text=True)
        return result.returncode, result.stdout

    def test_identical_bytes_pass(self):
        code, _ = self.gate()
        self.assertEqual(code, 0)

    def test_time_only_difference_passes(self):
        os.utime(os.path.join(self.b, "posEye.exe"), (5000, 5000))
        code, _ = self.gate()
        self.assertEqual(code, 0)

    def test_changed_file_fails(self):
        write(self.b, "resources/app.asar", b"APP", mtime=1000)
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("bytes differ: resources/app.asar", out)

    def test_missing_file_fails(self):
        os.remove(os.path.join(self.b, "resources/app.asar"))
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("only in A: resources/app.asar", out)

    def test_extra_file_fails(self):
        write(self.b, "resources/extra.dll", b"new", mtime=1000)
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("only in B: resources/extra.dll", out)

    def test_empty_folder_fails(self):
        shutil.rmtree(self.b)
        os.makedirs(self.b)
        code, out = self.gate()
        self.assertEqual(code, 1)
        self.assertIn("no files to compare", out)


if __name__ == "__main__":
    unittest.main()
