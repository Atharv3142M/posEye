"""project_manifest.json: what a run used, chose and made, so it can be shared, compared and run again.

It names files but never folders, and holds no coordinates; Docs/PROJECT_MANIFEST.md describes every field.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from pipeline.errors import ExtractCanceledError

MANIFEST_FILE = "project_manifest.json"
SCHEMA = "poseye.project-manifest"
# Adding a field keeps the version. Raise it when a field changes meaning or goes away, and convert older files in
# read_project_manifest.
SCHEMA_VERSION = 1


class ManifestError(RuntimeError):
    """The file exists but this version must not use or replace it."""


def file_sha256(path: Path, should_stop: Callable[[], bool] | None = None) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            if should_stop and should_stop():
                raise ExtractCanceledError("Canceled while reading files")
            h.update(chunk)
    return h.hexdigest()


def fingerprint(path: Path, should_stop: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Name, size and hash. A file that cannot be read has no hash; the step that needs it reports why."""
    try:
        return {"fileName": path.name, "bytes": path.stat().st_size, "sha256": file_sha256(path, should_stop)}
    except OSError:
        return {"fileName": path.name, "bytes": None, "sha256": None}


def without_folders(text: str | None, *known: Path | None) -> str | None:
    """Replace the project's own paths and the profile folder, which holds the Windows user name."""
    if not text:
        return text
    for path in known:
        if path and path.name:
            text = re.sub(re.escape(str(path)), lambda _: path.name, text, flags=re.IGNORECASE)
            if str(path.parent) != path.parent.anchor and path.parent.name:
                text = re.sub(re.escape(str(path.parent)), "<folder>", text, flags=re.IGNORECASE)
    return re.sub(re.escape(str(Path.home())), "~", text, flags=re.IGNORECASE)


def frames_section(samples: list[dict[str, Any]], selection: dict[str, Any] | None = None) -> dict[str, Any]:
    """Each sampled frame and its outcome, the counts, and, when given, the thresholds and rules that decided them."""
    section: dict[str, Any] = {"counts": dict(Counter(s["outcome"] for s in samples)), "samples": samples}
    if selection:
        section["selection"] = selection
    return section


def read_project_manifest(path: Path) -> dict[str, Any] | None:
    """The manifest, or None when the project has none. Raises ManifestError rather than guess at a bad file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError as exc:
        raise ManifestError("The project manifest is damaged and was left unchanged.") from exc
    version = data.get("schemaVersion") if isinstance(data, dict) and data.get("schema") == SCHEMA else None
    if type(version) is not int or version < 1:
        raise ManifestError("The project manifest is damaged and was left unchanged.")
    if version > SCHEMA_VERSION:
        raise ManifestError("The project manifest was written by a newer version of posEye. Update posEye to use it.")
    return data


def write_project_manifest(path: Path, manifest: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _facts(m: dict[str, Any]) -> dict[str, dict[str, Any] | None]:
    """The parts of a manifest that decide a result, by group. None: never recorded."""
    inputs = {**(m.get("inputs") or {}), "groundControl": m.get("groundControl"), "checkpoints": m.get("checkpoints")}
    engine = m.get("engine")
    frames = [s.get("sha256") for s in (m.get("frames") or {}).get("samples") or [] if s.get("outcome") == "kept"]
    # all.zip carries the time it was packed, so it differs even when everything inside is the same.
    outputs = {o["name"]: o.get("sha256") for o in m.get("outputs") or [] if o["name"] != "all.zip"}
    if engine:
        accepted = engine.get("acceptedOptions")
        engine = {
            "version": engine.get("engineVersion"),
            "image": (engine.get("image") or {}).get("digests"),
            "requestedOptions": engine.get("requestedOptions"),
            "acceptedOptions": accepted and sorted(accepted, key=lambda o: str(o.get("name"))),
        }
    return {
        "inputs": {k: inputs[k].get("sha256") if inputs.get(k) else "none" for k in ("video", "telemetry", "groundControl", "checkpoints")},
        "settings": m.get("settings"),
        "software": m.get("software"),
        "engine": engine,
        "frames": {"kept": frames} if frames else None,
        "outputs": outputs or None,
    }


def trace(m: dict[str, Any]) -> dict[str, Any]:
    """Which inputs, kept frames, settings and engine made each output, by hash. It records what was used; it does not prove
    how the engine combined them."""
    facts = _facts(m)
    return {
        "inputs": facts["inputs"],
        "keptFrames": len(facts["frames"]["kept"]) if facts["frames"] else 0,
        "settings": facts["settings"],
        "engineVersion": (facts["engine"] or {}).get("version"),
        "engineImage": (facts["engine"] or {}).get("image"),
        "outputs": facts["outputs"] or {},
    }


def compare(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Per group: True when the same, False when different, None when one side never recorded it."""
    left, right = _facts(a), _facts(b)
    same: dict[str, bool | None] = {}
    differences = []
    for group, x in left.items():
        y = right[group]
        if x is None or y is None:
            same[group] = None
            continue
        same[group] = True
        for key in dict.fromkeys([*x, *y]):
            va, vb = x.get(key), y.get(key)
            if va == vb:
                continue
            # A missing output is a difference; any other missing value was only not recorded.
            if (va is None or vb is None) and group != "outputs":
                same[group] = None if same[group] else same[group]
                continue
            same[group] = False
            if group == "frames":
                va, vb = len(va), len(vb)
            differences.append({"field": f"{group}.{key}", "a": va, "b": vb})
    return {"a": a.get("projectId"), "b": b.get("projectId"), "same": same, "differences": differences}
