"""The orchestrator must not start an unauthenticated API by accident."""

import pytest

from orchestrator import main as main_mod


def test_refuses_to_start_without_token():
    with pytest.raises(SystemExit, match="DT_API_TOKEN is not set"):
        main_mod.check_startup_auth("", "127.0.0.1", allow_unauthenticated=False)


def test_token_present_is_accepted_on_any_host():
    main_mod.check_startup_auth("secret", "0.0.0.0", allow_unauthenticated=False)


def test_explicit_opt_out_allowed_on_loopback():
    main_mod.check_startup_auth("", "127.0.0.1", allow_unauthenticated=True)


def test_opt_out_refused_on_non_loopback_host():
    with pytest.raises(SystemExit, match="only allowed with a loopback"):
        main_mod.check_startup_auth("", "0.0.0.0", allow_unauthenticated=True)


def test_run_exits_without_token_and_does_not_serve(monkeypatch):
    import uvicorn

    served = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: served.append(True))
    monkeypatch.setattr(main_mod, "API_TOKEN", "")
    monkeypatch.delenv("DT_ALLOW_UNAUTHENTICATED", raising=False)
    monkeypatch.delenv("DT_HOST", raising=False)
    with pytest.raises(SystemExit):
        main_mod.run()
    assert served == []


def test_run_serves_with_explicit_opt_out(monkeypatch):
    import uvicorn

    served = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: served.append(True))
    monkeypatch.setattr(main_mod, "API_TOKEN", "")
    monkeypatch.setenv("DT_ALLOW_UNAUTHENTICATED", "1")
    monkeypatch.delenv("DT_HOST", raising=False)
    main_mod.run()
    assert served == [True]
