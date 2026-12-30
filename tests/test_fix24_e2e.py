"""FIX24-E2E pins: customer E2E round 24.

Evidence: tests/e2e/probe_fix24_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix24/FIX24-E2E.md.

Defects fixed: (1) the REST deletes a customer clicks — document,
project, workflow, notebook, saved prompt — had no undo-journal
entry (only some agent-tool deletes did), so undo afterwards undid
an older action and the thing stayed gone. (2) Spoken instant forms
fell through to the model: verb arithmetic ("divide 100 by 4"),
spaced average, "remind me next monday / next week", "add task",
"save note", "what date is tomorrow" — a no-model user got nothing.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_verb_arithmetic_and_spaced_average():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("divide 100 by 4") == {
        "command": "calculate", "expression": "(100)/(4)"}
    assert parse("multiply 6 by 7")["expression"] == "(6)*(7)"
    assert parse("subtract 5 from 20")["expression"] == "(20)-(5)"
    assert parse("add 5 and 7")["expression"] == "(5)+(7)"
    assert parse("average of 10 20 30")["expression"] == \
        "((10)+(20)+(30))/3"
    # Ordinary chat is not hijacked.
    assert parse("divide and conquer") is None
    assert parse("add 5 friends") is None
    assert parse("explain gravity") is None


def test_spoken_next_weekday_and_next_week_reminders():
    from backend.instant_commands import parse_instant_command as parse

    plan = parse("remind me next monday to pay rent")
    assert plan["title"] == "pay rent"
    assert plan["due"] == {"kind": "weekday_at", "weekday": 0,
                           "hour": 9, "minute": 0}
    plan = parse("remind me to call home next week")
    assert plan["title"] == "call home"
    assert plan["due"] == {"kind": "in_days_at", "days": 7,
                           "hour": 9, "minute": 0}
    plan = parse("remind me to call home next week at 9 am")
    assert plan["due"]["hour"] == 9
    # Compound stated times still refuse whole.
    assert parse("remind me next monday at 9 am to pay tomorrow") is None


def test_spoken_add_task_save_note_tomorrow_date():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("add task buy milk") == {
        "command": "task", "title": "buy milk"}
    assert parse("create a task to buy milk") == {
        "command": "task", "title": "buy milk"}
    assert parse("save note remember this") == {
        "command": "note", "text": "remember this"}
    assert parse("what date is tomorrow") == {
        "command": "date", "offset_days": 1}


def test_clicked_deletes_are_journaled():
    journal = (ROOT / "mainfiles/backend/undo_journal.py").read_text(
        encoding="utf-8")
    for kind in ('"notebook_restore"', '"prompt_restore"',
                 '"project_restore"'):
        assert kind in journal
    routes = {
        "artifacts_routes.py": 'inverse_kind="artifact_restore"',
        "workflows_routes.py": 'inverse_kind="workflow_restore"',
        "notebooks_routes.py": 'inverse_kind="notebook_restore"',
        "prompts_routes.py": 'inverse_kind="prompt_restore"',
        "projects_routes.py": 'inverse_kind="project_restore"',
    }
    for name, marker in routes.items():
        text = (ROOT / "mainfiles/backend/api_routes" / name).read_text(
            encoding="utf-8")
        assert marker in text, name
        assert "journal_add(" in text, name


def test_frontend_candidate_matches_backend_shapes():
    js = (ROOT / "mainfiles/frontend/js/features/chat"
          / "instant_commands.js").read_text(encoding="utf-8")
    for marker in ("FIX24-E2E", "divide|multiply|subtract|add",
                   "save note", "instant_task",
                   "what date is tomorrow"):
        assert marker in js, marker


def test_probe_covers_round24_journeys():
    # Suite X stale-pin fix: probe_fix24_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix24_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
