"""FIX47-E: customer E2E journeys re-run.

Next customer phrasings that fell through to a tiny/no model
although deterministic: perimeter rectangle "5 by 4" (area
twin existed), bare square side, bare CGPA<->percentage
("8.5 cgpa percentage"), percent increase/decrease from X
to Y, "born <date> age", amount divided by N people.
Look-alike prose still falls through. Journeys:
tests/e2e/probe_fix47_e2e.py (K01-K24; K18 chip with the
browser session reused — a fresh API login supersedes the
one signed-in browser and killed the round-46 chip ask;
K02 draft save-side proven in localStorage before reload;
K14 Thinking DOM + correct-city gate; K23 snake code +
Continue click; K24 UI research/analyze modes; transparent
output rgba(0,0,0,0) on instant and real replies).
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

INSTANT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
              / "instant_commands.js").read_text(encoding="utf-8")


def _run(text):
    from backend.instant_commands import run_instant_command

    return asyncio.run(run_instant_command(
        None, user_id="1", text=text))


def _plan(text):
    from backend.instant_commands import parse_instant_command

    return parse_instant_command(text)


def test_perimeter_and_square_forms():
    for ask, needle in (
            ("perimeter of rectangle 5 by 4", "18"),
            ("area of square 5", "25"),
            ("perimeter of square 5", "20")):
        plan = _plan(ask)
        assert plan and plan["command"] == "geometry", ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_bare_cgpa_percentage_forms():
    for ask, needle in (
            ("8.5 cgpa percentage", "80.75"),
            ("cgpa 8.5 percentage", "80.75"),
            ("80 percentage cgpa", "8.42"),
            ("percentage 80 cgpa", "8.42")):
        plan = _plan(ask)
        assert plan and plan["command"] == "cgpa_calc", ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_percent_change_and_born_age_and_divided_people():
    for ask, needle in (
            ("what percent increase from 100 to 120",
             "20 percent increase"),
            ("percent decrease from 120 to 100", "decrease"),
            ("born 2000-06-15 age", "years"),
            ("born on 2000-06-15 age kitni hai", "years"),
            ("1200 divided by 4 people", "300"),
            ("1200 divided among 4 friends", "300")):
        assert _plan(ask), ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_lookalikes_still_fall_through():
    for ask in ("perimeter of rectangle story",
                "cgpa percentage in life",
                "percent increase in my essay",
                "born age story",
                "divided by people story",
                "area of square dance"):
        assert _plan(ask) is None, ask


def test_frontend_candidate_mirrors_new_forms():
    for marker in ("(?:area|perimeter) of (?:a )?rectangle",
                   "(?:area|perimeter) of (?:a )?square",
                   "cgpa (?:percentage|percent)",
                   "(?:percentage|percent) [0-9]+",
                   "(?:increase|decrease|change) from",
                   "born (?:on )?[0-9]{4}-[0-9]{2}-[0-9]{2} age",
                   "(?:by|among|between) [0-9]{1,3}"):
        assert marker in INSTANT_JS, marker


def test_tiny_model_code_ask_skips_tool_loop():
    # FIX47-E2E: fresh-chat snake ask died context_length with
    # tools on (schemas + code guidance + 2048 reserve > 8192
    # tiny cap); allow_tools=False answered. Code asks on a
    # tiny model answer directly; explicit tool actions and
    # bigger models keep the loop.
    from backend.providers.ollama import tiny_local_plain_chat

    snake = ("Write a complete Python snake game using pygame, "
             "with the full code in one code block.")
    assert tiny_local_plain_chat("qwen2.5:0.5b", snake)
    assert tiny_local_plain_chat("qwen2.5:0.5b", "snake game banao")
    assert not tiny_local_plain_chat(
        "qwen2.5:0.5b", "search the web for python snake code")
    assert not tiny_local_plain_chat("qwen2.5:7b", snake)
    assert tiny_local_plain_chat("qwen2.5:0.5b", "hi")
    assert not tiny_local_plain_chat(
        "qwen2.5:0.5b", "remind me tomorrow at 9")


def test_probe_reuses_browser_session_for_api_legs():
    PROBE = (ROOT / "tests/e2e/probe_fix47_e2e.py").read_text(encoding="utf-8")
    # FIX46-A root cause: a fresh API login supersedes the one
    # signed-in browser session, so the K18 UI ask died 401
    # pre-provider. The probe must take the browser's own
    # token for API legs after UI journeys, never log in fresh.
    assert "sangam-access-token" in PROBE
    real_leg = PROBE.split("K14 REAL mini model", 1)[1]
    assert '"/api/auth/login"' not in real_leg
    # K02 proves the draft snapshot reached localStorage
    # before reload; K14 gates on the real Thinking DOM and
    # the correct city, not a magic word.
    assert "chat-drafts" in PROBE
    assert ".msg-thinking" in PROBE
    assert "continue-reply-btn" in PROBE
    assert "chat-followup-chip" in PROBE
    assert 'rgba(0, 0, 0, 0)' in PROBE
