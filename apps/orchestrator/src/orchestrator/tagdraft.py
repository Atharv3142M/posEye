"""The unfinished marks of the frame tagger, kept in the project folder so that closing posEye does not lose them."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

DRAFT_FILE = "tag_draft.json"
SCHEMA, SCHEMA_VERSION = "poseye.tag-draft", 1


class DraftPoint(BaseModel):
    key: str
    id: str
    # As typed, so that a half-entered number is kept too.
    x: str
    y: str
    z: str
    role: Literal["control", "checkpoint"] = "control"


class DraftMark(BaseModel):
    pointKey: str
    frame: str
    px: float = Field(allow_inf_nan=False)
    py: float = Field(allow_inf_nan=False)


class Draft(BaseModel):
    crsHeader: str = ""
    points: list[DraftPoint] = Field(default=[], max_length=1000)
    observations: list[DraftMark] = Field(default=[], max_length=100_000)
    nextKey: int = 1


def save(folder: Path, draft: Draft) -> None:
    folder.mkdir(exist_ok=True)
    tmp = folder / (DRAFT_FILE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"schema": SCHEMA, "schemaVersion": SCHEMA_VERSION, "savedAt": datetime.now(timezone.utc).isoformat(), **draft.model_dump()}, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, folder / DRAFT_FILE)


def load(folder: Path) -> tuple[Draft | None, str | None]:
    """The saved draft, and a note for the user when a file was there that cannot be used. That file is set aside, never overwritten."""
    path = folder / DRAFT_FILE
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        if data["schema"] != SCHEMA or data["schemaVersion"] != SCHEMA_VERSION:
            raise ValueError("not a draft of this version")
        return Draft.model_validate(data), None
    except FileNotFoundError:
        return None, None
    except (ValueError, KeyError, TypeError, ValidationError):
        aside = folder / f"tag_draft.unreadable-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
        os.replace(path, aside)
        return None, f"The saved marks could not be read, so the tagger starts empty. The file was kept as {aside.name} in the project folder."
