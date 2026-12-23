"""P51B125-A — delivery backend plain: health/ready/version + startup.

Probed at base 68c250f0c (TestClient, scratch /dev/shm/s125a):
- A skipped optional part's raw startup exception (key-file path
  and token included) rode verbatim in loopback /health, and the
  startup-timings dict echoed any text placed in it.
- /ready, /readyz, /healthz and /version answered 200 with the
  web page (SPA fallback) — a machine probe read "ready" from
  HTML. HEAD /health and POST /health were a bare framework 405
  with no plain envelope.
- A damaged operator version value ("v2.0.0", "2.0.0-beta", a
  non-text value) 500'd /api/version and /api/about; a spaced
  value rode back verbatim.
- One wrong setting killed startup with a raw traceback echoing
  the typed value and file paths; the database startup message
  named the full database address (query-string secret included)
  and chained the raw traceback; a read-only uploads folder
  killed startup raw; a damaged launcher environment rode into
  the running banner (query token, forged second line, nonsense
  host/port).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend import main as main_module  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app, startup_banner  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

MARKER = "SECRETXYZ125"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b125a.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir()
    reset_engine_for_testing()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app, raise_server_exceptions=False), app


def _headers(client, username="b125a"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "ProbePass123!"})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


# --- health: plain, no secret/path echo ---------------------------

def test_health_plain_and_poisoned_state_never_echoes(client, monkeypatch):
    c, app = client
    main_module._record_skipped_extension(
        "voice",
        RuntimeError(f"cannot open C:\\Users\\owner\\{MARKER}\\key.pem "
                     f"token={MARKER} /home/owner/{MARKER}"))
    # Even a directly poisoned list / timings / status cache.
    main_module.EXTENSION_REGISTRATION_SKIPPED.append(
        {"name": MARKER, "error": f"/home/owner/{MARKER}"})
    app.state.startup_timings = {
        "extensions_ready": False, "db_ready_ms": 12,
        "note": MARKER, "path": f"/home/owner/{MARKER}"}
    monkeypatch.setitem(main_module._ollama_status_cache,
                        "value", MARKER)
    monkeypatch.setattr(settings, "API_VERSION", MARKER)
    monkeypatch.setattr(
        type(settings), "feature_flags",
        lambda self: {"voice": True, MARKER: True,
                      "Bad Name": False})
    try:
        r = c.get("/health")
    finally:
        main_module.EXTENSION_REGISTRATION_SKIPPED.clear()
    assert r.status_code == 200, r.text
    assert MARKER not in r.text
    body = r.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"
    assert body["ollama"] == "unknown"
    assert body["api_version"] == "v1"
    assert body["features"] == {"voice": True}
    assert body["startup"] == {"extensions_ready": False,
                               "db_ready_ms": 12}
    assert "database is answering" in body["message"]
    skipped = body["extensions"]["skipped"]
    assert skipped[0]["name"] == "voice"
    assert skipped[1]["name"] == "optional part"
    for entry in skipped:
        assert entry["error"] == (
            "This optional part could not start. "
            "Sangam still runs without it.")
    # Non-loopback keeps the minimal liveness shape, no detail.
    lan = c.get("/health", headers={"host": "192.168.1.50:8001"})
    assert lan.status_code == 200
    assert lan.json() == {"status": "ok", "app": settings.APP_NAME}
    # The public API spelling keeps its pinned shape.
    assert c.get("/api/health").json() == {
        "status": "ok", "app": settings.APP_NAME}
    assert c.get("/api/v1/health").status_code == 200


def test_ready_healthz_version_machine_spellings_plain(client):
    c, _app = client
    for path, status in (("/ready", "ready"), ("/readyz", "ready"),
                         ("/healthz", "ok")):
        r = c.get(path)
        assert r.status_code == 200, (path, r.text)
        assert "application/json" in r.headers["content-type"]
        assert r.json()["status"] == status
        assert r.json()["message"]
        assert "<!DOCTYPE" not in r.text
        assert c.head(path).status_code == 200, path
    assert c.head("/health").status_code == 200
    # Bare /version is an honest plain 404, never HTML-as-success;
    # the real version stays behind sign-in at /api/version.
    r = c.get("/version")
    assert r.status_code == 404, r.text
    assert "application/json" in r.headers["content-type"]
    assert r.json()["detail"] == r.json()["error"]["message"]
    assert "could not be found" in r.json()["detail"]
    r = c.get("/api/version")
    assert r.status_code == 401
    assert "sign in" in r.json()["detail"].lower()
    # Wrong method on a machine path: plain envelope, not the
    # bare framework phrase.
    r = c.post("/health")
    assert r.status_code == 405, r.text
    assert r.json()["detail"] == "That action is not available here."
    assert r.json()["detail"] == r.json()["error"]["message"]


def test_ready_not_ready_plain_when_database_down(client, tmp_path,
                                                 monkeypatch):
    c, _app = client
    garbage = tmp_path / f"{MARKER}.db"
    garbage.write_bytes(b"this is not sqlite at all" * 100)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{garbage}")
    reset_engine_for_testing()
    try:
        down = TestClient(create_app(), raise_server_exceptions=False)
        r = down.get("/ready")
        assert r.status_code == 503, r.text
        assert r.json()["status"] == "not_ready"
        assert "database is not answering" in r.json()["message"]
        assert MARKER not in r.text
        # Liveness still answers: Sangam itself is up.
        assert down.get("/healthz").status_code == 200
        r = down.get("/health")
        assert r.status_code == 503
        assert r.json()["status"] == "degraded"
        assert r.json()["database"] == "error"
        assert MARKER not in r.text
    finally:
        reset_engine_for_testing()


# --- version: damaged operator value never 500s or echoes ---------

def test_version_damaged_latest_plain(client, monkeypatch):
    c, _app = client
    headers = _headers(c)
    cases = [
        (None, None, False), ("2.0.0", "2.0.0", True),
        ("0.9.0", "0.9.0", False), ("1.0.0", "1.0.0", False),
        ("v2.0.0", None, False), ("2.0", None, False),
        ("2.0.0-beta", None, False), (MARKER, None, False),
        (" 2.0.0 ", None, False), ("2..0", None, False),
        ("", None, False), (123, None, False),
        (["2.0.0"], None, False),
        ("9999999999.0.0", None, False),
    ]
    for latest, expected_latest, expected_available in cases:
        monkeypatch.setattr(settings, "DEPLOYMENT_UPDATE_VERSION",
                            latest)
        for path in ("/api/version", "/api/about"):
            r = c.get(path, headers=headers)
            assert r.status_code == 200, (latest, path, r.text)
            assert MARKER not in r.text
            body = r.json()
            assert body["version"] == "1.0.0"
            assert body["latest_version"] == expected_latest
            assert body["update_available"] is expected_available


# --- startup errors: plain, no secret/path ------------------------

def test_startup_banner_damaged_env_plain():
    good = startup_banner({"SANGAM_OPEN_URL": "http://127.0.0.1:5500"})
    assert "http://127.0.0.1:5500" in good
    assert "http://[::1]:8001" in startup_banner(
        {"SANGAM_BOUND_HOST": "::1", "SANGAM_BOUND_PORT": "8001"})
    for env in (
            {"SANGAM_OPEN_URL": f"http://x/?token={MARKER}"},
            {"SANGAM_OPEN_URL": f"not a url\nFAKE LINE {MARKER}"},
            {"SANGAM_OPEN_URL": "http://127.0.0.1:99999"},
            {"SANGAM_BOUND_HOST": MARKER, "SANGAM_BOUND_PORT": "abc"},
            {"SANGAM_BOUND_HOST": "127.0.0.1\nFAKE",
             "SANGAM_BOUND_PORT": "8001;evil"},
            {"SANGAM_BOUND_PORT": "99999"},
            {"SANGAM_BOUND_PORT": "-1"},
            {"SANGAM_OPEN_URL": 123, "SANGAM_BOUND_HOST": None},
    ):
        banner = startup_banner(env)
        assert MARKER not in banner, env
        assert "\n" not in banner, env
        assert "http://127.0.0.1:8001" in banner, env
    assert startup_banner({"SANGAM_DESKTOP": "1"}) == \
        "Sangam is running in its desktop window."


def test_wrong_setting_startup_plain_no_value_echo(monkeypatch):
    from backend import config

    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", MARKER)
    config.reset_settings()
    try:
        with pytest.raises(SystemExit) as caught:
            config.get_settings()
    finally:
        monkeypatch.delenv("MAX_UPLOAD_SIZE_MB")
        config.reset_settings()
        config.get_settings()
    message = str(caught.value)
    assert "MAX_UPLOAD_SIZE_MB" in message
    assert "could not start" in message
    assert "Nothing was changed" in message
    assert MARKER not in message
    assert "/" not in message.replace(".env", "")
    assert "pydantic" not in message.lower()


def test_unreadable_settings_file_startup_plain(monkeypatch):
    from backend import config

    def _boom():
        raise UnicodeDecodeError("utf-8", MARKER.encode(), 0, 1,
                                 "invalid start byte")

    monkeypatch.setattr(config, "Settings", _boom)
    config.reset_settings()
    try:
        with pytest.raises(SystemExit) as caught:
            config.get_settings()
    finally:
        config.reset_settings()
    message = str(caught.value)
    assert "settings file could not be read" in message
    assert MARKER not in message


def test_damaged_database_startup_plain_no_path(client, tmp_path,
                                                monkeypatch):
    from backend.database import init_db

    garbage = tmp_path / f"{MARKER}.db"
    garbage.write_bytes(b"this is not sqlite at all" * 100)
    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{garbage}?token={MARKER}")
    reset_engine_for_testing()
    try:
        with pytest.raises(RuntimeError) as caught:
            asyncio.run(init_db())
    finally:
        reset_engine_for_testing()
    message = str(caught.value)
    assert "damaged or is not a database" in message
    assert "Nothing was changed" in message
    assert MARKER not in message
    assert str(tmp_path) not in message
    assert caught.value.__suppress_context__ is True
    # The file is untouched for recovery.
    assert garbage.read_bytes().startswith(b"this is not sqlite")


def test_uploads_folder_startup_plain_no_path(client, tmp_path,
                                              monkeypatch):
    blocker = tmp_path / MARKER
    blocker.write_text("a file where the folder should be", encoding="utf-8")
    monkeypatch.setattr(settings, "UPLOAD_DIR", blocker / "uploads")
    app = create_app()
    with pytest.raises(RuntimeError) as caught:
        with TestClient(app, raise_server_exceptions=False):
            pass
    message = str(caught.value)
    assert "uploads folder" in message
    assert "Nothing was changed" in message
    assert MARKER not in message
    assert str(tmp_path) not in message


def test_machine_probe_aliases_refuse_wrong_methods_as_json(client):
    c, _app = client
    for path in ("/ready", "/readyz", "/healthz"):
        response = c.post(path)
        assert response.status_code == 405, (path, response.text)
        assert "application/json" in response.headers["content-type"]
        body = response.json()
        assert body["detail"] == "That action is not available here."
        assert body["error"]["message"] == body["detail"]
