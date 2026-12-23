"""OPT-9 (D-OPT9-7, P2-6): a failed extension registration surfaces in
/health instead of vanishing into a log line.

Startup never failing on a broken extension is deliberate — the fix
is visibility, not fail-fast. So the test asserts BOTH halves: the
app still starts and /health still reports healthy, AND the skipped
registration is listed by name under ``extensions.skipped``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.mark.asyncio
async def test_failed_extension_registration_surfaces_in_health(tmp_path, monkeypatch):
    """D-OPT9-7: breaking one registration must not fail startup, and
    /health must name it under extensions.skipped."""
    _bind_test_engine(tmp_path)
    monkeypatch.setenv("MASTER_KEY", Fernet.generate_key().decode())
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    def _boom() -> bool:
        raise RuntimeError("boom-voice-test")

    monkeypatch.setattr("backend.voice.register_voice_extension", _boom)
    app = create_app()
    try:
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app, client=("127.0.0.1", 50000)), base_url="http://127.0.0.1") as ac,
        ):
            resp = await ac.get("/health")
    finally:
        await engine.dispose()
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "healthy"  # startup never fails on extensions
    skipped = body["extensions"]["skipped"]
    voice = [entry for entry in skipped if entry["name"] == "voice"]
    assert len(voice) == 1, skipped
    assert "This optional part could not start" in voice[0]["error"]
    assert "boom-voice-test" not in voice[0]["error"]
    assert all(entry["name"] != "memory" for entry in skipped)


@pytest.mark.asyncio
async def test_health_skipped_list_empty_when_nothing_fails(tmp_path, monkeypatch):
    """D-OPT9-7 control: a clean startup reports an empty skipped
    list (and the lifespan-start clear means an earlier boot's
    failure cannot leak into this boot's report)."""
    _bind_test_engine(tmp_path)
    monkeypatch.setenv("MASTER_KEY", Fernet.generate_key().decode())
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    try:
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app, client=("127.0.0.1", 50000)), base_url="http://127.0.0.1") as ac,
        ):
            resp = await ac.get("/health")
    finally:
        await engine.dispose()
    assert resp.status_code == 200, resp.text
    assert resp.json()["extensions"]["skipped"] == []
    assert resp.json()["status"] == "healthy"
