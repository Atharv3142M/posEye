"""Frame overrides: a person leaves a kept frame out of the next run, with a reason. See Docs/FRAME_OVERRIDES.md.

The frame record written by the run never changes. An override is a separate entry in the manifest, keyed by the
sample's index, and it only ever removes a kept frame. Adding a dropped frame back would need its picture, which
extraction deletes, so that is refused until raw frames are kept.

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


def set_override(manifest: dict[str, Any], index: int, reason: str, now: datetime | None = None) -> list[dict[str, Any]]:
    """The overrides with frame `index` left out, replacing an earlier entry for it. Raises OverrideError."""
    if type(index) is not int:
        raise OverrideError("A frame is named by its number.")
    sample = _sample(manifest, index)
    if sample.get("outcome") != "kept":
        raise OverrideError(f"Frame {index} was dropped by the frame filter, and its picture is not kept, so it cannot be left out.")
    text = (reason or "").strip()
    if not text:
        raise OverrideError("Say why the frame is left out.")
    if len(text) > MAX_REASON:
        raise OverrideError(f"The reason is longer than {MAX_REASON} characters.")
    stamp = (now or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
    kept = [o for o in overrides(manifest) if o.get("index") != index]
    kept.append({"index": index, "action": "exclude", "reason": text, "at": stamp})
    return sorted(kept, key=lambda o: o["index"])


def clear_override(manifest: dict[str, Any], index: int) -> list[dict[str, Any]]:
    """The overrides without frame `index`. Raises OverrideError when there is none for it."""
    remaining = [o for o in overrides(manifest) if o.get("index") != index]
    if len(remaining) == len(overrides(manifest)):
        raise OverrideError(f"Frame {index} is not left out.")
    return remaining


def excluded(manifest: dict[str, Any]) -> set[int]:
    return {o["index"] for o in overrides(manifest) if o.get("action") == "exclude"}


def engine_frames(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The kept samples that go into the next run, with the frames left out taken away. The record itself is untouched."""
    out = excluded(manifest)
    return [s for s in _samples(manifest) if s.get("outcome") == "kept" and s.get("index") not in out]


def stale_outputs(manifest: dict[str, Any]) -> dict[str, Any] | None:
    """None when the outputs match the overrides they were made with; otherwise what differs."""
    now = {o["index"] for o in overrides(manifest) if o.get("action") == "exclude"}
    made = {o["index"] for o in (manifest.get("overridesAtRun") or []) if o.get("action") == "exclude"}
    if now == made:
        return None
    return {
        "reason": "Frames were left out after these outputs were made. Process the project again to update them.",
        "added": sorted(now - made), "removed": sorted(made - now),
    }
