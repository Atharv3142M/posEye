import pytest

import orchestrator.main as main_mod


@pytest.fixture(autouse=True)
def no_background_status_check(monkeypatch):
    """/health starts a real Docker check when its result is old; tests that need one reset this."""
    monkeypatch.setattr(main_mod, "_STATUS_CHECKED", float("inf"))


import tempfile as _tempfile

import pytest as _pytest


@_pytest.fixture(autouse=True)
def _allow_temp_import_paths(monkeypatch):
    """Tests create their videos and SRTs in temp folders. Production never sets DT_PROJECT_ROOTS."""
    monkeypatch.setenv("DT_PROJECT_ROOTS", _tempfile.gettempdir())
    yield
