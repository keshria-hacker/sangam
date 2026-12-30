"""FIX31-E pins: customer E2E round 31 (worker E, deeper journeys).

Evidence: tests/e2e/probe_fix31_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix31/FIX31-E.md.

Defect fixed: everyday spoken forms fell through to the model —
"my calendar" / "what's on my calendar today" (while "show my
calendar" opened it and bare "my tasks" worked), "open my
tasks/goals", "new task …" / "task: …" / "new goal …" /
"goal: …" / "new note …", "set a reminder for 5 pm to call …"
(while "remind me at 5 pm to call" worked), bare "help" /
"what can you do", "anything urgent" / "any updates", and
"date today". A no-model user got nothing for these. Strict
whole-message grammar; look-alikes still fall through. Frontend
candidate shapes in step (eager module, trimmed; see FIX31-E.md first-load note).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_calendar_and_open_my_lists():
    from backend.instant_commands import parse_instant_command as parse

    for text in ("my calendar", "what's on my calendar",
                 "what's on my calendar today",
                 "what is on my calendar today",
                 "what's on today"):
        assert parse(text) == {"command": "open_surface",
                               "surface_id": "work.calendar"}, text
    assert parse("open my tasks") == {"command": "list_mine",
                                      "kind": "tasks"}
    assert parse("open my goals") == {"command": "list_mine",
                                      "kind": "goals"}
    assert parse("open reminders") == {"command": "list_mine",
                                       "kind": "reminders"}
    assert parse("my calendar is full of meetings") is None
    assert parse("tasks are hard today") is None


def test_new_and_colon_create_forms():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("new task water plants") == {
        "command": "task", "title": "water plants"}
    assert parse("task: book tickets") == {
        "command": "task", "title": "book tickets"}
    assert parse("new goal learn piano") == {
        "command": "goal", "title": "learn piano"}
    assert parse("goal: learn piano") == {
        "command": "goal", "title": "learn piano"}
    assert parse("new note buy milk") == {
        "command": "note", "text": "buy milk"}
    assert parse("task forces") is None


def test_set_a_reminder_forms():
    from backend.instant_commands import parse_instant_command as parse

    plan = parse("set a reminder for 5 pm to call home")
    assert plan["command"] == "reminder"
    assert plan["title"] == "call home"
    assert plan["due"] == {"kind": "next_at", "hour": 17,
                           "minute": 0}
    plan = parse("set a reminder to call home at 5 pm")
    assert plan["command"] == "reminder"
    assert plan["title"] == "call home"
    assert plan["due"]["hour"] == 17


def test_help_urgent_and_date_today():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("help") == {"command": "help"}
    assert parse("what can you do") == {"command": "help"}
    assert parse("help me write an essay") is None
    for text in ("anything urgent", "any updates", "updates",
                 "anything new"):
        assert parse(text) == {"command": "what_needs_me"}, text
    assert parse("anything urgent in the news") is None
    assert parse("date today") == {"command": "date"}


def test_execution_fallthrough():
    import asyncio

    from backend.instant_commands import run_instant_command

    def run(text):
        return asyncio.run(
            run_instant_command(None, user_id="1", text=text))

    assert run("help me write an essay")["handled"] is False
    assert run("my calendar is full")["handled"] is False


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX31-E2E", "my calendar", "anything urgent",
                   "open(?: my)? (?:tasks|reminders|goals|notes)",
                   "new (?:task|goal|note)|task:", "reminder(?: for)?"):
        assert marker in js, marker


def test_probe_covers_round31_journeys():
    # Suite X stale-pin fix: probe_fix31_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix31_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
