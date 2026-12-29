"""Offline check of a finished project folder: are the exported files still the ones its manifest recorded?

    python -m orchestrator.verify <project folder>

Reads `project_manifest.json` and compares each recorded output with the file in the folder by size and SHA-256.
Nothing is written. It needs no engine, no network and no running app.

Exit codes: 0 every recorded output is present and unchanged; 1 at least one is missing or modified;
2 the manifest is missing, damaged or from a newer posEye, so nothing can be said.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from orchestrator.jobs import export_files
from orchestrator.manifest import MANIFEST_FILE, ManifestError, file_sha256, read_project_manifest

SCHEMA = "poseye.manifest-verification"
SCHEMA_VERSION = 1
EXIT_OK, EXIT_CHANGED, EXIT_UNKNOWN = 0, 1, 2


def verify(work_dir: Path, *, include_names: bool = True) -> dict[str, Any]:
    """The verification as a dict. A manifest that cannot be read gives `manifest` with its problem and no outputs.

    With `include_names=False` the output file names are left out and each output is given its position in the
    manifest instead, so a shared check cannot reveal the names of the files.
    """
    base = {"schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "folder": work_dir.name}
    try:
        manifest = read_project_manifest(work_dir / MANIFEST_FILE)
    except ManifestError as exc:
        return {**base, "manifest": {"status": "unreadable", "problem": str(exc)}, "outputs": [], "result": "unknown"}
    if manifest is None:
        return {**base, "manifest": {"status": "missing", "problem": f"No {MANIFEST_FILE} in this folder."}, "outputs": [], "result": "unknown"}

    current = export_files(work_dir)
    outputs = []
    for position, recorded in enumerate(manifest.get("outputs") or []):
        name = recorded.get("name")
        # Without names, each output is labelled by its position in the manifest instead of its file name.
        label = {"name": name} if include_names else {"index": position}
        path = current.get(name)
        if path is None:
            outputs.append({**label, "status": "missing"})
            continue
        size = path.stat().st_size
        if size != recorded.get("bytes"):
            outputs.append({**label, "status": "modified", "reason": "size differs", "recordedBytes": recorded.get("bytes"), "bytes": size})
            continue
        digest = file_sha256(path)
        if digest != recorded.get("sha256"):
            outputs.append({**label, "status": "modified", "reason": "SHA-256 differs"})
        else:
            outputs.append({**label, "status": "ok"})

    if not outputs:
        result = "unknown"
    elif all(o["status"] == "ok" for o in outputs):
        result = "ok"
    else:
        result = "changed"
    return {**base, "manifest": {"status": "ok", "recordedBy": manifest.get("recordedBy")}, "outputs": outputs, "result": result}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m orchestrator.verify <project folder>", file=sys.stderr)
        return EXIT_UNKNOWN
    report = verify(Path(argv[0]))
    print(json.dumps(report, indent=2))
    return {"ok": EXIT_OK, "changed": EXIT_CHANGED}.get(report["result"], EXIT_UNKNOWN)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
