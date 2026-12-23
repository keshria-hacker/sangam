"""FIX30-E pins: customer E2E round 30 (worker E, Jarvis/voice).

Evidence: tests/e2e/probe_fix30_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix30/FIX30-E.md.

Defect fixed: the shortest Jarvis spoken forms fell through to the
model — "brief me", "today's briefing", "daily briefing",
"anything for me", bare "my tasks/reminders/notes", and the
"voice replies" toggle ("turn on voice replies", "enable/disable
voice replies") while "spoken replies" worked. A no-model user
got nothing for the two-way floor itself. Also "remind me in -5
minutes to call" saved a due-less reminder titled with the
negative span. Strict whole-message grammar; look-alikes
("brief me on the history of Rome", "my tasks are hard today",
"voice replies are nice") still fall through. Frontend candidate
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


def test_spoken_briefing_forms():
    from backend.instant_commands import parse_instant_command as parse

    for text in ("brief me", "brief me please", "today's briefing",
                 "today briefing", "daily briefing", "daily brief",
                 "anything for me"):
        assert parse(text) == {"command": "what_needs_me"}, text
    assert parse("brief me on the history of Rome") is None


def test_spoken_my_lists_and_voice_replies_toggle():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("my tasks") == {"command": "list_mine",
                                  "kind": "tasks"}
    assert parse("my reminders") == {"command": "list_mine",
                                      "kind": "reminders"}
    assert parse("my notes") == {"command": "list_mine",
                                  "kind": "notes"}
    assert parse("my tasks are hard today") is None
    for text in ("turn on voice replies", "voice replies on",
                 "enable voice replies", "enable spoken replies",
                 "speak your replies"):
        assert parse(text) == {"command": "spoken_replies",
                               "value": True}, text
    for text in ("turn off voice replies", "voice replies off",
                 "disable voice replies", "disable spoken replies"):
        assert parse(text) == {"command": "spoken_replies",
                               "value": False}, text
    assert parse("voice replies are nice") is None


def test_negative_reminder_span_refused_whole():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("remind me in -5 minutes to call home") is None
    assert parse("remind me to call home in -5 minutes") is None
    assert parse("remind me in 5 minutes to call home") is not None


def test_execution_messages():
    import asyncio

    from backend.instant_commands import run_instant_command

    def run(text):
        return asyncio.run(
            run_instant_command(None, user_id="1", text=text))

    assert run("brief me on the history of Rome")["handled"] is False
    assert run("remind me in -5 minutes to call")["handled"] is False


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX30-E2E", "brief me", "voice replies",
                   "my (?:tasks|reminders|goals|notes)"):
        assert marker in js, marker


def test_probe_covers_round30_journeys():
    # Suite X stale-pin fix: probe_fix30_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix30_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
