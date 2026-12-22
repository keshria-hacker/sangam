"""P51B2-A chat depth: honest Thinking/research steps, Continue in
place, smooth long streaming, dictation that survives pauses,
Indian analyze amounts/dates, Run shadowed names, exact edit-branch.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def test_thought_for_counts_thinking_not_writing():
    # No reasoning used to settle as total time incl. writing.
    assert "reasoningContent\n            ? (thinkSeconds" not in CHAT
    assert "const chipSeconds = thinkSeconds >= 10" in CHAT
    # Wait notes key on visible words, not a whitespace token.
    assert "!hasStartedWriting && !sawReasoning" in CHAT
    assert "!sawFirstToken && !sawReasoning" not in CHAT


def test_research_step_says_what_really_happened():
    assert "web_search_failed = True" in STREAM
    assert "Web search was unavailable for " in STREAM
    assert "Searched the web — found" in STREAM
    assert "Searched the web — no sources " in STREAM
    assert '"Searched the web for this question"' not in STREAM


def test_continue_grows_same_reply_in_place():
    assert "previousReplyNode.hidden = true" in CHAT
    assert "joinContinuation(resumeResponse.content, collected)" in CHAT
    # Every typing-node removal restores the old fragment.
    assert CHAT.count("typingNode.remove(); restorePreviousReply();") >= 6
    assert "restorePreviousReply();" in CHAT


def test_long_reply_paint_coalesces():
    assert "collected.length > 24000 ? 100" in CHAT
    assert "collected.length > 8000 ? 50 : 0" in CHAT
    # Short replies still paint per frame with hidden-tab fallback.
    assert "requestAnimationFrame(paintStream)" in CHAT
    assert "setTimeout(paintStream, 300)" in CHAT


def test_dictation_survives_pause_and_silence_settles():
    assert "rec.continuous = true" in CTRL
    assert "browserStopWanted" in CTRL
    assert "e.error === 'no-speech' && !browserStopWanted" in CTRL
    # Silence: plain words, callback/target settled, nothing sent.
    assert "Didn't hear anything" in CTRL
    # Untranslatable engine note is shown, not dropped.
    assert "translation_note: translationNote" in CTRL
    assert "Words shown as heard" in CTRL
    route = (ROOT / "mainfiles/backend/api_routes/voice_routes.py").read_text(encoding="utf-8")
    assert 'heard["translated"] or heard["language"] == "en"' in route


def test_analyze_indian_amounts_and_dates():
    from backend.data_analysis import (apply_ops, compute_stats, parse_csv,
                                       recommend_chart)

    d = parse_csv("item,amount\nA,1.5 lakh\nB,2 crore\nC,Rs. 500\nD,500/-\n")
    assert d.column_kind("amount") == "numeric"
    assert compute_stats(d)["columns"]["amount"]["sum"] == 20_151_000.0
    d = parse_csv("item,amount\nA,₹-500\nB,(₹300)\nC,-₹200\n")
    assert compute_stats(d)["columns"]["amount"]["sum"] == -1000.0
    # Ambiguous short suffixes are never guessed into money.
    d = parse_csv("item,length\nA,1m\nB,2m\n")
    assert d.column_kind("length") == "text"
    # Percent stays explicit; normalize handles lakh/accounting.
    d = parse_csv("item,amount\nA,1.5 lakh\nB,12.5%\nC,(500)\n")
    assert d.column_kind("amount") == "text"
    d2, _ = apply_ops(d, [{"op": "normalize_numbers"}])
    assert [r["amount"] for r in d2.rows] == [150000.0, 0.125, -500.0]
    # Day-first dates chart as a line in date order, not sheet order.
    d = parse_csv("date,sales\n03/12/2026,200\n01/12/2026,100\n"
                  "02/12/2026,300\n")
    chart = recommend_chart(d)
    assert chart["kind"] == "line"
    assert [r["label"] for r in chart["chart"]["rows"]] == [
        "01/12/2026", "02/12/2026", "03/12/2026"]
    # A month-first-only date is not guessed day-first.
    d = parse_csv("date,sales\n12/31/2026,100\n01/15/2027,200\n")
    assert recommend_chart(d)["kind"] == "bar"


def test_run_shadowed_builtin_names_are_variables():
    from backend.programmatic_tools import (plain_code_run_problem,
                                            run_programmatic, validate_code)

    for code in ("input = 'hello'\nprint(input)",
                 "open = 'x'\nprint(open)",
                 "help = 'docs'\nprint(help)",
                 "def show(input):\n    return input.upper()\n"
                 "print(show('hi'))"):
        assert plain_code_run_problem(code) is None, code
        validate_code(code)
    result = asyncio.run(run_programmatic(
        "input = 'hello'\nprint(input)", [], owner_id="p51b2a", timeout=5))
    assert result["ok"] and result["output"] == "hello\n"
    # The real builtins stay refused, plainly.
    assert "typed input" in plain_code_run_problem("print(input('?'))")
    assert "opens a file" in plain_code_run_problem("f = open('x')")
    assert "eval()" in plain_code_run_problem("print(eval('1+1'))")


def test_edit_branch_keeps_prompt_exact_and_order(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (Base, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'p51b2a.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={
        "username": "p51b2a_user", "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    chat = client.post("/api/chats", headers=headers, json={
        "title": "Orig", "model": "ollama:test-model"}).json()
    cid = chat["id"]

    async def seed():
        from datetime import UTC, datetime

        from backend.database import AsyncSessionLocal
        from backend.models import Message

        same = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            db.add(Message(chat_id=cid, role="user", content="first",
                           created_at=same))
            db.add(Message(chat_id=cid, role="assistant", content="reply",
                           model="ollama:test-model", created_at=same))
            db.add(Message(chat_id=cid, role="user", content="second",
                           created_at=same))
            await db.commit()

    asyncio.run(seed())
    messages = client.get(f"/api/chats/{cid}",
                          headers=headers).json()["messages"]
    second = next(m for m in messages if m["content"] == "second")
    exact = "    indented code prompt\nsecond line\n"
    branch = client.post(f"/api/chats/{cid}/branches", headers=headers,
                         json={"message_id": second["id"],
                               "content": exact,
                               "model": "ollama:test-model",
                               "idempotency_key": "p51b2a-branch-1"})
    assert branch.status_code == 201, branch.text
    copied = client.get(f"/api/chats/{branch.json()['id']}",
                        headers=headers).json()["messages"]
    assert [m["content"] for m in copied] == ["first", "reply", exact]
