"""Frame overrides: a person leaves a kept frame out of the next run, with a reason. See Docs/FRAME_OVERRIDES.md.

The frame record written by the run never changes. An override is a separate entry in the manifest, keyed by the
sample's index. "exclude" takes a kept frame out of the next run. "include" puts a dropped frame back, taken again from
the source video at the frame's own time (pipeline/forced.py). Both need a reason.

The outputs of a run record which overrides they were made with (`overridesAtRun`). When the active overrides differ,
the outputs are out of date until the project is processed again.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

MAX_REASON = 300


class OverrideError(ValueError):
    """The request cannot be recorded; the text says why."""


def _samples(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return (manifest.get("frames") or {}).get("samples") or []


def _sample(manifest: dict[str, Any], index: int) -> dict[str, Any]:
    for sample in _samples(manifest):
        if sample.get("index") == index:
            return sample
    raise OverrideError(f"There is no frame {index} in this project.")


def overrides(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return list(manifest.get("overrides") or [])


ACTIONS = ("exclude", "include")


def set_override(manifest: dict[str, Any], index: int, reason: str, action: str = "exclude", now: datetime | None = None) -> list[dict[str, Any]]:
    """The overrides with frame `index` changed, replacing an earlier entry for it. Raises OverrideError."""
    if type(index) is not int:
        raise OverrideError("A frame is named by its number.")
    if action not in ACTIONS:
        raise OverrideError("The action must be exclude or include.")
    sample = _sample(manifest, index)
    is_kept = sample.get("outcome") == "kept"
    if action == "exclude" and not is_kept:
        raise OverrideError(f"Frame {index} was dropped by the frame filter, so there is nothing to leave out. Put it back instead.")
    if action == "include" and is_kept:
        raise OverrideError(f"Frame {index} is already kept.")
    if action == "include" and sample.get("timeS") is None:
        raise OverrideError(f"Frame {index} has no time in the video, so it cannot be taken again.")
    text = (reason or "").strip()
    if not text:
        raise OverrideError("Say why the frame is left out.")
    if len(text) > MAX_REASON:
        raise OverrideError(f"The reason is longer than {MAX_REASON} characters.")
    stamp = (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
    kept = [o for o in overrides(manifest) if o.get("index") != index]
    kept.append({"index": index, "action": action, "reason": text, "at": stamp})
    return sorted(kept, key=lambda o: o["index"])


def clear_override(manifest: dict[str, Any], index: int) -> list[dict[str, Any]]:
    """The overrides without frame `index`. Raises OverrideError when there is none for it."""
    remaining = [o for o in overrides(manifest) if o.get("index") != index]
    if len(remaining) == len(overrides(manifest)):
        raise OverrideError(f"Frame {index} is not left out.")
    return remaining


def excluded(manifest: dict[str, Any]) -> set[int]:
    return {o["index"] for o in overrides(manifest) if o.get("action") == "exclude"}


def included(manifest: dict[str, Any]) -> set[int]:
    return {o["index"] for o in overrides(manifest) if o.get("action") == "include"}


def engine_frames(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The samples that go into the next run: kept frames minus the excluded ones, plus the included ones. The record is untouched."""
    out, back = excluded(manifest), included(manifest)
    return [s for s in _samples(manifest) if (s.get("outcome") == "kept" and s.get("index") not in out) or s.get("index") in back]


def pending_changes(manifest: dict[str, Any]) -> int:
    """How many frames differ from the last run: each frame whose override was added, removed or changed since."""
    now = {o["index"]: o.get("action") for o in overrides(manifest)}
    made = {o["index"]: o.get("action") for o in (manifest.get("overridesAtRun") or [])}
    return sum(1 for i in set(now) | set(made) if now.get(i) != made.get(i))


def stale_outputs(manifest: dict[str, Any]) -> dict[str, Any] | None:
    """None when the outputs match the overrides they were made with; otherwise what differs."""
    now = {(o["index"], o.get("action")) for o in overrides(manifest)}
    made = {(o["index"], o.get("action")) for o in (manifest.get("overridesAtRun") or [])}
    if now == made:
        return None
    return {
        "reason": "Frames were changed after these outputs were made. Process the project again to update them.",
        "added": sorted({i for i, _ in now - made}), "removed": sorted({i for i, _ in made - now}),
    }
