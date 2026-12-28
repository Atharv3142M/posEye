"""Hostile control-point and checkpoint files: rejected with a message, never an exception, never silently accepted."""
from __future__ import annotations

from pathlib import Path

import pytest

from orchestrator.gcp import MAX_GCP_BYTES, validate_gcp_file

MANIFEST = {"files": [
    {"name": "DJI_0001.jpg", "role": "frame", "width": 4000, "height": 3000},
    {"name": "m.png", "role": "mask", "width": 4, "height": 4},
]}
HEADER = "EPSG:32630\n"
GOOD = HEADER + "500000 5600000 50 100 200 DJI_0001.jpg\n"


def _check(tmp_path: Path, data: bytes, role: str = "control"):
    path = tmp_path / "gcp_list.txt"
    path.write_bytes(data)
    return validate_gcp_file(path, MANIFEST, role)


@pytest.mark.parametrize("data", [
    b"",
    b"   \n\n",
    HEADER.encode(),
    b"EPSG:32630\n\xff\xfe 1 2 3 4 5 DJI_0001.jpg\n",
    (HEADER + "nan 1 2 3 4 DJI_0001.jpg\n").encode(),
    (HEADER + "1e400 1 2 3 4 DJI_0001.jpg\n").encode(),
    (HEADER + "5 5 5 1 1 m.png\n").encode(),
    (HEADER + "5 5 5 1 1 ../../etc/passwd\n").encode(),
    (HEADER + "5 5 5 1 1 DJI_０００１.jpg\n").encode(),
    ("EPSG:32630; rm -rf /\n5 5 5 1 1 DJI_0001.jpg\n").encode(),
    b"x" * (MAX_GCP_BYTES + 1),
    (HEADER + "# only a comment\n").encode(),
])
def test_hostile_files_are_refused_with_a_message(tmp_path: Path, data: bytes):
    result = _check(tmp_path, data)
    assert not result.ok and result.errors


def test_a_point_name_longer_than_the_app_allows_is_refused(tmp_path: Path):
    # The in-app tagger caps names at 64 characters; the file is the same kind of input, so it gets the same limit.
    result = _check(tmp_path, (HEADER + "5 5 5 1 1 DJI_0001.jpg " + "N" * 65 + "\n").encode())
    assert not result.ok
    assert any("name" in e and "64" in e for e in result.errors)


def test_a_name_of_64_characters_is_accepted(tmp_path: Path):
    result = _check(tmp_path, (HEADER + "5 5 5 1 1 DJI_0001.jpg " + "N" * 64 + "\n").encode())
    assert result.ok


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_a_byte_order_mark_and_either_line_ending_are_fine(tmp_path: Path, newline: str):
    data = b"\xef\xbb\xbf" + (GOOD.replace("\n", newline)).encode()
    assert _check(tmp_path, data).ok
