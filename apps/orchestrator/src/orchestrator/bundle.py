"""A portable, redacted copy of a project's record: the manifest and the offline check, nothing else.

Four kinds of detail can identify a site or a person, and each is removed unless the person chooses to keep it:

- `names`: project name, file names (video, telemetry, frames and exports), and the notes and reasons the person wrote.
- `times`: when the project was made, started, finished and resumed, the video's creation time, and each frame's time in the video.
- `place`: the coordinate system (a UTM zone shows the region).
- `sensors`: the drone's altitude labels, the camera models the engine estimated, and this computer's operating system.

No images, no point clouds, no coordinates, no folder paths and no secrets are ever in the bundle. Hashes are kept,
so a reader can check files they already have without seeing the names.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Any

from orchestrator.verify import verify

CATEGORIES = ("names", "times", "place", "sensors")
# Keys in the manifest that carry each kind of detail. Matched by name wherever they appear.
_KEYS: dict[str, frozenset[str]] = {
    # `error` and `message` are text that can repeat a file name; `reason` and `description` are free text the person wrote.
    "names": frozenset({"name", "fileName", "file", "description", "reason", "error", "message"}),
    # `timeS` is a frame's time in the video.
    "times": frozenset({"creationTime", "createdAt", "startedAt", "endedAt", "at", "stages", "captureStart", "captureEnd", "timeS"}),
    "place": frozenset({"crsHeader", "horizontalCrs", "crsIdentified"}),
    # `platform` names the computer's operating system, which can carry its version and machine type.
    "sensors": frozenset({"altitudeReference", "altitudeReferences", "cameras", "models", "platform", "parser"}),
}
BUNDLE_NAME = "posEye-project-record.zip"
RECORD_PREFIX = "posEye-project-record-"


def new_record_path(shared_dir: Path) -> Path:
    """A file name no other export uses. A download can be streaming an older record, and Windows refuses to replace a file that is open."""
    return shared_dir / f"{RECORD_PREFIX}{uuid.uuid4().hex}.zip"


def clear_old_records(shared_dir: Path, keep: Path) -> None:
    """Delete earlier records except `keep`. A file a download still has open cannot be deleted on Windows; it is left for the next export."""
    for old in shared_dir.glob(f"{RECORD_PREFIX}*.zip"):
        if old == keep:
            continue
        try:
            old.unlink()
        except OSError:
            pass


def _strip(node: Any, keys: frozenset[str], path: str, removed: list[str]) -> Any:
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key in keys:
                removed.append(f"{path}.{key}" if path else key)
                continue
            out[key] = _strip(value, keys, f"{path}.{key}" if path else key, removed)
        return out
    if isinstance(node, list):
        return [_strip(v, keys, f"{path}[{i}]", removed) for i, v in enumerate(node)]
    return node


def redact(manifest: dict[str, Any], remove: set[str]) -> tuple[dict[str, Any], list[str]]:
    """The manifest without the chosen categories, and the paths that were removed. Unknown categories are refused."""
    unknown = remove - set(CATEGORIES)
    if unknown:
        raise ValueError(f"Unknown detail to remove: {', '.join(sorted(unknown))}")
    result = copy.deepcopy(manifest)
    removed: list[str] = []
    for category in sorted(remove):
        result = _strip(result, _KEYS[category], "", removed)
    return result, removed


def preview(manifest: dict[str, Any], remove: set[str]) -> dict[str, Any]:
    """What the bundle would hold for these choices, shown to the person before anything is written."""
    _, removed = redact(manifest, remove)
    return {"remove": sorted(remove), "removedPaths": removed, "kept": [c for c in CATEGORIES if c not in remove]}


_WRITE_LOCK = threading.Lock()


def write_bundle(work_dir: Path, out: Path, remove: set[str]) -> dict[str, Any]:
    """Write the zip to `out`. Its contents are the redacted manifest and the offline check, both as JSON."""
    manifest_path = work_dir / "project_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("This project has no manifest to share.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    redacted, removed = redact(manifest, remove)
    check = verify(work_dir, include_names="names" not in remove)
    check["folder"] = "project"  # the folder name can hold the user's name
    info = {"removedPaths": removed, "remove": sorted(remove), "schema": "poseye.project-record-bundle", "schemaVersion": 1}
    out.parent.mkdir(parents=True, exist_ok=True)
    # Builds in this process take turns. On Windows, replacing `out` while another build is replacing it
    # fails with "Access is denied"; the lock makes the replace one step at a time.
    with _WRITE_LOCK:
        # A unique temp name per call: two requests for the same record must not write or move each other's partial file.
        fd, tmp_name = tempfile.mkstemp(dir=out.parent, prefix=out.name + ".", suffix=".part")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as bundle:
                bundle.writestr("manifest.json", json.dumps(redacted, indent=2))
                bundle.writestr("verification.json", json.dumps(check, indent=2))
                bundle.writestr("bundle.json", json.dumps(info, indent=2))
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
    return info
