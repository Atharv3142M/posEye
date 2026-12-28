"""Only files the user chose, files in project roots and files of known jobs may be read."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrator.import_paths import REGISTRY, ImportNotAllowed, ImportRegistry
from orchestrator.main import app


@pytest.fixture
def no_roots(monkeypatch):
    monkeypatch.setenv("DT_PROJECT_ROOTS", "")


def _video(folder: Path, name: str = "clip.mp4") -> Path:
    path = folder / name
    path.write_bytes(b"not really a video")
    return path


def test_unknown_file_is_rejected(tmp_path, no_roots):
    registry = ImportRegistry()
    with pytest.raises(ImportNotAllowed):
        registry.check(str(_video(tmp_path)))


def test_granted_file_is_allowed(tmp_path, no_roots):
    registry = ImportRegistry()
    video = _video(tmp_path)
    registry.grant(str(video))
    assert registry.check(str(video)) == video.resolve()


def test_grant_clears_after_restart(tmp_path, no_roots):
    registry = ImportRegistry()
    video = _video(tmp_path)
    registry.grant(str(video))
    registry.clear()
    with pytest.raises(ImportNotAllowed):
        registry.check(str(video))


def test_file_under_project_root_is_allowed(tmp_path, monkeypatch):
    monkeypatch.setenv("DT_PROJECT_ROOTS", str(tmp_path))
    (tmp_path / "flights").mkdir()
    video = _video(tmp_path / "flights")
    assert ImportRegistry().check(str(video)) == video.resolve()


def test_file_outside_project_root_is_rejected(tmp_path, monkeypatch):
    roots = tmp_path / "projects"
    roots.mkdir()
    outside = _video(tmp_path)
    monkeypatch.setenv("DT_PROJECT_ROOTS", str(roots))
    with pytest.raises(ImportNotAllowed):
        ImportRegistry().check(str(outside))


def test_known_job_path_is_allowed_after_restart(tmp_path, no_roots):
    video = _video(tmp_path)
    assert ImportRegistry().check(str(video), known=[video]) == video.resolve()


def test_grant_rejects_a_folder_and_a_missing_file(tmp_path, no_roots):
    registry = ImportRegistry()
    with pytest.raises(FileNotFoundError):
        registry.grant(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        registry.grant(str(tmp_path / "missing.mp4"))


def test_empty_path_is_rejected(no_roots):
    with pytest.raises(ImportNotAllowed):
        ImportRegistry().check("")


GRANT = {"X-Grant-Token": "grant-secret"}


@pytest.fixture
def grant_secret(monkeypatch):
    monkeypatch.setattr("orchestrator.main.GRANT_TOKEN", "grant-secret")
    yield
    REGISTRY.clear()


def test_api_grant_then_probe_is_allowed(tmp_path, no_roots, grant_secret):
    video = _video(tmp_path)
    client = TestClient(app)
    assert client.post("/probe/video", json={"videoPath": str(video)}).status_code == 403
    res = client.post("/import-grants", json={"paths": [str(video)]}, headers=GRANT)
    assert res.json() == {"granted": 1}
    assert client.post("/probe/video", json={"videoPath": str(video)}).status_code != 403


def test_ordinary_api_token_cannot_grant(tmp_path, monkeypatch, no_roots, grant_secret):
    monkeypatch.setattr("orchestrator.main.API_TOKEN", "api-secret")
    video = _video(tmp_path)
    client = TestClient(app)
    res = client.post(
        "/import-grants",
        json={"paths": [str(video)]},
        headers={"Authorization": "Bearer api-secret"},
    )
    assert res.status_code == 403
    probe = client.post(
        "/probe/video",
        json={"videoPath": str(video)},
        headers={"Authorization": "Bearer api-secret"},
    )
    assert probe.status_code == 403


def test_wrong_grant_secret_is_refused(tmp_path, no_roots, grant_secret):
    client = TestClient(app)
    res = client.post("/import-grants", json={"paths": [str(_video(tmp_path))]}, headers={"X-Grant-Token": "guess"})
    assert res.status_code == 403


def test_grants_are_disabled_when_no_grant_secret_is_configured(tmp_path, monkeypatch, no_roots):
    monkeypatch.setattr("orchestrator.main.GRANT_TOKEN", "")
    client = TestClient(app)
    res = client.post("/import-grants", json={"paths": [str(_video(tmp_path))]}, headers={"X-Grant-Token": ""})
    assert res.status_code == 403


def test_grant_rejects_a_missing_file(tmp_path, no_roots, grant_secret):
    client = TestClient(app)
    res = client.post("/import-grants", json={"paths": [str(tmp_path / "nope.mp4")]}, headers=GRANT)
    assert res.status_code == 400
