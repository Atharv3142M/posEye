"""Contract tests for the processing engine interface.

The same checks run against NodeODMEngine (over a mocked HTTP transport) and against an
in-memory fake engine. A future engine passes these by adding itself to ENGINES.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from orchestrator.engine import EngineCapabilities, NodeODMEngine, ProcessingEngine
from orchestrator.nodeodm import NodeODMClient, TaskInfo, TaskLost
from orchestrator.presets import preset_options

OK_UUID = "ok-task"
FAILED_UUID = "failed-task"
NEW_UUID = "new-task"


class _NodeODMTransport(httpx.BaseTransport):
    """Answers the NodeODM routes the adapter uses, with one completed, one failed and one unknown task."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        path = request.url.path
        if path.endswith("/info") and "/task/" not in path:
            return httpx.Response(200, json={"version": "3.6.2-test"})
        if path.endswith("/task/new/init"):
            return httpx.Response(200, json={"uuid": NEW_UUID})
        if "/task/new/upload/" in path or "/task/new/commit/" in path:
            return httpx.Response(200, json={"success": True})
        if path.endswith("/task/new"):
            return httpx.Response(200, json={"uuid": NEW_UUID})
        if path.endswith(f"/task/{OK_UUID}/info"):
            return httpx.Response(200, json={"status": {"code": 40}, "progress": 100})
        if path.endswith(f"/task/{FAILED_UUID}/info"):
            return httpx.Response(200, json={"status": {"code": 30, "errorMessage": "bad input"}, "progress": 10})
        if "/task/" in path and path.endswith("/info"):
            # NodeODM answers an unknown task with HTTP 200 and an error body.
            return httpx.Response(200, json={"error": "task not found"})
        if path.endswith(f"/task/{OK_UUID}/output"):
            return httpx.Response(200, json=["Matching pairs", "Exporting point cloud"])
        if path.endswith(f"/task/{OK_UUID}/download/all.zip"):
            return httpx.Response(200, content=b"PK\x03\x04contract")
        if path.endswith("/task/cancel"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)


class _FakeEngine:
    """Minimal in-memory engine that follows the same rules."""

    engine_id = "fake"

    def __init__(self) -> None:
        self.tasks: dict[str, int] = {OK_UUID: 40, FAILED_UUID: 30}
        self.submitted: list[str] = []

    def capabilities(self) -> EngineCapabilities:
        return EngineCapabilities(engine_id=self.engine_id)

    def health(self) -> dict[str, Any]:
        return {"version": "fake-1"}

    def submit(self, images_dir, options, *, zip_path=None, name="", extra_files=None) -> str:
        if not any(images_dir.iterdir()):
            raise ValueError("no inputs")
        self.submitted.append(NEW_UUID)
        self.tasks[NEW_UUID] = 40
        return NEW_UUID

    def status(self, task_id: str) -> TaskInfo:
        if task_id not in self.tasks:
            raise TaskLost(f"unknown task {task_id}")
        code = self.tasks[task_id]
        return TaskInfo(uuid=task_id, status_code=code, progress=100.0 if code == 40 else 10.0, message="", raw={})

    def output_lines(self, task_id: str, since: int = 0) -> list[str]:
        return ["line"][since:] if task_id in self.tasks else []

    def wait(self, task_id, *, poll_s=1.5, max_silence_s=300.0, progress=None, should_stop=None) -> TaskInfo:
        info = self.status(task_id)
        if info.failed:
            raise TaskLost("failed")
        return info

    def cancel(self, task_id: str) -> bool:
        return task_id in self.tasks

    def fetch_output(self, task_id: str, asset: str, dest: Path) -> Path:
        if self.tasks.get(task_id) != 40:
            raise TaskLost("no output")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"PK\x03\x04fake")
        return dest


@pytest.fixture
def nodeodm_engine(monkeypatch) -> ProcessingEngine:
    transport = _NodeODMTransport()
    real_client = httpx.Client

    def fake_client(*args, **kwargs):
        kwargs["transport"] = transport
        kwargs["base_url"] = "http://nodeodm.test"
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", fake_client)
    return NodeODMEngine(client=NodeODMClient("http://nodeodm.test"))


@pytest.fixture
def fake_engine() -> ProcessingEngine:
    return _FakeEngine()


ENGINES: dict[str, Callable[..., ProcessingEngine]] = {
    "nodeodm": "nodeodm_engine",
    "fake": "fake_engine",
}


@pytest.fixture(params=sorted(ENGINES))
def engine(request) -> ProcessingEngine:
    return request.getfixturevalue(ENGINES[request.param])


def test_engines_satisfy_protocol(nodeodm_engine, fake_engine):
    assert isinstance(nodeodm_engine, ProcessingEngine)
    assert isinstance(fake_engine, ProcessingEngine)


def test_capabilities_name_the_engine_and_outputs(engine):
    caps = engine.capabilities()
    assert caps.engine_id
    assert ".jpg" in caps.input_suffixes
    assert "all.zip" in caps.outputs


def test_health_returns_a_mapping(engine):
    assert isinstance(engine.health(), dict)


def test_submit_returns_a_task_id(engine, tmp_path: Path):
    images = tmp_path / "frames"
    images.mkdir()
    (images / "image_000001.jpg").write_bytes(b"\xff\xd8\xff")
    task_id = engine.submit(images, preset_options("low"), zip_path=tmp_path / "upload.zip", name="Site A")
    assert isinstance(task_id, str) and task_id


def test_completed_task_reports_completed(engine):
    task_id = OK_UUID
    info = engine.status(task_id)
    assert info.completed and not info.failed and not info.canceled


def test_failed_task_is_reported_as_failed(engine):
    info = engine.status(FAILED_UUID)
    assert info.failed and not info.completed


def test_unknown_task_raises_task_lost(engine):
    with pytest.raises(TaskLost):
        engine.status("does-not-exist")


def test_wait_returns_completed_info(engine):
    info = engine.wait(OK_UUID, poll_s=0)
    assert info.completed


def test_wait_on_failed_task_raises_task_lost(engine):
    with pytest.raises(TaskLost):
        engine.wait(FAILED_UUID, poll_s=0)


def test_output_lines_is_a_list(engine):
    lines = engine.output_lines(OK_UUID, since=0)
    assert isinstance(lines, list)


def test_fetch_output_writes_the_asset(engine, tmp_path: Path):
    dest = engine.fetch_output(OK_UUID, "all.zip", tmp_path / "out" / "all.zip")
    assert dest.is_file() and dest.stat().st_size > 0
    assert not (tmp_path / "out" / "all.zip.part").exists()


def test_cancel_returns_a_bool(engine):
    assert isinstance(engine.cancel(OK_UUID), bool)


def test_nodeodm_engine_delegates_submit_to_client(tmp_path: Path, monkeypatch):
    """The adapter passes arguments through unchanged, so existing behaviour holds."""
    seen: dict[str, Any] = {}

    class _Client:
        def create_task(self, images_dir, options, zip_path=None, name="", extra_files=None):
            seen.update(images_dir=images_dir, options=options, zip_path=zip_path, name=name, extra=extra_files)
            return "u-42"

    engine = NodeODMEngine(client=_Client())  # type: ignore[arg-type]
    options = preset_options("low")
    assert engine.submit(tmp_path, options, zip_path=tmp_path / "z.zip", name="n", extra_files=None) == "u-42"
    assert seen == {"images_dir": tmp_path, "options": options, "zip_path": tmp_path / "z.zip", "name": "n", "extra": None}
