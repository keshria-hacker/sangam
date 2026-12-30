"""FIX7-SUBMIT pins: submission first-open, calm startup, honest README.

Evidence: tests/e2e/probe_fix7_submit.py (fresh DB welcome->account->
no-model chat, documents/automation/image/audio, restart data intact,
mock streaming/Thinking/tool+undo, warm local mini model).
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/submit.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def test_auth_status_signed_out_is_200_not_401(tmp_path, monkeypatch):
    """First open must not log a red 401 in the browser console."""
    client = _client(tmp_path, monkeypatch)
    r = client.get("/api/auth/status")
    assert r.status_code == 200
    body = r.json()
    assert body["registration_open"] is True
    assert body["authenticated"] is False
    assert body["username"] is None
    # a stale/bogus stored token also answers 200, unauthenticated
    r = client.get("/api/auth/status",
                   headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 200
    assert r.json()["authenticated"] is False


def test_auth_status_reports_valid_session(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    reg = client.post("/api/auth/register", json={
        "username": "demo_student", "password": "Demo-Password-123"})
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    client.cookies.clear()
    r = client.get("/api/auth/status",
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json() == {"registration_open": False, "authenticated": True,
                        "username": "demo_student", "device_detail": None}


def test_frontend_first_open_does_not_probe_auth_me():
    auth = (ROOT / "mainfiles/frontend/js/features/auth/auth.js").read_text(encoding="utf-8")
    assert "fetchAuthProbe('/auth/me'" not in auth
    assert "status.authenticated" in auth
    # A definite HTTP error is not a cold start: quick retries, then
    # the saved-session retry dialog (smoke verify_saved_session_startup).
    assert "httpErrorAttempts >= 3" in auth
    assert "Could not verify the saved session" in auth


def test_one_banner_line_and_calm_console():
    main = (ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    assert main.count("print(startup_banner()") == 1
    assert 'logger.info("Sangam is running.")' not in main
    assert 'os.environ.get("SANGAM_LOG_LEVEL", "WARNING")' in main


def _launcher():
    spec = importlib.util.spec_from_file_location("start_launcher_submit",
                                                  ROOT / "start.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_launcher_calm_log_level_and_python_guard():
    module = _launcher()
    backend, _frontend = module.build_commands("python")
    assert backend[-2:] == ["--log-level", "warning"]
    module.check_python_version((3, 12, 0))  # supported: no raise
    for bad in ((3, 9, 0), (3, 15, 0), (2, 7, 0)):
        with pytest.raises(SystemExit):
            module.check_python_version(bad)


def test_start_scripts_find_a_real_python():
    sh = (ROOT / "start.sh").read_text(encoding="utf-8")
    # P51B116-D: supported Pythons preferred in order, like .bat.
    assert "for candidate in python3.12 python3.11 python3 python" in sh
    assert 'command -v "$candidate"' in sh
    bat = (ROOT / "start.bat").read_bytes()
    assert b"\r\n" in bat and bat.count(b"\n") == bat.count(b"\r\n")  # CRLF only
    text = bat.decode()
    assert "where py" in text and "py -3 start.py" in text
    assert 'cd /d "%~dp0"' in text
    assert "pause" in text  # window stays open on failure


def test_readme_quick_start_is_evaluator_honest():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Python 3.11–3.14" in readme
    # Suite X: FIX7-SUBMIT.md was deleted from the clean
    # tree; the honest pointer is CURRENT_STATE.
    assert "docs/planning/CURRENT_STATE.md" in readme
    assert "Phase 45–51" not in readme  # stale push state
    # .venv-linux is a path an evaluator does not have: it must not
    # appear in the run-from-code steps (a later git-ignored-runtime
    # mention in "How it is built" is not an instruction to use it).
    run_section = readme[readme.index("## How to start"):
                         readme.index("## Your first five minutes")]
    assert ".venv-linux" not in run_section


def test_port_conflict_foreign_app_left_alone(monkeypatch):
    """A foreign app on Sangam's port is reported, never killed."""
    module = _launcher()
    monkeypatch.setattr(module, "_listener_pids", lambda _port: {4242})
    monkeypatch.setattr(module, "_is_sangam_process", lambda _pid: False)
    killed = []
    monkeypatch.setattr(module.os, "kill", lambda *a: killed.append(a))
    assert module.free_port(5500) == [4242]
    assert killed == []
