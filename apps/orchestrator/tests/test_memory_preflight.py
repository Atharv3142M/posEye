"""A project is refused while the machine has too little memory free, before anything is queued."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import orchestrator.main as main_mod


def test_refused_with_a_clear_message_when_memory_is_short(monkeypatch):
    monkeypatch.setattr(main_mod.psutil, "virtual_memory", lambda: SimpleNamespace(available=1 * 1024**3))
    monkeypatch.setattr(main_mod.shutil, "disk_usage", lambda p: SimpleNamespace(free=50 * 1024**3))
    with pytest.raises(HTTPException) as exc:
        main_mod._require_free_space()
    assert exc.value.status_code == 507
    assert "memory" in exc.value.detail and "Close other programs" in exc.value.detail


def test_allowed_when_memory_and_disk_are_enough(monkeypatch):
    monkeypatch.setattr(main_mod.psutil, "virtual_memory", lambda: SimpleNamespace(available=8 * 1024**3))
    monkeypatch.setattr(main_mod.shutil, "disk_usage", lambda p: SimpleNamespace(free=50 * 1024**3))
    main_mod._require_free_space()  # no exception
