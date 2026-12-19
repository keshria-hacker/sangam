"""FIX32-E pins: customer E2E round 32 (worker E).

Evidence: tests/e2e/probe_fix32_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix32/FIX32-E.md.

Defects fixed: (1) CRASH — FIX29 number-in-words tuples _ONES/
_TENS shadowed the word-number dicts, so every spoken word
number ("what is five plus three", "timer for five minutes",
"remind me in five minutes / at five pm") raised TypeError:
the instant endpoint 500'd and chat fell to the model.
(2) Greeting/identity/thanks/bye, dark/light mode, bare sums
("2+2"), "my schedule"/"events today"/"my documents|workflows|
chats", pending/overdue/today's tasks, bare "reminder: …",
"could you show my tasks", "show me the time", weeks/months in
a year and "remember my …" fell through. Strict whole-message
grammar; look-alikes still fall through. Frontend candidates
in step.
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


def test_word_numbers_no_longer_crash():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what is five plus three") == {
        "command": "calculate", "expression": "5 + 3"}
    assert parse("twenty-one plus nine")["expression"] == "21 + 9"
    timer = parse("set a timer for five minutes")
    assert timer["timer_seconds"] == 300
    assert parse("timer for ten seconds")["timer_seconds"] == 10
    rem = parse("remind me in five minutes to call home")
    assert rem["due"] == {"kind": "in_minutes", "minutes": 5}
    rem = parse("remind me at five pm to call home")
    assert rem["due"]["hour"] == 17
    # Number-in-words (the shadowing table) still works.
    assert parse("1250 in words") == {
        "command": "number_words", "value": 1250}


def test_greeting_identity_thanks_bye_theme():
    from backend.instant_commands import parse_instant_command as parse

    for text in ("hi", "hello", "namaste", "good morning"):
        assert parse(text) == {"command": "greeting",
                               "kind": "hello"}, text
    assert parse("who are you")["kind"] == "identity"
    assert parse("thank you")["kind"] == "thanks"
    assert parse("bye")["kind"] == "bye"
    assert parse("dark mode") == {"command": "theme",
                                  "value": "dark"}
    assert parse("turn off dark mode") == {"command": "theme",
                                           "value": "light"}
    assert parse("hello world program") is None
    assert parse("dark mode is better for eyes") is None


def test_bare_sums_and_unit_spans():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("2+2") == {"command": "calculate",
                            "expression": "2+2"}
    assert parse("17 * 6")["expression"] == "17 * 6"
    assert parse("(2+3)*4")["expression"] == "(2+3)*4"
    assert parse("2026-12-19") is None  # a date, not a sum
    assert parse("98765") is None
    assert parse("how many weeks in a year") == {
        "command": "unit_span", "small": "week", "big": "year"}
    assert parse("how many months in a year") == {
        "command": "unit_span", "small": "month", "big": "year"}


def test_schedule_my_surfaces_pending():
    from backend.instant_commands import parse_instant_command as parse

    for text in ("my schedule", "events today", "my events",
                 "calendar today"):
        assert parse(text) == {"command": "open_surface",
                               "surface_id": "work.calendar"}, text
    assert parse("my documents")["surface_id"] == "create.documents"
    assert parse("my workflows")["surface_id"] == "work.workflows"
    assert parse("show my chats")["surface_id"] == "chat"
    for text in ("pending tasks", "overdue tasks",
                 "today's tasks", "what is pending"):
        assert parse(text) == {"command": "what_needs_me"}, text
    assert parse("my schedule is full") is None
    assert parse("what is pending in parliament") is None


def test_bare_reminder_could_you_remember_my():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("reminder: call home")["title"] == "call home"
    plan = parse("reminder call home at 5 pm")
    assert plan["title"] == "call home"
    assert plan["due"]["hour"] == 17
    plan = parse("reminder at 5 pm call home")
    assert plan["title"] == "call home"
    assert plan["due"]["hour"] == 17
    assert parse("reminder app is broken") is None
    assert parse("could you show my tasks") == {
        "command": "list_mine", "kind": "tasks"}
    assert parse("show me the time") == {"command": "time"}
    assert parse("tell me todays date") == {"command": "date"}
    assert parse("remember my colour is blue") == {
        "command": "note", "text": "my colour is blue"}


def test_execution_shapes():
    import asyncio

    from backend.instant_commands import run_instant_command

    def run(text):
        return asyncio.run(
            run_instant_command(None, user_id="1", text=text))

    assert "Namaste" in run("hi")["message"]
    assert "Sangam" in run("who are you")["message"]
    dark = run("dark mode")
    assert dark["visible_action"] == {
        "kind": "setting_changed", "key": "theme", "value": "dark"}
    assert dark["undo_action"]["value"] == "light"
    assert "52" in run("how many weeks in a year")["message"]
    assert "12 months" in run("how many months in a year")["message"]
    assert run("hello world program")["handled"] is False


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX32-E2E", "who are you", "dark|light) mode",
                   "my schedule", "pending|overdue) tasks",
                   "reminder[:\\\\s]+", "remember (?:my|i)"):
        assert marker in js, marker


def test_probe_covers_round32_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix32_e2e.py").read_text(encoding="utf-8")
    for marker in ("L02 welcome", "L03 word numbers",
                   "L04 spoken floor", "L05 second account",
                   "L06 change password", "L07 QR pairing",
                   "L08 no-AI office", "L09 workflow manual",
                   "L10 image status", "L11 chat branch",
                   "L12 calendar .ics", "L13 telling",
                   "L14 dark mode", "L15 mobile",
                   "L17 REAL mini model"):
        assert marker in probe
