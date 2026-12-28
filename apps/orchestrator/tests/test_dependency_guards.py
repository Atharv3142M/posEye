"""Guards for dependency advisories that posEye is not exposed to today.

Pillow advisory CVE-2026-137940 is a crash in ``PIL.ImageMath``. posEye must not
call that module. If a future change starts using it, this test fails so the
advisory is re-checked before the change ships. Pillow 13.1.0, the version
listed for the fix, was not on PyPI when this guard was written.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SOURCE_ROOTS = [REPO / "apps" / "orchestrator" / "src", REPO / "apps" / "pipeline" / "src"]
PATTERN = re.compile(r"ImageMath")


def test_no_source_uses_pillow_imagemath():
    offenders = []
    for root in SOURCE_ROOTS:
        for path in root.rglob("*.py"):
            if PATTERN.search(path.read_text(encoding="utf-8", errors="replace")):
                offenders.append(str(path.relative_to(REPO)))
    assert offenders == [], (
        "PIL.ImageMath is affected by CVE-2026-137940 and must not be used "
        f"until Pillow with the fix is pinned: {offenders}"
    )


def test_windows_lock_pins_pillow_with_hashes():
    lock = (REPO / "scripts" / "requirements-windows.lock").read_text(encoding="utf-8")
    match = re.search(r"^pillow==([0-9.]+) \\\n((?:\s+--hash=sha256:[0-9a-f]{64}.*\n?)+)", lock, re.M)
    assert match, "pillow must be pinned with sha256 hashes in the Windows lock"
    assert len(re.findall(r"--hash=sha256:", match.group(2))) >= 1
