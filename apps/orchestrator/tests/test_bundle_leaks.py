"""No private value survives a shared record unless its category was kept.

Every string in a full manifest is replaced by a recognisable marker that names its field. Whatever marker still shows
in the shared bundle is a leak, unless its field is on the short list of values that are not about a person or a site.
A field added to the manifest later and not added to bundle.py or to that list fails this test, so it cannot leak unnoticed.
"""
from __future__ import annotations

import copy
import json
import re
import zipfile
from pathlib import Path

import pytest

from orchestrator import bundle

# Strings that are not about the person, the site or the drone: versions, hashes, outcomes, stage names, ids.
SAFE_KEYS = {
    "schema", "recordedBy", "sha256", "digests", "stage", "errorCode", "preset", "engineVersion", "nodeVersion",
    "poseye", "python", "opencv", "ffmpeg", "outcome", "timeBase", "horizontalUnits", "scale", "verticalDatum",
    "projectId", "reproduces", "from", "telemetryParser", "frameFilter", "digest",
}

FULL_MANIFEST = {
    "schema": "poseye.project-manifest", "schemaVersion": 1, "recordedBy": "run", "projectId": "proj-id",
    "name": "Mr Smith farm", "reproduces": "earlier-id",
    "resumes": [{"at": "2026-12-01T10:30:00Z", "from": "engine", "poseye": "1.1.0"}],
    "inputs": {
        "video": {"fileName": "DJI_0007.MP4", "bytes": 1000, "sha256": "a" * 64, "creationTime": "2026-12-01T09:00:00Z",
                  "timeBase": "1/10240", "startS": 0.0, "frameCount": 300, "rotation": 90.0},
        "telemetry": {"fileName": "DJI_0007.SRT", "sha256": "b" * 64, "parser": "srt", "altitudeReference": "absolute",
                      "altitudeReferences": {"absolute": 3}, "firstPositionS": 0.5, "clockTimes": 3},
    },
    "groundControl": {"sha256": "c" * 64, "crsHeader": "EPSG:32632 Mr Smith UTM", "pointCount": 4},
    "checkpoints": {"sha256": "d" * 64, "crsHeader": "EPSG:32632 checkpoints", "pointCount": 3},
    "settings": {"preset": "balanced", "fps": 3.0, "blurThreshold": 40.0, "masks": False},
    "software": {"poseye": "1.1.0", "python": "3.13", "opencv": "5.1", "ffmpeg": "ffmpeg 6.1", "platform": "Windows-11-Mr-Smith-PC",
                 "telemetryParser": 3, "frameFilter": 2},
    "engine": {"name": "NodeODM farm", "engineVersion": "3.6.2", "nodeVersion": "3.6.2", "image": {"digests": ["odm@sha256:e"]},
               "requestedOptions": [{"name": "dem-resolution", "value": "medium"}], "acceptedOptions": [{"name": "radius", "value": "5"}]},
    "frames": {"counts": {"kept": 2}, "samples": [
        {"index": 1, "timeS": 0.5, "sharpness": 10.0, "outcome": "kept", "file": "DJI_0007_000001.jpg", "sha256": "e" * 64},
        {"index": 2, "timeS": 1.0, "sharpness": 11.0, "movement": 0.1, "outcome": "kept", "file": "DJI_0007_000002.jpg", "sha256": "f" * 64}]},
    "outputs": [{"name": "model.glb", "fileName": "Mr Smith farm.glb", "bytes": 9, "sha256": "1" * 64}],
    "result": {"georeferenced": True, "horizontalCrs": "+proj=utm +zone=32 Mr Smith", "horizontalUnits": "meters",
               "verticalDatum": "EGM96", "scale": "unreferenced", "vertices": 4, "checkpointError": {"rms3D": 0.2}},
    "status": {"stage": "ready", "errorCode": None, "error": "Could not read DJI_0007.SRT", "createdAt": "2026-12-01T09:05:00Z",
               "startedAt": "2026-12-01T09:06:00Z", "endedAt": "2026-12-01T11:00:00Z", "processingSeconds": 60.0,
               "stages": [{"stage": "ready", "at": "2026-12-01T11:00:00Z"}]},
    "captureCheck": {"checkVersion": 1, "warnings": 1, "reason": "Mr Smith's only flight"},
    "alignment": {"heightAgreement": {"status": "unknown", "reason": "Mr Smith cameras", "message": "Mr Smith"},
                  "controlPoints": None, "checkpoints": None},
}


def _mark(node, path=""):
    """Every string leaf becomes a marker that names its field, so a leak says which field it came from."""
    if isinstance(node, dict):
        return {k: _mark(v, f"{path}.{k}" if path else k) for k, v in node.items()}
    if isinstance(node, list):
        return [_mark(v, f"{path}[{i}]") for i, v in enumerate(node)]
    if isinstance(node, str):
        return f"PRIVATE:{path.rsplit('.', 1)[-1].split('[')[0]}"
    return node


def _strings(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(node, str):
        yield path, node


# Fields whose meaning is a processing setting or a status, at one exact place in the manifest.
SAFE_PATHS = {"engine.requestedOptions[].value", "engine.acceptedOptions[].value", "alignment.heightAgreement.status"}


def _leftover_markers(redacted):
    return [(path, value) for path, value in _strings(redacted) if value.startswith("PRIVATE:")]


def _is_safe(path: str) -> bool:
    return re.sub(r"\[\d+\]", "[]", path) in SAFE_PATHS or path.rsplit(".", 1)[-1].split("[")[0] in SAFE_KEYS


def test_every_private_field_is_removed_when_nothing_is_kept():
    marked = _mark(copy.deepcopy(FULL_MANIFEST))
    redacted, removed = bundle.redact(marked, set(bundle.CATEGORIES))
    leaks = [(p, v) for p, v in _leftover_markers(redacted) if not _is_safe(p)]
    assert leaks == [], f"These private fields survive the shared record: {leaks}"
    # Numbers and lists are not markers, so their keys are checked directly: no key of a removed category may remain.
    remaining_keys = _all_keys(redacted)
    every_category_key = set().union(*bundle._KEYS.values())
    assert not (remaining_keys & every_category_key), f"Keys of removed details remain: {remaining_keys & every_category_key}"
    assert {"inputs.video.fileName", "frames.samples[0].file", "frames.samples[0].timeS", "software.platform",
            "captureCheck.reason", "status.stages"} <= set(removed)


def test_each_category_keeps_its_fields_when_chosen():
    marked = _mark(copy.deepcopy(FULL_MANIFEST))
    present_in_manifest = _all_keys(marked)
    for category in bundle.CATEGORIES:
        redacted, _ = bundle.redact(marked, set(bundle.CATEGORIES) - {category})
        survivors = _all_keys(redacted) | {v.split(":", 1)[1] for _, v in _leftover_markers(redacted)}
        expected = bundle._KEYS[category] & present_in_manifest
        assert expected, f"The test manifest has no {category} field"
        assert expected <= survivors, f"Keeping {category} must keep {sorted(expected - survivors)}"


def _all_keys(node):
    found = set()
    if isinstance(node, dict):
        for k, v in node.items():
            found.add(k)
            found |= _all_keys(v)
    elif isinstance(node, list):
        for v in node:
            found |= _all_keys(v)
    return found


def test_the_zip_holds_no_private_value_by_default(tmp_path: Path):
    work = tmp_path / "Mr Smith farm"
    work.mkdir()
    (work / "project_manifest.json").write_text(json.dumps(FULL_MANIFEST), encoding="utf-8")
    bundle.write_bundle(work, tmp_path / "share.zip", set(bundle.CATEGORIES))
    with zipfile.ZipFile(tmp_path / "share.zip") as z:
        text = "".join(z.read(n).decode("utf-8") for n in z.namelist())
    for private in ("Mr Smith", "DJI_0007", "Windows-11", "EPSG:32632", "2026-12-01", "Could not read", "farm"):
        assert private not in text, private
