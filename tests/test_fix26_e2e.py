"""FIX26-E2E pins: customer E2E round 26 (worker E).

Evidence: tests/e2e/probe_fix26_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix26/FIX26-E2E.md.

Defects fixed: spoken consistency forms fell through to the model —
"add note …" / "create note …" (no "a"; add task/goal worked bare),
"remind me on friday …" (only "next friday" worked), bare
"2 to the power of 10", money sums "20% off 500" / "10 percent tip
on 1000", "split 900 among 3 people", and "what day is it
today/tomorrow". A no-model user got nothing for all of these.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_add_create_note_without_a():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("add note buy stamps") == {
        "command": "note", "text": "buy stamps"}
    assert parse("create note call bank") == {
        "command": "note", "text": "call bank"}
    assert parse("make note water plants")["text"] == "water plants"
    # Bare verb with no note text is not hijacked.
    assert parse("add note") is None


def test_spoken_remind_on_weekday():
    from backend.instant_commands import parse_instant_command as parse

    plan = parse("remind me on friday to pay rent")
    assert plan["command"] == "reminder"
    assert plan["title"] == "pay rent"
    assert plan["due"] == {"kind": "weekday_at", "weekday": 4,
                           "hour": 9, "minute": 0, "allow_today": True}
    plan = parse("remind me to pay rent on friday at 5 pm")
    assert plan["title"] == "pay rent"
    assert plan["due"]["hour"] == 17
    # "next friday" keeps strictly-future semantics (no allow_today).
    nxt = parse("remind me next friday to pay rent")
    assert "allow_today" not in nxt["due"]


def test_spoken_power_percent_off_tip_split():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("2 to the power of 10") == {
        "command": "calculate", "expression": "(2)**(10)"}
    assert parse("two raised to three")["expression"] == "(2)**(3)"
    assert parse("20% off 500")["expression"] == "(500)-((20/100)*(500))"
    assert parse("20 percent discount on 500")["expression"] == \
        "(500)-((20/100)*(500))"
    assert parse("10 percent tip on 1000")["expression"] == \
        "(10/100)*(1000)"
    assert parse("split 900 among 3 people")["expression"] == "(900)/(3)"
    # P51B89-A: structured divided_among (executor: 300 each).
    assert parse("900 split between 3") == {
        "command": "divided_among", "amount": 900.0, "people": 3}
    # Ordinary chat is not hijacked.
    assert parse("split the bill among friends") is None
    assert parse("20% off everything") is None
    assert parse("power of attorney") is None
    assert parse("split 900 among 0 people") is None


def test_spoken_what_day_is_it_today_tomorrow():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what day is it today") == {"command": "date"}
    assert parse("what day is it tomorrow") == {
        "command": "date", "offset_days": 1}


def test_allow_today_execution_wired():
    text = (ROOT / "mainfiles/backend/instant_commands.py").read_text(
        encoding="utf-8")
    for marker in ("FIX26-E2E", "allow_today", "to the power",
                   "discount on|tip on", "split"):
        assert marker in text, marker


def test_frontend_candidate_matches_backend_shapes():
    js = (ROOT / "mainfiles/frontend/js/features/chat"
          / "instant_commands.js").read_text(encoding="utf-8")
    for marker in ("FIX26-E2E", "(?:add|create|make) note",
                   "what day is it (?:today|tomorrow)",
                   "to the power", "discount on|tip on",
                   "split .+ (?:among|between)"):
        assert marker in js, marker


def test_probe_covers_round26_journeys():
    # Suite X stale-pin fix: probe_fix26_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix26_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
