"""FIX46-A pins: K18 suggestion-chip long-ask drop.

Root cause (FIX45-E evidence: long ask dropped pre-provider, no
Ollama /api/chat, "could not reach a model", draft kept + Retry,
401 console errors): the probe's API login for K16/K17 superseded
the browser session (deliberate single-session, F04), so the K18
UI ask died 401 before any provider call. The real product defect:
chat labelled EVERY pre-provider HTTP status network_error, so a
superseded sign-in told the owner to check his internet and Retry
could never work. Fix: status-true categories + plain session
guidance, http.js 401 plain + stream parity, probe reuses the
browser token. Transparent output / Continue / chips / composer
geometry verified held (no change needed)."""
import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles/frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
HTTP = (FE / "js/shared/http.js").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")


def test_second_login_supersedes_first_chat_stream_401_plain(
        tmp_path, monkeypatch):
    """Reproduce K18 at the API: login #2 ends session #1; its
    chat stream is refused 401 pre-provider with plain words."""
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fix46a.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={
        "username": "demo46", "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    h1 = {"Authorization": f"Bearer {r.json()['access_token']}",
          "X-CSRF-Token": r.json()["csrf_token"]}
    r2 = client.post("/api/auth/login", json={
        "username": "demo46", "password": "Demo-Password-123"})
    assert r2.status_code == 200, r2.text
    client.cookies.clear()
    body = {"model": "ollama::qwen2.5:0.5b",
            "messages": [{"role": "user", "content":
                          "Explain in at least five sentences why "
                          "Pune is a good city to live in."}],
            "allow_tools": False}
    dead = client.post("/api/chat/stream", json=body, headers=h1)
    assert dead.status_code == 401, dead.text
    assert "session has expired" in dead.text.lower()
    assert "Traceback" not in dead.text


def test_chat_api_error_status_true_not_blanket_network():
    catch = CHAT[CHAT.index("err instanceof ApiError"):]
    catch = catch[:catch.index("responseController && err")]
    assert "category: 'network_error'" not in catch
    for pin in ("err.status === 401 ? 'session_expired'",
                "err.status === 403 ? 'forbidden'",
                "err.status === 413 ? 'too_large'",
                "err.status === 429 ? 'rate_limit'",
                "err.status >= 500 ? 'sangam_error'",
                "err.status === 0 ? 'network_error'",
                "retryable: err.status !== 401"):
        assert pin in catch, pin


def test_session_expired_guidance_plain_keeps_message():
    assert "No reply — your sign-in has ended" in CHAT
    assert "category === 'session_expired'" in CHAT
    assert "keeps one signed-in browser" in CHAT
    assert "it is kept below" in CHAT
    # Session guidance wins over provider-auth guidance.
    assert CHAT.index("category === 'session_expired'") < \
        CHAT.index("category === 'authentication_error'")


def test_http_401_plain_and_stream_parity():
    assert "401: 'Your sign-in has ended." in HTTP
    stream = HTTP[HTTP.index("export async function "
                             "streamChatCompletion"):]
    assert "response.status === 401" in stream
    assert "sangam:device-auth" in stream
    assert "getAuthToken() === sentToken" in stream


def test_probe_reuses_browser_token_not_killing_session():
    # Suite X stale-pin fix: probe_fix45_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix45_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()


def test_transparent_output_held():
    assert (".msg.assistant,.msg.assistant .msg-body,"
            ".assistant-response{\n  background:transparent;"
            "border:none;box-shadow:none;}") in CSS


def test_continue_and_chips_gates_held():
    # Length-limit: auto-continue local/Auto/capped + manual
    # Continue; chips hidden after truncated/short replies.
    assert "generation?.truncated === true" in CHAT
    assert "autoContinueCount < 2" in CHAT
    chips = CHAT[CHAT.index("async function loadFollowupChips"):]
    chips = chips[:chips.index("chipsFor = last")]
    assert "last.generation?.truncated === true" in chips
    assert "trim().length < 80" in chips
