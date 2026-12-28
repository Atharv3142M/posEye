"""Machine-readable record of one benchmark run: what was run, from which code, on which input, and what it cost.

`provenance()` builds the fields that say how a result was made. `validate()` checks a record
against poseye.benchmark-run v1 and returns a list of problems (empty when valid).
reconstruct.py calls both before it writes result.json.
"""
import hashlib
import json
import subprocess
from pathlib import Path

SCHEMA = "poseye.benchmark-run"
VERSION = 1
OUTCOMES = {"ok", "engine-failed", "no-output"}
REQUIRED = {
    "schema": str, "schemaVersion": int, "command": list, "repoSha": str, "repoDirty": bool,
    "nodeodmImage": str, "videoName": str, "videoSha256": str, "videoBytes": int,
    "preset": str, "engineArgs": list, "engineExit": int, "extractSeconds": (int, float),
    "engineSeconds": (int, float), "workBytes": int, "outcome": str,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _git(args: list[str], cwd: Path) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def provenance(video: Path, argv: list[str], image: str, work: Path) -> dict:
    here = Path(__file__).resolve().parent
    sha = _git(["rev-parse", "HEAD"], here) or "unknown"
    dirty = bool(_git(["status", "--porcelain"], here) or "")
    return {
        "schema": SCHEMA, "schemaVersion": VERSION,
        "command": list(argv), "repoSha": sha, "repoDirty": dirty,
        "nodeodmImage": image,
        "videoName": video.name, "videoSha256": sha256_file(video), "videoBytes": video.stat().st_size,
        "workBytes": sum(p.stat().st_size for p in work.rglob("*") if p.is_file()),
    }


def outcome(engine_exit: int, has_output: bool) -> str:
    if engine_exit != 0:
        return "engine-failed"
    return "ok" if has_output else "no-output"


def validate(record: dict) -> list[str]:
    problems = []
    for key, kind in REQUIRED.items():
        if key not in record:
            problems.append(f"missing {key}")
        elif not isinstance(record[key], kind) or (kind is int and isinstance(record[key], bool)):
            problems.append(f"{key} has the wrong type")
    if problems:
        return problems
    if record["schema"] != SCHEMA or record["schemaVersion"] != VERSION:
        problems.append("not a poseye.benchmark-run v1 record")
    if record["outcome"] not in OUTCOMES:
        problems.append(f"outcome {record['outcome']!r} is not one of {sorted(OUTCOMES)}")
    if record["outcome"] == "ok" and record["engineExit"] != 0:
        problems.append("outcome ok with a non-zero engine exit")
    if len(record["videoSha256"]) != 64 or any(c not in "0123456789abcdef" for c in record["videoSha256"]):
        problems.append("videoSha256 is not 64 hex characters")
    if record["repoSha"] != "unknown" and (len(record["repoSha"]) != 40 or any(c not in "0123456789abcdef" for c in record["repoSha"])):
        problems.append("repoSha is not a 40-character commit SHA")
    if not record["nodeodmImage"].startswith("opendronemap/nodeodm@sha256:"):
        problems.append("nodeodmImage is not pinned by digest")
    for key in ("extractSeconds", "engineSeconds", "workBytes", "videoBytes"):
        if record[key] < 0:
            problems.append(f"{key} is negative")
    return problems


def dumps(record: dict) -> str:
    problems = validate(record)
    if problems:
        raise ValueError("invalid benchmark record: " + "; ".join(problems))
    return json.dumps(record, indent=1)
