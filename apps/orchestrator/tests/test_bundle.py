"""The shared record: redacted by default, with a preview, and never with images, coordinates or folder paths."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from orchestrator import bundle
from orchestrator.manifest import MANIFEST_FILE, SCHEMA, fingerprint


@pytest.fixture
def project(tmp_path: Path) -> Path:
    work = tmp_path / "Farm of Mr Smith"
    work.mkdir()
    (work / "model.glb").write_bytes(b"glb")
    manifest = {
        "schema": SCHEMA, "schemaVersion": 1, "name": "Farm of Mr Smith", "recordedBy": "run",
        "inputs": {"video": {"fileName": "DJI_0001.MP4", "sha256": "a" * 64, "creationTime": "2026-12-01T10:00:00Z"},
                   "telemetry": {"fileName": "DJI_0001.SRT", "sha256": "b" * 64, "altitudeReference": "absolute"}},
        "result": {"georeferenced": True, "horizontalCrs": "EPSG:32652", "checkpointError": {"rms3D": 0.2}},
        "status": {"stage": "ready", "createdAt": "2026-12-01T10:05:00Z", "stages": [{"stage": "ready", "at": "2026-12-01T11:00:00Z"}]},
        "outputs": [{"name": "model.glb", **fingerprint(work / "model.glb")}],
        "checkpoints": {"sha256": "c" * 64, "crsHeader": "+proj=utm +zone=32"},
    }
    (work / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
    return work


def test_by_default_all_four_kinds_of_detail_are_removed(project):
    redacted, removed = bundle.redact(json.loads((project / MANIFEST_FILE).read_text()), set(bundle.CATEGORIES))
    text = json.dumps(redacted)
    for private in ("Mr Smith", "DJI_0001", "2026-12-01", "EPSG:32652", "+zone=32", "absolute", "model.glb"):
        assert private not in text
    assert "inputs.video.fileName" in removed and "result.horizontalCrs" in removed
    assert redacted["inputs"]["video"]["sha256"] == "a" * 64  # hashes stay: they prove the files without naming them


def test_frame_names_times_and_the_operating_system_are_removed_with_their_categories():
    manifest = {"frames": {"samples": [{"index": 1, "timeS": 0.5, "file": "DJI_0001_000001.jpg", "sha256": "d" * 64}]},
                "software": {"platform": "Windows-11-10.0.26100-SP0", "poseye": "1.1.0"},
                "captureCheck": {"warnings": 1, "reason": "Only flight, Mr Smith's farm"}}
    names, _ = bundle.redact(manifest, {"names"})
    assert "file" not in names["frames"]["samples"][0] and "reason" not in names["captureCheck"]
    assert names["frames"]["samples"][0]["sha256"] == "d" * 64
    times, _ = bundle.redact(manifest, {"times"})
    assert "timeS" not in times["frames"]["samples"][0]
    sensors, _ = bundle.redact(manifest, {"sensors"})
    assert "platform" not in sensors["software"] and sensors["software"]["poseye"] == "1.1.0"


def test_only_the_chosen_detail_is_removed(project):
    redacted, _ = bundle.redact(json.loads((project / MANIFEST_FILE).read_text()), {"names"})
    assert "name" not in redacted and "fileName" not in redacted["inputs"]["video"]
    assert redacted["result"]["horizontalCrs"] == "EPSG:32652"
    assert redacted["status"]["createdAt"] == "2026-12-01T10:05:00Z"


def test_an_unknown_kind_of_detail_is_refused(project):
    with pytest.raises(ValueError, match="Unknown detail"):
        bundle.redact({}, {"coordinates"})


def test_the_preview_lists_what_will_leave_and_what_is_kept(project):
    shown = bundle.preview(json.loads((project / MANIFEST_FILE).read_text()), {"times", "place"})
    assert shown["kept"] == ["names", "sensors"]
    assert "status.createdAt" in shown["removedPaths"] and "result.horizontalCrs" in shown["removedPaths"]


def test_the_bundle_holds_only_the_record_and_the_check(project, tmp_path):
    out = tmp_path / "share" / bundle.BUNDLE_NAME
    info = bundle.write_bundle(project, out, set(bundle.CATEGORIES))
    assert info["remove"] == sorted(bundle.CATEGORIES)
    with zipfile.ZipFile(out) as z:
        assert sorted(z.namelist()) == ["bundle.json", "manifest.json", "verification.json"]
        check = json.loads(z.read("verification.json"))
    assert check["folder"] == "project" and check["result"] == "ok"
    with zipfile.ZipFile(out) as z:
        everything = "".join(z.read(n).decode("utf-8") for n in z.namelist())
    assert "Smith" not in everything and "DJI_0001" not in everything
    assert not (tmp_path / "share" / (bundle.BUNDLE_NAME + ".part")).exists()


def test_a_project_without_a_manifest_has_nothing_to_share(tmp_path):
    with pytest.raises(FileNotFoundError):
        bundle.write_bundle(tmp_path, tmp_path / "x.zip", set())
