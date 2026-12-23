"""FIX25-E2E pins: customer E2E round 25.

Evidence: tests/e2e/probe_fix25_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix25/FIX25-E2E.md.

Defects fixed: spoken instant forms fell through to the model —
bare "12 squared" / "3 cubed" / "cube of 3", bare "100 divided
by 4", "product of 2 3 4", "difference between 20 and 5",
"set alarm for 7 am" / "wake me at 7", "add goal …" (tasks were
added in FIX24, goals were not), and "show my tasks" / "list my
reminders" (Sangam telling the customer their own work back).
A no-model user got nothing for all of these.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_squared_cubed_cube_of():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("12 squared") == {
        "command": "calculate", "expression": "(12)*(12)"}
    assert parse("3 cubed") == {
        "command": "calculate", "expression": "(3)*(3)*(3)"}
    assert parse("cube of 3")["expression"] == "(3)*(3)*(3)"
    assert parse("what is 12 squared")["expression"] == "(12)*(12)"
    # Ordinary chat is not hijacked.
    assert parse("explain squared") is None
    assert parse("cube of ice") is None


def test_spoken_bare_divided_product_difference():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("100 divided by 4") == {
        "command": "calculate", "expression": "(100)/(4)"}
    assert parse("product of 2 3 4")["expression"] == "(2)*(3)*(4)"
    assert parse("product of 2, 3 and 4")["expression"] == "(2)*(3)*(4)"
    assert parse("difference between 20 and 5")["expression"] == \
        "(20)-(5)"
    assert parse("difference between 5 and 20")["expression"] == \
        "(20)-(5)"
    assert parse("team plus culture") is None
    assert parse("3 times a day") is None
    assert parse("difference between cats and dogs") is None


def test_spoken_alarm_and_wake():
    from backend.instant_commands import parse_instant_command as parse

    plan = parse("set alarm for 7 am to wake up")
    assert plan["command"] == "reminder"
    assert plan["due"] == {"kind": "next_at", "hour": 7, "minute": 0}
    assert plan["title"] == "wake up"
    plan = parse("set alarm for 7:30 pm")
    assert plan["due"] == {"kind": "next_at", "hour": 19, "minute": 30}
    assert plan["title"] == "Alarm"
    plan = parse("wake me at 7")
    assert plan["due"] == {"kind": "next_at", "hour": 7, "minute": 0}
    assert plan["title"] == "Wake up"
    assert parse("set alarm for 25 am") is None
    assert parse("wake me when the movie ends") is None


def test_spoken_add_goal_and_list_mine():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("add goal learn piano") == {
        "command": "goal", "title": "learn piano"}
    assert parse("create a goal to run daily") == {
        "command": "goal", "title": "run daily"}
    assert parse("show my tasks") == {
        "command": "list_mine", "kind": "tasks"}
    assert parse("list my reminders") == {
        "command": "list_mine", "kind": "reminders"}
    assert parse("what are my goals") == {
        "command": "list_mine", "kind": "goals"}
    assert parse("add goal") is None
    assert parse("show my homework") is None


def test_goal_and_list_execution_wired():
    text = (ROOT / "mainfiles/backend/instant_commands.py").read_text(
        encoding="utf-8")
    for marker in ('command == "goal"', 'inverse_kind="goal_delete"',
                   'command == "list_mine"', "FIX25-E2E"):
        assert marker in text, marker


def test_frontend_candidate_matches_backend_shapes():
    js = (ROOT / "mainfiles/frontend/js/features/chat"
          / "instant_commands.js").read_text(encoding="utf-8")
    for marker in ("FIX25-E2E", "squared|cubed", "product of",
                   "difference between", "wake me", "instant_goal",
                   "show|list|tell me|what are"):
        assert marker in js, marker


def test_probe_covers_round25_journeys():
    # Suite X stale-pin fix: probe_fix25_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix25_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
