"""Staged-frame manifest and gcp_list.txt validation for the ODM 3.6.2 GCP contract.

Contract (verified against NodeODM v3.6.2 / ODM v3.6.2 sources; see Docs/BASELINE_AUDIT_v0.1.9.md §3):
- NodeODM moves any uploaded *.txt other than geo.txt / image_groups.txt into the task's gcp/
  folder and passes the first one as --gcp (libs/taskNew.js, libs/Task.js).
- ODM opendm/gcp.py: BOM stripped, lines stripped, blank and '#' lines skipped. Line 1 is the SRS
  header, parsed by opendm/location.py parse_srs_header: "EPSG:<code>", "WGS84 UTM <zone><N|S>"
  or a proj string containing "+proj". Each following line is
  `geo_x geo_y geo_z im_x im_y image_name [extras...]`, one pixel observation per line.
- ODM groups observations into points by their exact geo coordinates, matches image_name
  case-sensitively against the photos, and treats every line as control: there is no checkpoint role.
  Checkpoints therefore go into a second file of the same format that the engine never gets (see checkpoints.py).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from orchestrator.manifest import file_sha256 as _sha256

MANIFEST_NAME = "frames_manifest.json"
GCP_FILE_NAME = "gcp_list.txt"  # Not geo.txt / image_groups.txt, so NodeODM treats it as the GCP file.
CHECK_FILE_NAME = "checkpoints.txt"  # Stays on this computer.
MAX_GCP_BYTES = 1024 * 1024
ENGINE = "ODM 3.6.2 (NodeODM 3.6.2)"
UPLOAD_SUFFIXES = {".jpg", ".jpeg", ".tif", ".tiff", ".png"}  # Same filter as NodeODMClient.create_task.

_UTM_HEADER = re.compile(r"^WGS84 UTM (\d{1,2})([NSns])$")
_EPSG_HEADER = re.compile(r"^epsg:(\d+)$", re.IGNORECASE)


def _upload_files(frames_dir: Path) -> list[Path]:
    return sorted(p for p in frames_dir.iterdir() if p.is_file() and p.suffix.lower() in UPLOAD_SUFFIXES)


def write_frame_manifest(frames_dir: Path, manifest_path: Path) -> dict[str, Any]:
    """Record every file that will be uploaded, with hashes and pixel sizes, so a resume can prove nothing changed."""
    files = []
    for p in _upload_files(frames_dir):
        with Image.open(p) as im:
            width, height = im.size
        files.append({
            "name": p.name,
            # ODM treats <image>_mask.<ext> as a mask, not a photo, so GCP lines may not reference it.
            "role": "mask" if p.stem.endswith("_mask") else "frame",
            "bytes": p.stat().st_size,
            "sha256": _sha256(p),
            "width": width,
            "height": height,
        })
    manifest = {"version": 1, "createdAt": datetime.now(timezone.utc).isoformat(), "files": files}
    tmp = manifest_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tmp.replace(manifest_path)
    return manifest


_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def _record_error(idx: int, f: Any) -> str | None:
    if not isinstance(f, dict):
        return f"record {idx} is not an object"
    name = f.get("name")
    if not isinstance(name, str) or not name or name != Path(name).name or name in {".", ".."} or "\\" in name:
        return f"record {idx} has an invalid file name"
    if Path(name).suffix.lower() not in UPLOAD_SUFFIXES:
        return f"record {idx} ({name}) is not an image file"
    if f.get("role") not in {"frame", "mask"}:
        return f"record {idx} ({name}) has an unknown role"
    for key in ("bytes", "width", "height"):
        v = f.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or v < (0 if key == "bytes" else 1):
            return f"record {idx} ({name}) has an invalid '{key}'"
    if not isinstance(f.get("sha256"), str) or not _SHA256_HEX.match(f["sha256"]):
        return f"record {idx} ({name}) has an invalid sha256"
    return None


def read_manifest(manifest_path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Load and validate every manifest record before any field is used. Returns (manifest, None) or (None, reason)."""
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, "the staged frame manifest is missing"
    except OSError as exc:
        return None, f"the staged frame manifest could not be read ({exc})"
    except ValueError:
        return None, "the staged frame manifest is not valid JSON"
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list) or not files:
        return None, "the staged frame manifest has no file records"
    names: set[str] = set()
    for idx, f in enumerate(files):
        err = _record_error(idx, f)
        if err:
            return None, f"the staged frame manifest is malformed: {err}"
        if f["name"] in names:
            return None, f"the staged frame manifest lists {f['name']} twice"
        names.add(f["name"])
    if not any(f["role"] == "frame" for f in files):
        return None, "the staged frame manifest lists no frames"
    return data, None


def load_manifest(manifest_path: Path) -> dict[str, Any] | None:
    return read_manifest(manifest_path)[0]


def verify_frames(frames_dir: Path, manifest: dict[str, Any], *, hashes: bool = True) -> list[str]:
    """Errors if the staged frames on disk differ from the manifest in any way, or cannot be read."""
    if not frames_dir.is_dir():
        return [f"Staged frames folder is missing: {frames_dir}"]
    expected = {f["name"]: f for f in manifest["files"]}
    try:
        on_disk = {p.name: p for p in _upload_files(frames_dir)}
    except OSError as exc:
        return [f"Cannot list staged frames: {exc}"]
    errors = [f"Staged file missing: {n}" for n in sorted(expected.keys() - on_disk.keys())]
    errors += [f"Unexpected file added to staged frames: {n}" for n in sorted(on_disk.keys() - expected.keys())]
    for name in sorted(expected.keys() & on_disk.keys()):
        p, f = on_disk[name], expected[name]
        try:
            changed = p.stat().st_size != f["bytes"] or (hashes and _sha256(p) != f["sha256"])
        except OSError as exc:
            errors.append(f"Cannot read staged file {name}: {exc}")
            continue
        if changed:
            errors.append(f"Staged file changed since extraction: {name}")
    return errors


def _parse_header(header: str) -> str | None:
    """Mirror of ODM parse_srs_header's accepted forms; returns a kind or None."""
    if _UTM_HEADER.match(header):
        return "wgs84_utm"
    if "+proj" in header:
        return "proj"
    if _EPSG_HEADER.match(header):
        return "epsg"
    return None


@dataclass
class GcpValidation:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    points: list[dict[str, Any]] = field(default_factory=list)  # {name, xyz, marks: [(image, px, py)]}

    @property
    def ok(self) -> bool:
        return not self.errors


def validate_gcp_file(path: Path, manifest: dict[str, Any], role: str = "control") -> GcpValidation:
    """Validate a file of surveyed points against the pinned engine contract and the exact staged frames.

    role: "control" for the file the engine aligns the model to, "checkpoint" for the one it never gets.
    """
    v = GcpValidation()
    control = role == "control"
    what = "GCP file" if control else "Checkpoint file"
    if path.suffix.lower() != ".txt":
        v.errors.append(f"{what} must be a .txt file.")
        return v
    if not path.is_file():
        v.errors.append(f"{what} not found: {path}")
        return v
    raw = path.read_bytes()
    if len(raw) > MAX_GCP_BYTES:
        v.errors.append(f"{what} is larger than {MAX_GCP_BYTES // 1024} KiB.")
        return v
    try:
        text = raw.decode("utf-8").replace("\ufeff", "")
    except UnicodeDecodeError:
        v.errors.append(f"{what} is not valid UTF-8 text.")
        return v

    lines = [ln.strip() for ln in text.strip().split("\n")]
    if not lines or not lines[0]:
        v.errors.append(f"{what} is empty.")
        return v
    header = lines[0]
    header_kind = _parse_header(header)
    if header_kind is None:
        v.errors.append(
            f"Line 1: unsupported coordinate system header '{header}'. "
            "Use EPSG:<code>, WGS84 UTM <zone><N|S>, or a +proj string."
        )

    frames = {f["name"]: f for f in manifest["files"] if f.get("role") == "frame"}
    masks = {f["name"] for f in manifest["files"] if f.get("role") == "mask"}
    points: dict[tuple[float, float, float], dict[str, Any]] = {}
    seen_obs: set[tuple[tuple[float, float, float], str]] = set()
    observations = 0

    for lineno, line in enumerate(lines[1:], start=2):
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 6:
            v.errors.append(f"Line {lineno}: needs 'geo_x geo_y geo_z im_x im_y image_name [name]'.")
            continue
        try:
            x, y, z, px, py = (float(t) for t in parts[:5])
        except ValueError:
            v.errors.append(f"Line {lineno}: coordinates and pixel positions must be numbers.")
            continue
        if not all(math.isfinite(n) for n in (x, y, z, px, py)):
            v.errors.append(f"Line {lineno}: coordinates must be finite numbers.")
            continue
        image = parts[5]
        frame = frames.get(image)
        if frame is None:
            if image in masks:
                v.errors.append(f"Line {lineno}: '{image}' is a mask, not a frame.")
            else:
                v.errors.append(f"Line {lineno}: image '{image}' is not one of this job's staged frames (names are case-sensitive).")
            continue
        if not (0 <= px <= frame["width"] and 0 <= py <= frame["height"]):
            v.errors.append(
                f"Line {lineno}: pixel ({px:g}, {py:g}) is outside {image} ({frame['width']}x{frame['height']})."
            )
            continue
        key = (x, y, z)
        name = parts[6] if len(parts) > 6 else None
        if name and len(name) > 64:  # the in-app tagger's limit; a longer name is not a usable label
            v.errors.append(f"Line {lineno}: point name is longer than 64 characters.")
            continue
        point = points.setdefault(key, {"name": name, "xyz": key, "images": set(), "marks": []})
        if name and point["name"] and name != point["name"]:
            v.errors.append(f"Line {lineno}: point named '{name}' has the same coordinates as '{point['name']}'.")
            continue
        point["name"] = point["name"] or name
        if (key, image) in seen_obs:
            v.warnings.append(f"Line {lineno}: duplicate observation of the same point in {image}.")
        seen_obs.add((key, image))
        point["images"].add(image)
        point["marks"].append((image, px, py))
        observations += 1

    names: dict[str, int] = {}
    for p in points.values():
        if p["name"]:
            names[p["name"]] = names.get(p["name"], 0) + 1
    for n, count in names.items():
        if count > 1:
            v.errors.append(f"Point name '{n}' is used with {count} different coordinates.")

    if observations == 0 and not v.errors:
        v.errors.append(f"{what} has no observation lines.")
    for p in points.values():
        label = p["name"] or "unnamed point"
        if not control and len(p["images"]) < 2:
            v.warnings.append(f"{label}: marked in one frame only, so it cannot be measured. Mark it in at least 2 frames, better 3 or more.")
        elif control and len(p["images"]) < 3:
            v.warnings.append(f"{label}: tagged in {len(p['images'])} image(s); the engine recommends at least 3.")
    if control and 0 < len(points) < 3:
        v.warnings.append(f"Only {len(points)} distinct GCP(s); the engine recommends at least 3 (5 for best results).")

    v.summary = {
        "fileName": GCP_FILE_NAME if control else CHECK_FILE_NAME,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "crsHeader": header,
        "crsHeaderKind": header_kind,
        "pointCount": len(points),
        "observationCount": observations,
        "framesReferenced": len({img for p in points.values() for img in p["images"]}),
        "pointRole": role,
        "engine": ENGINE,
        "disclosure": (
            "Every point in this file is used as control to align the model. "
            "Checkpoints belong in a separate file, which the engine never gets."
        ) if control else "These points are kept from the engine and compared with the finished reconstruction.",
    }
    v.points = [{"name": p["name"], "xyz": p["xyz"], "marks": p["marks"]} for p in points.values()]
    return v


_POINT_ID = re.compile(r"^\S{1,64}$")


def build_gcp_text(crs_header: str, points: list[dict[str, Any]], observations: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Write in-app tags as an ODM 3.6.2 gcp_list.txt. Returns (text, errors); the P1b validator still checks the result.

    points: {id, x, y, z}; observations: {pointId, frame, px, py} in original image pixels with the exact manifest name.
    """
    errors: list[str] = []
    header = crs_header.strip()
    if not header or "\n" in header or "\r" in header:
        errors.append("Enter one coordinate system header line.")
    by_id: dict[str, dict[str, Any]] = {}
    for p in points:
        pid = str(p.get("id", ""))
        if not _POINT_ID.match(pid):
            errors.append(f"Point ID '{pid}' must be 1-64 characters with no spaces.")
        elif pid in by_id:
            errors.append(f"Point ID '{pid}' is used twice.")
        else:
            by_id[pid] = p
    lines = [header]
    seen: set[tuple[str, str]] = set()
    for o in observations:
        pid, frame = str(o.get("pointId", "")), str(o.get("frame", ""))
        p = by_id.get(pid)
        if p is None:
            errors.append(f"Observation in {frame} refers to unknown point '{pid}'.")
            continue
        if (pid, frame) in seen:
            errors.append(f"{pid} is marked twice in {frame}; keep one observation per frame.")
            continue
        seen.add((pid, frame))
        # repr() keeps full float precision; ODM parses every field with float().
        lines.append(" ".join(repr(float(v)) for v in (p["x"], p["y"], p["z"], o["px"], o["py"])) + f" {frame} {pid}")
    return "\n".join(lines) + "\n", errors
