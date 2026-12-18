"""FIX15 hunt — backend reliability/security (worker C).

Defects fixed here (base ae152e80, FIX14 final):
1. PAT authority through still-open doors: an admin-lite PAT could
   mint+consume a phone-approval token (deciding its own approval),
   rewrite budget/run-budget caps, edit the security allowlist /
   catalog, flip feature flags and extension toggles, pull/delete/
   serve local models, push a PR (self-supplied confirm), run a
   worktree/background shell command or the sandbox verify gate,
   ask a subscription CLI, undo journal entries, claim legacy
   chats/media/memory, queue durable agent tasks, steer/resume
   agent runs, prune artifacts, and probe local voice-engine URLs.
2. Concurrency slot double-release stole another holder's slot
   (the docstring promised a no-op), bypassing generation caps.
3. Parallel completions (multi-ask, message drafts, two-axis
   review) shared one AsyncSession across gather legs — SQLAlchemy
   forbids concurrent session use — and side/multi/draft/rewrite
   errors rode back raw (provider text, possibly credentialed).
4. Message edit/restore/rewrite/favourite were read-check-write:
   a concurrent change between read and write was overwritten and
   its version lost.
5. Background-turn queue cap was check-then-insert (concurrent
   creates bypassed it); whitespace-only steer queued an empty
   steering message.
6. Voice: a crafted WAV sample rate made VAD pad-allocate by rate
   (244-byte file, 4M-frame pad); deep-nested your-words JSON
   crashed with RecursionError (500); voice-note language hint was
   unvalidated (STT validates); engine errors rode raw into 503s.

No frontend change. Synthetic secrets only; no network.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import threading
import wave
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fix15.db")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app(), raise_server_exceptions=False)
    client.__enter__()
    return client


def _auth(client, username="fix15_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_chat(username, messages=(("user", "hi"), ("assistant", "hello"))):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            chat = Chat(title="Fix15", model=MOCK, owner_id=user.id)
            db.add(chat)
            await db.flush()
            ids = []
            for role, content in messages:
                msg = Message(chat_id=chat.id, role=role, content=content)
                db.add(msg)
                await db.flush()
                ids.append(msg.id)
            await db.commit()
            return chat.id, user.id, ids

    return asyncio.run(seed())


# 1 ---------------------------------------------------------------- PAT
def test_pat_admin_lite_dangerous_doors_closed():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/teams/hooks/phone/issue"),
        ("POST", "/api/teams/hooks/phone/consume"),
        ("PUT", "/api/budgets"),
        ("POST", "/api/run-budgets"),
        ("PUT", "/api/run-budgets/b1"),
        ("DELETE", "/api/run-budgets/b1"),
        ("POST", "/api/run-budgets/b1/reset"),
        ("POST", "/api/security/allowlist"),
        ("DELETE", "/api/security/allowlist/t1"),
        ("POST", "/api/security/catalog/x/enable"),
        ("POST", "/api/features/mcp"),
        ("POST", "/api/extensions/tool:run_bash/enable"),
        ("POST", "/api/extensions/tool:run_bash/disable"),
        ("POST", "/api/models/ollama/pull"),
        ("DELETE", "/api/models/ollama/llama3"),
        ("POST", "/api/models/ollama/copy"),
        ("POST", "/api/models/ollama/create"),
        ("POST", "/api/models/ollama/serve"),
        ("POST", "/api/models/llama-cpp/start"),
        ("POST", "/api/models/llama-cpp/stop"),
        ("POST", "/api/code-agent/git/pr"),
        ("POST", "/api/teams/worktrees"),
        ("POST", "/api/teams/worktrees/remove"),
        ("POST", "/api/teams/worktrees/run"),
        ("POST", "/api/chats/c1/background-command"),
        ("POST", "/api/agent/runtime/sandbox"),
        ("POST", "/api/agent/runtime/sandbox/verify"),
        ("POST", "/api/agent/runtime/branches/b1/resume"),
        ("POST", "/api/agent/runtime/runs/r1/steer"),
        ("POST", "/api/system/subscription-clis/claude/ask"),
        ("POST", "/api/undo/last"),
        ("POST", "/api/undo/e1"),
        ("POST", "/api/chats/c1/claim"),
        ("POST", "/api/chat-generated-media/m1/claim"),
        ("POST", "/api/media/m1/claim"),
        ("POST", "/api/memory/m1/claim"),
        ("POST", "/api/durable-tasks"),
        ("POST", "/api/durable-tasks/t1/retry"),
        ("POST", "/api/artifacts/retention/prune"),
        ("POST", "/api/voice/engine/test"),
        # alias spelling shares the decision
        ("PUT", "/api/v1/budgets"),
        ("POST", "/api/v1/teams/hooks/phone/issue"),
    ]
    for method, path in blocked:
        assert not pat_allows(["admin-lite"], method, path), (method, path)
    # Ordinary admin-lite writes / reads / cancels stay allowed.
    allowed = [
        ("GET", "/api/budgets"),
        ("POST", "/api/budgets/preflight"),
        ("POST", "/api/chats"),
        ("POST", "/api/quick-notes"),
        ("POST", "/api/durable-tasks/t1/cancel"),
        ("POST", "/api/agent/runtime/runs/r1/abort"),
        ("POST", "/api/background-turns/t1/cancel"),
        ("GET", "/api/features"),
        ("GET", "/api/extensions"),
    ]
    for method, path in allowed:
        assert pat_allows(["admin-lite"], method, path), (method, path)


# 2 ------------------------------------------------------------- slots
def test_concurrency_double_release_is_noop():
    from backend.concurrency import ConcurrencyLimiter

    lim = ConcurrencyLimiter(generation_per_user=2, generation_global=2)
    a = lim.try_acquire("generation", "u")
    b = lim.try_acquire("generation", "u")
    assert a is not None and b is not None
    assert lim.try_acquire("generation", "u") is None
    lim.release(a)
    lim.release(a)  # double release must not steal b's slot
    assert lim.counts("generation") == {"global": 1, "per_user": {"u": 1}}
    c = lim.try_acquire("generation", "u")
    assert c is not None
    assert lim.try_acquire("generation", "u") is None
    lim.release(b)
    lim.release(c)
    lim.release(c)
    assert lim.counts("generation") == {"global": 0, "per_user": {}}
    # A forged/foreign slot releases nothing.
    from backend.concurrency import Slot

    d = lim.try_acquire("generation", "u")
    lim.release(Slot(kind="generation", user_id="u"))
    assert lim.counts("generation")["global"] == 1
    lim.release(d)


# 3 ------------------------------------------------- parallel sessions
def test_multi_ask_legs_own_sessions_and_scrubbed_errors(
        tmp_path, monkeypatch):
    import backend.api_routes.chat_perfection_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix15_multi")
    chat_id, _uid, _ids = _seed_chat("fix15_multi")
    seen_sessions = []

    async def fake_collect(model_id, messages, db, user_id):
        seen_sessions.append(id(db))
        await asyncio.sleep(0.01)
        if model_id.endswith("bad"):
            raise RuntimeError(
                "provider said no for sk-1234567890abcdefghijklmnop")
        return f"answer from {model_id}"

    monkeypatch.setattr(routes, "_collect_completion", fake_collect)
    monkeypatch.setattr(routes.llm, "_resolve_model", lambda _m: object())
    resp = client.post(f"/api/chats/{chat_id}/multi-ask", headers=h,
                       json={"content": "q?",
                             "models": ["mock::good", "mock::bad"]})
    assert resp.status_code == 200, resp.text
    results = resp.json()["results"]
    assert len(set(seen_sessions)) == 2, seen_sessions
    assert "sk-1234567890" not in str(results)
    assert results[0]["answer"]


def test_drafts_legs_own_sessions(tmp_path, monkeypatch):
    import backend.api_routes.chat_perfection_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix15_drafts")
    chat_id, _uid, ids = _seed_chat("fix15_drafts")
    seen_sessions = []

    async def fake_collect(model_id, messages, db, user_id):
        seen_sessions.append(id(db))
        await asyncio.sleep(0.01)
        return "draft text"

    monkeypatch.setattr(routes, "_collect_completion", fake_collect)
    monkeypatch.setattr(routes.llm, "_resolve_model", lambda _m: object())
    resp = client.post(
        f"/api/chats/{chat_id}/messages/{ids[1]}/drafts", headers=h,
        json={"count": 3, "model": MOCK})
    assert resp.status_code == 200, resp.text
    assert len(set(seen_sessions)) == 3, seen_sessions


# 4 ------------------------------------------------- message edit race
def test_message_edit_does_not_overwrite_concurrent_change(
        tmp_path, monkeypatch):
    import sqlite3

    import backend.api_routes.chat_perfection_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix15_edit")
    chat_id, _uid, ids = _seed_chat("fix15_edit")
    original_push = routes.push_version

    def racing_push(generation, **kwargs):
        # A concurrent edit lands after our read, before our write.
        conn = sqlite3.connect(tmp_path / "fix15.db")
        conn.execute("UPDATE messages SET content=? WHERE id=?",
                     ("concurrent edit", ids[1]))
        conn.commit()
        conn.close()
        return original_push(generation, **kwargs)

    monkeypatch.setattr(routes, "push_version", racing_push)
    resp = client.patch(f"/api/chats/{chat_id}/messages/{ids[1]}",
                        headers=h, json={"content": "my edit"})
    assert resp.status_code == 409, resp.text
    detail = client.get(f"/api/chats/{chat_id}", headers=h).json()
    contents = [m["content"] for m in detail["messages"]]
    assert "concurrent edit" in contents
    assert "my edit" not in contents


# 5 ---------------------------------------------- background turn cap
def test_background_turn_cap_holds_under_concurrency(
        tmp_path, monkeypatch):
    import backend.api_routes.chat_depth_routes as routes

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix15_bgcap")
    chat_id, _uid, _ids = _seed_chat("fix15_bgcap")
    monkeypatch.setattr(routes, "MAX_QUEUED_PER_CHAT", 2)
    # Keep turns queued: no pump execution during the race
    # (reconcile schedules through chat_depth's own reference).
    from backend import chat_depth

    monkeypatch.setattr(routes, "schedule_pump", lambda _chat_id: None)
    monkeypatch.setattr(chat_depth, "schedule_pump", lambda _chat_id: None)
    statuses = []
    barrier = threading.Barrier(8)

    def create():
        barrier.wait(timeout=10)
        resp = client.post(
            f"/api/chats/{chat_id}/background-turns", headers=h,
            json={"content": "queued question", "model": MOCK})
        statuses.append(resp.status_code)

    threads = [threading.Thread(target=create) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert statuses.count(202) == 2, statuses
    assert statuses.count(429) == 6, statuses


def test_steer_whitespace_only_refused(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix15_steer")
    chat_id, uid, _ids = _seed_chat("fix15_steer")
    from backend.database import AsyncSessionLocal
    from backend.models import BackgroundTurn

    async def seed_turn():
        async with AsyncSessionLocal() as db:
            turn = BackgroundTurn(chat_id=chat_id, user_id=uid, model=MOCK,
                                  content="seeded", status="queued")
            db.add(turn)
            await db.commit()
            return turn.id

    turn_id = asyncio.run(seed_turn())
    resp = client.post(f"/api/background-turns/{turn_id}/steer",
                       headers=h, json={"message": "   "})
    assert resp.status_code == 422, resp.text


# 6 ---------------------------------------------------------------- voice
def _wav(rate=8000, frames=800):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x10" * frames)
    return buf.getvalue()


def test_vad_crafted_sample_rate_refused_not_allocated():
    from backend.voice.vad import detect_voice_activity

    with pytest.raises(ValueError):
        detect_voice_activity(_wav(rate=200_000_000, frames=100))
    # Ordinary rates still segment.
    out = detect_voice_activity(_wav(rate=48000, frames=48000))
    assert out["sample_rate"] == 48000


def test_dictation_deep_json_plain_refusal():
    from backend.voice.dictation_cleanup import parse_custom_words

    with pytest.raises(ValueError):
        parse_custom_words("[" * 20000 + "]" * 20000)


def test_voice_engine_error_scrubbed():
    import backend.voice.service as svc

    class BoomTTS:
        name = "boom"

        def synthesize(self, _text, _voice_id=None, _speed=None):
            raise RuntimeError(
                "POST https://user:hunter2pass@engine.test/v1 failed "
                "for sk-1234567890abcdefghijklmnop")

    svc.reset_voice_for_testing()
    svc._tts_engine, svc._tts_resolved = BoomTTS(), True
    try:
        with pytest.raises(svc.VoiceError) as caught:
            svc.synthesize("hello")
    finally:
        svc.reset_voice_for_testing()
    assert "hunter2pass" not in str(caught.value)
    assert "sk-1234567890" not in str(caught.value)


def test_voice_note_language_hint_validated(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "fix15_vnote")
    resp = client.post(
        "/api/voice/notes", headers=h,
        files={"file": ("note.wav", _wav(), "audio/wav")},
        data={"language": "not a language!!"})
    assert resp.status_code == 422, resp.text
