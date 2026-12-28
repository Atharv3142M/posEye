"""Offline verification: a finished project's files are checked against what its manifest recorded."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from orchestrator import verify
from orchestrator.manifest import MANIFEST_FILE, SCHEMA, fingerprint


@pytest.fixture
def project(tmp_path: Path) -> Path:
    work = tmp_path / "project"
    work.mkdir()
    (work / "model.glb").write_bytes(b"glTF-bytes-of-the-model")
    (work / "all.zip").write_bytes(b"zip-of-the-engine-output")
    outputs = [{"name": name, **fingerprint(work / name)} for name in ("model.glb", "all.zip")]
    manifest = {"schema": SCHEMA, "schemaVersion": 1, "recordedBy": "run", "outputs": outputs}
    (work / MANIFEST_FILE).write_text(json.dumps(manifest), encoding="utf-8")
    return work


def _by_name(report: dict) -> dict:
    return {o["name"]: o["status"] for o in report["outputs"]}


def test_unchanged_outputs_verify_ok(project):
    report = verify.verify(project)
    assert report["result"] == "ok"
    assert _by_name(report) == {"model.glb": "ok", "all.zip": "ok"}


def test_a_change_of_the_same_size_is_found_by_its_hash(project):
    (project / "model.glb").write_bytes(b"glTF-bytes-of-the-modeX")  # same length, different content
    report = verify.verify(project)
    assert report["result"] == "changed"
    (entry,) = [o for o in report["outputs"] if o["name"] == "model.glb"]
    assert entry["status"] == "modified" and entry["reason"] == "SHA-256 differs"


def test_a_change_of_size_is_reported_with_both_sizes(project):
    (project / "all.zip").write_bytes(b"short")
    (entry,) = [o for o in verify.verify(project)["outputs"] if o["name"] == "all.zip"]
    assert entry["status"] == "modified" and entry["reason"] == "size differs"
    assert entry["bytes"] == 5 and entry["recordedBytes"] == len(b"zip-of-the-engine-output")


def test_a_deleted_output_is_missing_and_the_others_are_still_checked(project):
    (project / "model.glb").unlink()
    report = verify.verify(project)
    assert _by_name(report) == {"model.glb": "missing", "all.zip": "ok"}
    assert report["result"] == "changed"


def test_no_manifest_means_nothing_can_be_said(tmp_path):
    report = verify.verify(tmp_path)
    assert report["manifest"]["status"] == "missing"
    assert report["result"] == "unknown"


def test_a_damaged_manifest_is_reported_and_not_replaced(project):
    path = project / MANIFEST_FILE
    path.write_text("{not json", encoding="utf-8")
    report = verify.verify(project)
    assert report["manifest"]["status"] == "unreadable"
    assert report["result"] == "unknown"
    assert path.read_text(encoding="utf-8") == "{not json"


def test_a_manifest_from_a_newer_version_is_refused(project):
    path = project / MANIFEST_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schemaVersion"] = 99
    path.write_text(json.dumps(data), encoding="utf-8")
    assert verify.verify(project)["manifest"]["status"] == "unreadable"


def test_the_command_exit_codes_follow_the_result(project, capsys):
    assert verify.main([str(project)]) == verify.EXIT_OK
    assert json.loads(capsys.readouterr().out)["result"] == "ok"
    (project / "all.zip").unlink()
    assert verify.main([str(project)]) == verify.EXIT_CHANGED
    assert json.loads(capsys.readouterr().out)["result"] == "changed"


def test_the_command_reports_unknown_when_there_is_no_manifest(tmp_path):
    assert verify.main([str(tmp_path)]) == verify.EXIT_UNKNOWN


def test_the_command_refuses_a_missing_argument(capsys):
    assert verify.main([]) == verify.EXIT_UNKNOWN
    assert "usage" in capsys.readouterr().err
