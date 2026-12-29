"""One writer per projects folder.

The desktop app and posEye-cli both change project records in a folder. A job store that starts on
a folder reconciles any unfinished project as interrupted, so two writers on one folder would
corrupt each other's state. This module takes an exclusive lock on the folder, held by the
operating system: it is released when the holding process exits, including after a crash, so a
stale lock file never blocks a restart.

The lock file also records who holds it (name, process id, start time) for the error message. That
record is informational; the lock itself is the OS lock on the file.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import IO

LOCK_NAME = ".posEye.lock"
_OPEN_TRIES = 5
_INFO_OFFSET = 1024  # the lock is on byte 0; the holder record sits beyond it, readable while locked


class ProjectsFolderBusy(RuntimeError):
    """Another posEye process has this projects folder open for writing."""

    def __init__(self, folder: Path, holder: dict[str, object] | None):
        self.folder = folder
        self.holder = holder or {}
        who = str(self.holder.get("owner") or "another posEye process")
        pid = self.holder.get("pid")
        since = self.holder.get("startedAt")
        detail = f" (process {pid}, started {since})" if pid and since else ""
        super().__init__(
            f"The projects folder {folder} is in use by {who}{detail}. "
            "Close that program and try again."
        )


_HELD: set["ProjectsLock"] = set()  # keeps a lock alive even if the caller drops its reference


class ProjectsLock:
    """Holds the folder lock until ``release`` or process exit."""

    def __init__(self, folder: Path, fh: IO[bytes]):
        self.folder = folder
        self._fh: IO[bytes] | None = fh
        _HELD.add(self)

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            _unlock(self._fh)
        finally:
            self._fh.close()
            self._fh = None
            _HELD.discard(self)

    def __enter__(self) -> "ProjectsLock":
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def _lock(fh: IO[bytes]) -> bool:
    """Take an exclusive, non-blocking lock. Returns False if another holder has it."""
    if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
        import msvcrt

        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(fh: IO[bytes]) -> None:
    if sys.platform == "win32":  # pragma: no cover
        import msvcrt

        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def read_holder(folder: Path) -> dict[str, object] | None:
    """The holder record of a lock file, for messages. Never used to decide whether the lock is held."""
    try:
        with (folder / LOCK_NAME).open("rb") as fh:
            fh.seek(_INFO_OFFSET)
            raw = fh.read(4096).split(b"\0", 1)[0]
        data = json.loads(raw.decode("utf-8")) if raw else None
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def acquire(folder: Path, owner: str, wait_s: float = 0.0) -> ProjectsLock:
    """Lock a projects folder for writing. Raises ``ProjectsFolderBusy`` if another process still holds it
    after ``wait_s`` seconds. The wait covers a previous backend that is still exiting after a restart."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOCK_NAME
    deadline = time.monotonic() + wait_s
    while True:
        fh = _open_lock_file(path, "r+b" if path.exists() else "w+b")
        if _lock(fh):
            break
        fh.close()
        if time.monotonic() >= deadline:
            raise ProjectsFolderBusy(folder, read_holder(folder))
        time.sleep(0.2)
    record = json.dumps(
        {
            "owner": owner,
            "pid": os.getpid(),
            "startedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        }
    ).encode("utf-8")
    fh.seek(_INFO_OFFSET)
    fh.truncate()
    fh.write(record + b"\0")
    fh.flush()
    return ProjectsLock(folder, fh)


def _open_lock_file(path: Path, mode: str) -> IO[bytes]:
    """Open the lock file, retrying briefly. Windows can refuse an open for a moment right after another
    handle closes the file (for example while a virus scanner reads it), so one refusal is not a verdict."""
    for attempt in range(_OPEN_TRIES):
        try:
            return path.open(mode)
        except PermissionError:
            if attempt == _OPEN_TRIES - 1:
                raise
            time.sleep(0.05)
    raise AssertionError("unreachable")  # pragma: no cover


def is_held(folder: Path) -> bool:
    """Whether another process holds the folder lock now. Reads only: it never writes the holder record.
    If the file cannot be opened at all it is reported as held: the folder is in use by something we cannot see."""
    path = folder / LOCK_NAME
    if not path.exists():
        return False
    try:
        fh = _open_lock_file(path, "rb")
    except OSError:
        return True
    with fh:
        if not _lock(fh):
            return True
        _unlock(fh)
        return False
