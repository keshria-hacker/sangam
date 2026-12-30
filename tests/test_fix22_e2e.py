"""FIX22-E2E pins: customer E2E round 22 (chat/voice/Jarvis).

Evidence: tests/e2e/probe_fix22_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model, 18 checks: draft survives reload
and no-model send, instant floor spoken forms, note undo LIFO,
telling quiet-hours hold/release/ack, telling settings refusal,
email never auto-sends, automation OFF + delete-undo, voice
honesty/VAD, chat integrity, document/image/audio honesty,
mobile draft, real-model two turns/Thinking/history) and
docs/planning/fix22/FIX22-E2E.md.

Defects fixed: spoken word-number timer/reminder ("set a timer
for five minutes", "remind me in five minutes / at five pm")
and seconds reminders fell through to the model — a no-model
user got nothing; day-after-tomorrow and "give me briefing"
likewise. The frontend candidate check also never sent the
backend's briefing/tomorrow/Hindi/convert/word-sum shapes from
chat, so they fell to the model even where the backend handled
them. Spelled-out times that still cannot be honoured (weeks,
recurring, compound) still refuse whole.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_word_number_timer_and_reminder():
    from backend.instant_commands import parse_instant_command as parse

    timer = parse("set a timer for five minutes")
    assert timer["timer_seconds"] == 300
    assert parse("timer for twenty five seconds")["timer_seconds"] == 25
    assert parse("set timer 5 minutes")["timer_seconds"] == 300
    assert parse("set a timer for five elephants") is None
    # P51B89-A: compound span honoured whole (was refused).
    assert parse("timer for 1 hour 30 minutes")["timer_seconds"] == 5400

    plan = parse("remind me in five minutes to call home")
    assert plan["title"] == "call home"
    assert plan["due"] == {"kind": "in_minutes", "minutes": 5}
    plan = parse("remind me to call mom in five minutes")
    assert plan["due"] == {"kind": "in_minutes", "minutes": 5}
    plan = parse("remind me to call mom at five pm")
    assert plan["due"] == {"kind": "next_at", "hour": 17, "minute": 0}
    plan = parse("remind me tomorrow at five pm to pay")
    assert plan["due"] == {"kind": "day_at", "day": "tomorrow",
                           "hour": 17, "minute": 0}
    # Title words are not rewritten.
    plan = parse("remind me to call five friends")
    assert plan["title"] == "call five friends"
    assert plan["due"] == {"kind": "none"}


def test_seconds_reminder_and_still_refused_times():
    from backend.instant_commands import parse_instant_command as parse

    plan = parse("remind me in 30 seconds to check the oven")
    assert plan["due"] == {"kind": "in_seconds", "seconds": 30}
    plan = parse("remind me to check the oven in 30 seconds")
    assert plan["due"] == {"kind": "in_seconds", "seconds": 30}
    # P51B89-A: "in two weeks" honoured whole now.
    assert parse("remind me to call mom in two weeks")["due"] == {
        "kind": "in_minutes", "minutes": 20160}
    # Unhonourable stated times still refuse whole, spelled or not.
    for text in (
                 "remind me to check every five minutes",
                 "remind me to call mom in two hours tomorrow",
                 "remind me to call mom the day after tomorrow"):
        assert parse(text) is None, text


def test_day_after_tomorrow_and_briefing_variants():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what day is day after tomorrow") == {
        "command": "date", "offset_days": 2}
    assert parse("give me briefing") == {"command": "what_needs_me"}
    assert parse("aaj ka briefing") == {"command": "what_needs_me"}
    assert parse("explain gravity") is None
    assert parse("what is gravity") is None


def test_frontend_candidate_matches_backend_shapes():
    js = (ROOT / "mainfiles/frontend/js/features/chat"
          / "instant_commands.js").read_text(encoding="utf-8")
    for marker in ("FIX22-E2E", "give me (?:my |a )?briefing",
                   "day after tomorrow", "samay kya hai",
                   "convert .+", "aaj (?:ki|ka) briefing",
                   "P51B89-A compound span"):
        assert marker in js, marker


def test_probe_covers_round22_journeys():
    # Suite X stale-pin fix: probe_fix22_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix22_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
