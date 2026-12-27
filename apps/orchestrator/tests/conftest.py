import pytest

import orchestrator.main as main_mod


@pytest.fixture(autouse=True)
def no_background_status_check(monkeypatch):
    """/health starts a real Docker check when its result is old; tests that need one reset this."""
    monkeypatch.setattr(main_mod, "_STATUS_CHECKED", float("inf"))
