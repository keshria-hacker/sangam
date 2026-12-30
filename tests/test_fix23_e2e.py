"""FIX23-E2E pins: customer E2E round 23 (chat/Jarvis).

Evidence: tests/e2e/probe_fix23_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix23/FIX23-E2E.md.

Defects fixed: (1) spoken instant forms fell through to the model
— "timer for an hour / half an hour", "remind me in an hour /
tomorrow morning / tonight / at half past five pm", "add a note",
bare "ten divided by four", "double twenty one", "what day was
yesterday", "undo last" — so a no-model user got nothing; "at half
past five" without am/pm was worse, saved due-less with the time
buried in the title. (2) Deleting a custom agent or a chat was the
delete with no undo-journal entry: undo afterwards undid an older
action (or found nothing) and the agent/chat stayed gone. Restore comes back private with
MCP off (share token never journaled), like automation restore
forcing OFF. Frontend candidate shapes brought in step.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_an_hour_and_half_hour():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("set a timer for an hour")["timer_seconds"] == 3600
    assert parse("timer for half an hour")["timer_seconds"] == 1800
    assert parse("timer for a minute")["timer_seconds"] == 60
    assert parse("timer for half a minute")["timer_seconds"] == 30
    assert parse("remind me in an hour to call")["due"] == {
        "kind": "in_minutes", "minutes": 60}
    assert parse("remind me to call in half an hour")["due"] == {
        "kind": "in_minutes", "minutes": 30}
    assert parse("remind me to call in a minute")["due"] == {
        "kind": "in_minutes", "minutes": 1}


def test_spoken_day_parts_and_half_past():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("remind me tomorrow morning to pay")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 9, "minute": 0}
    assert parse("remind me to pay tomorrow evening")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 18, "minute": 0}
    assert parse("remind me tonight to revise")["due"] == {
        "kind": "day_at", "day": "today", "hour": 20, "minute": 0}
    assert parse("remind me to revise tonight")["title"] == "revise"
    assert parse("remind me at half past five pm to call")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 30}
    assert parse("remind me to call at quarter to six pm")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 45}
    # No am/pm: ambiguous — refuse whole, never mis-save due-less.
    assert parse("remind me at half past five to call") is None
    assert parse("remind me to call at half past five") is None
    assert parse("remind me at half past thirteen pm to call") is None
    # Compound stated times still refuse whole.
    assert parse("remind me to call home tonight at 9 pm") is None
    assert parse("remind me tomorrow morning at 5 to call") is None
    # P51B89-A: stated clock with am/pm wins over day-part hour.
    assert parse("remind me tomorrow morning at 5 am to call")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 5, "minute": 0}
    assert parse("remind me tomorrow morning to call at 5") is None
    assert parse("remind me to call tomorrow in an hour") is None
    # Title words untouched.
    plan = parse("remind me to call five friends")
    assert plan["title"] == "call five friends"
    assert plan["due"] == {"kind": "none"}


def test_spoken_note_sums_yesterday_undo_last():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("add a note buy milk") == {
        "command": "note", "text": "buy milk"}
    assert parse("ten divided by four") == {
        "command": "calculate", "expression": "10 / 4"}
    assert parse("double twenty one") == {
        "command": "calculate", "expression": "(21)*2"}
    assert parse("what day was yesterday") == {
        "command": "date", "offset_days": -1}
    assert parse("undo last") == {"command": "undo"}
    # Ordinary chat is not hijacked by the bare-sum shape.
    assert parse("explain gravity") is None
    assert parse("five friends") is None
    assert parse("what is gravity") is None


def test_agent_delete_is_journaled_and_restores_private():
    journal = (ROOT / "mainfiles/backend/undo_journal.py").read_text(
        encoding="utf-8")
    assert '"agent_restore"' in journal
    assert "def agent_snapshot" in journal
    assert "share_token" not in journal.split(
        "def agent_snapshot")[1].split("def project_fields")[0]
    assert "mcp_enabled=False" in journal
    assert 'share_visibility="private"' in journal
    routes = (ROOT / "mainfiles/backend/api_routes"
              / "agents_routes.py").read_text(encoding="utf-8")
    assert 'inverse_kind="agent_restore"' in routes
    assert "undo_journal_id" in routes
    hub = (ROOT / "mainfiles/frontend/js/features/agents"
           / "hub.js").read_text(encoding="utf-8")
    assert "You can undo this from the undo list." in hub


def test_chat_delete_is_journaled_and_restores_messages():
    journal = (ROOT / "mainfiles/backend/undo_journal.py").read_text(
        encoding="utf-8")
    assert '"chat_restore"' in journal
    assert "def chat_snapshot" in journal
    routes = (ROOT / "mainfiles/backend/api_routes"
              / "chats_routes.py").read_text(encoding="utf-8")
    assert 'inverse_kind="chat_restore"' in routes
    sidebar = (ROOT / "mainfiles/frontend/js/features/sidebar"
               / "sidebar.js").read_text(encoding="utf-8")
    assert "You can undo this from the undo list" in sidebar


def test_frontend_candidate_matches_backend_shapes():
    js = (ROOT / "mainfiles/frontend/js/features/chat"
          / "instant_commands.js").read_text(encoding="utf-8")
    for marker in ("FIX23-E2E", "add a note", "undo(?: that| it| last",
                   "what day was yesterday", "divided by"):
        assert marker in js, marker


def test_probe_covers_round23_journeys():
    # Suite X stale-pin fix: probe_fix23_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix23_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
