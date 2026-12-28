"""Processing engine contract.

posEye hands a folder of stills (and optional GCP list) to a processing engine, waits for it,
and downloads the result. Today the only engine is NodeODM (OpenDroneMap). This module names
the operations posEye needs from any engine, so that engine selection can be separated from the
project schema and so that a second engine can be tested against the same contract.

Adding an engine means implementing ``ProcessingEngine`` and passing ``run_contract`` tests
(tests/test_engine_contract.py). Nothing in the job pipeline depends on NodeODM specifics beyond
the names below.

This module does not change behaviour: ``NodeODMEngine`` delegates every call to the existing
``NodeODMClient``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from orchestrator.nodeodm import NodeODMClient, ProgressCb, TaskInfo

IMAGE_SUFFIXES: frozenset[str] = frozenset({".jpg", ".jpeg", ".tif", ".tiff", ".png"})


@dataclass(frozen=True)
class EngineCapabilities:
    """What an engine can do. Checked by callers before they rely on an option or output."""

    engine_id: str
    input_suffixes: frozenset[str] = IMAGE_SUFFIXES
    accepts_gcp_file: bool = True
    supports_cancel: bool = True
    outputs: tuple[str, ...] = ("all.zip",)


@runtime_checkable
class ProcessingEngine(Protocol):
    """Operations posEye needs from a processing engine.

    Errors: ``NodeODMError`` for refusals and transport failures, ``TaskLost`` when the engine
    no longer knows the task or it ended without outputs. A caller must treat HTTP 200 alone
    as success and wait for ``TaskInfo.completed``.
    """

    def capabilities(self) -> EngineCapabilities: ...

    def health(self) -> dict[str, Any]:
        """Engine version and status. Raises if the engine cannot be reached."""
        ...

    def submit(
        self,
        images_dir: Path,
        options: list[dict[str, str]],
        *,
        zip_path: Path | None = None,
        name: str = "",
        extra_files: list[Path] | None = None,
    ) -> str:
        """Upload inputs and start a task. Returns the engine's task id."""
        ...

    def status(self, task_id: str) -> TaskInfo:
        """Current state. Raises ``TaskLost`` if the engine does not know the task."""
        ...

    def output_lines(self, task_id: str, since: int = 0) -> list[str]:
        """Console lines from ``since`` on. Returns an empty list when none are available."""
        ...

    def wait(
        self,
        task_id: str,
        *,
        poll_s: float = 1.5,
        max_silence_s: float = 300.0,
        progress: ProgressCb | None = None,
        should_stop: Any = None,
    ) -> TaskInfo:
        """Block until the task completes. Raises ``TaskLost`` on failure or cancellation."""
        ...

    def cancel(self, task_id: str) -> bool:
        """Ask the engine to stop the task. Returns True when the engine accepted the request."""
        ...

    def fetch_output(self, task_id: str, asset: str, dest: Path) -> Path:
        """Download one output asset to ``dest`` atomically."""
        ...


@dataclass
class NodeODMEngine:
    """NodeODM (OpenDroneMap) behind the engine contract. Delegates to ``NodeODMClient``."""

    client: NodeODMClient = field(default_factory=NodeODMClient)
    engine_id: str = "nodeodm"

    @classmethod
    def for_url(cls, url: str | None = None, timeout: float = 30.0) -> "NodeODMEngine":
        return cls(client=NodeODMClient(url, timeout=timeout))

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(engine_id=self.engine_id)

    def health(self) -> dict[str, Any]:
        return self.client.info()

    def submit(
        self,
        images_dir: Path,
        options: list[dict[str, str]],
        *,
        zip_path: Path | None = None,
        name: str = "",
        extra_files: list[Path] | None = None,
    ) -> str:
        return self.client.create_task(
            images_dir, options, zip_path=zip_path, name=name, extra_files=extra_files
        )

    def status(self, task_id: str) -> TaskInfo:
        return self.client.task_info(task_id)

    def output_lines(self, task_id: str, since: int = 0) -> list[str]:
        return self.client.task_output(task_id, line=since)

    def wait(
        self,
        task_id: str,
        *,
        poll_s: float = 1.5,
        max_silence_s: float = 300.0,
        progress: ProgressCb | None = None,
        should_stop: Any = None,
    ) -> TaskInfo:
        return self.client.wait(
            task_id,
            poll_s=poll_s,
            max_silence_s=max_silence_s,
            progress=progress,
            should_stop=should_stop,
        )

    def cancel(self, task_id: str) -> bool:
        return self.client.cancel_task(task_id)

    def fetch_output(self, task_id: str, asset: str, dest: Path) -> Path:
        return self.client.download_asset(task_id, asset, dest)


def engine_for_url(url: str | None = None, timeout: float = 30.0) -> ProcessingEngine:
    """The engine a job or health check talks to. NodeODM is the only engine today."""
    return NodeODMEngine.for_url(url, timeout=timeout)
