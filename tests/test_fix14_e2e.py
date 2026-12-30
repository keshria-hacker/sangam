"""FIX14-E2E pins: customer E2E round 14.

Evidence: tests/e2e/probe_fix14_e2e.py (real server + Chromium +
real qwen2.5:0.5b, journeys I01-I20) and
docs/planning/fix14/FIX14-E2E.md.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_a_scale_point_decimal_leading_minus_instant():
    """I07 defect: 'calculate a thousand plus a hundred' has no
    ones/tens word so the word-number guard rejected it whole;
    'five point five' and a leading 'minus five' also fell through
    to the model, leaving a no-model/voice user with no answer to
    plain sums. All normalise into the same exact calculator;
    malformed phrases and ordinary chat still fall through."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("calculate a thousand plus a hundred") == {
        "command": "calculate", "expression": "1000 + 100"}
    assert parse("calculate a lakh plus a thousand")["expression"] \
        == "100000 + 1000"
    assert parse("calculate five point five plus one")["expression"] \
        == "5.5 + 1"
    assert parse("what is zero point five times twenty")["expression"] \
        == "0.5 * 20"
    assert parse("calculate minus five plus three")["expression"] \
        == "-5 + 3"
    assert parse(
        "what is five point five percent of two hundred")["expression"] \
        == "(5.5/100)*200"
    assert parse("calculate 5 point 5 plus 1")["expression"] == "5.5 + 1"
    # Earlier rounds keep working.
    assert parse("calculate five plus three")["expression"] == "5 + 3"
    assert parse("what is ten percent of five hundred")["expression"] \
        == "(10/100)*500"
    # Never hijack ordinary chat or malformed phrases.
    assert parse("calculate five point the budget") is None
    assert parse("calculate five point ten plus one") is None
    # P51B77-B: word-money sums answer now (b76 remaining);
    # this was the recorded fall-through, not a hijack guard.
    assert parse("calculate a thousand rupees plus a hundred")["expression"] == "1000 + 100"
    assert parse("tell me about a thousand ships") is None
    assert parse("calculate five five plus three") is None
    assert parse("what is the point") is None


def test_spoken_result_reads_as_decimal_not_fraction():
    """I07: '5.5 + 1 = 13/2' is exact but wrong read aloud.
    Terminating decimals speak as decimals; repeating ones keep
    the exact fraction beside a plain approximation."""
    from backend.instant_commands import _spoken_result

    assert _spoken_result("13/2") == "6.5"
    assert _spoken_result("1/4") == "0.25"
    assert _spoken_result("10") == "10"
    assert _spoken_result("-2") == "-2"
    assert _spoken_result("10/3") == "3.3333 (exactly 10/3)"


def test_what_needs_me_today_instant():
    """I08 defect: 'what needs me today' / 'morning briefing' fell
    through to the model; a no-model user asking Sangam what needs
    them got nothing. Time-word and briefing forms answer instantly;
    unrelated questions still fall through."""
    from backend.instant_commands import parse_instant_command as parse

    for text in ("what needs me", "what needs me today",
                 "what needs me now", "anything need me today",
                 "briefing", "morning briefing",
                 "give me my briefing", "what is due today"):
        assert parse(text) == {"command": "what_needs_me"}, text
    assert parse("what needs fixing in this code") is None
    assert parse("brief me on the project") is None


def test_welcome_language_carried_only_on_register():
    """I13 defect: submitAuthForm unconditionally carried the
    welcome language (navigator default, persisted on first paint)
    into the account on EVERY login, overwriting the saved account
    language (hi -> en) on a fresh-device sign-in and surviving
    restart. Only a new account inherits the welcome choice; the
    saved account language is the source of truth for returning
    users (probe I13 + lang repro: desktop UI login reset hi)."""
    auth = (ROOT / "mainfiles/frontend/js/features/auth/auth.js") \
        .read_text(encoding="utf-8")
    assert "if (registering) setSetting('language', storedWelcomeLang())" \
        in auth
    assert "\n    setSetting('language', storedWelcomeLang());" not in auth
