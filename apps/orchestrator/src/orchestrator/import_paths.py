"""Which files the API may read when a client names them.

A client can send any path. This module decides whether the orchestrator may
open it. A path is allowed when it is:

1. granted: the user picked it in the app's file dialog or dropped it on the window
   (POST /import-grants), for this run of the orchestrator only;
2. under a configured project root (DT_PROJECT_ROOTS, separated with os.pathsep);
3. already recorded by a job the orchestrator knows about (so resume, reproduce and
   relinked sources keep working after a restart).

This is not a sandbox. A client holding the API token can grant any existing file.
The gate stops clients that name files outside what the user chose or the project
folders, and it makes such requests visible as 403 responses.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Iterable


class ImportNotAllowed(PermissionError):
    pass


def _key(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def project_roots() -> list[Path]:
    raw = os.environ.get("DT_PROJECT_ROOTS", "")
    return [Path(p).expanduser() for p in raw.split(os.pathsep) if p.strip()]


class ImportRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._granted: dict[str, Path] = {}

    def grant(self, raw: str) -> Path:
        path = Path(raw).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Not a file: {raw}")
        resolved = path.resolve()
        with self._lock:
            self._granted[_key(resolved)] = resolved
        return resolved

    def clear(self) -> None:
        with self._lock:
            self._granted.clear()

    def check(self, raw: str | None, known: Iterable[Path] = ()) -> Path:
        """Return the resolved path if the API may read it, otherwise raise ImportNotAllowed."""
        if not raw:
            raise ImportNotAllowed("No path given")
        path = Path(raw).expanduser()
        resolved = path.resolve()
        key = _key(resolved)
        with self._lock:
            if key in self._granted:
                return resolved
        for root in project_roots():
            try:
                resolved.relative_to(root.resolve())
                return resolved
            except ValueError:
                pass
        for item in known:
            if item is not None and _key(Path(item)) == key:
                return resolved
        raise ImportNotAllowed(
            f"{raw} was not chosen in the app. Pick it with the file dialog, or add its folder to the project roots."
        )


REGISTRY = ImportRegistry()
