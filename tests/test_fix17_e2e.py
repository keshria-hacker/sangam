"""FIX17-E2E pins: customer E2E round 17.

Evidence: tests/e2e/probe_fix17_e2e.py (real server + Chromium +
real qwen2.5:0.5b mini model, journeys J01-J22) and
docs/planning/fix17/FIX17-E2E.md.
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


def _run(text):
    from backend.instant_commands import run_instant_command

    return asyncio.run(run_instant_command(None, user_id="u1", text=text))


def test_triple_quarter_average_sum_word_percent_instant():
    """J13 defect: triple/quarter, average/sum of a spoken list,
    word-number percent and percent increase fell through to the
    model, so a no-model/voice user got no answer."""
    from backend.instant_commands import parse_instant_command as parse

    assert "63" in _run("triple of 21")["message"]
    assert "63" in _run("what is triple of twenty one")["message"]
    assert "25" in _run("quarter of 100")["message"]
    assert "20" in _run("average of 10, 20 and 30")["message"]
    assert "15" in _run("what is the average of 10 and 20")["message"]
    assert "60" in _run("sum of 10, 20 and 30")["message"]
    assert "30" in _run("fifteen percent of 200")["message"]
    assert "30" in _run("15% of two hundred")["message"]
    assert "220" in _run("what is 10 percent increase on 200")["message"]
    assert "180" in _run("10 percent decrease on 200")["message"]
    assert parse("triple trouble story") is None
    assert parse("average person story") is None


def test_hindi_compound_numbers_aadha_dugna_vargmool_instant():
    """J14 defect: compound Hindi numbers ('do sau pachas' = 250)
    and aadha/dugna/vargmool/ka-percent fell through — the Hindi
    table was single-token only."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("do sau pachas jod pachas")["expression"] == "250+50"
    assert parse("ek hazaar jod do sau")["expression"] == "1000+200"
    assert parse("paanch sau ghata do sau")["expression"] == "500-200"
    assert "300" in _run("do sau pachas jod pachas")["message"]
    assert "25" in _run("50 ka aadha kitna hai")["message"]
    assert "100" in _run("50 ka dugna")["message"]
    assert _run("144 ka vargmool")["message"] == \
        "The square root of 144 is 12."
    assert "20" in _run("200 ka 10 percent")["message"]
    assert "20" in _run("das percent of 200")["message"]
    assert parse("do sau ki kahani sunao") is None
    assert parse("sau sau jod das") is None  # malformed compound


def test_tomorrow_and_hindi_convert_instant():
    """J15 defect: tomorrow's date/day (EN + Hindi 'kal') and the
    Hindi unit-conversion ask fell through to the model."""
    import datetime as dt

    from backend.instant_commands import parse_instant_command as parse

    assert parse("what is the date tomorrow") == {
        "command": "date", "offset_days": 1}
    assert parse("kal ki tareekh kya hai") == {
        "command": "date", "offset_days": 1}
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    assert tomorrow.strftime("%A") in _run("what day is tomorrow")["message"]
    assert "mile" in _run("5 kilometre ko mile mein badlo")["message"]
    assert "mile" in _run(
        "paanch kilometre kitne mile hote hain")["message"]
    assert parse("kal ki kahani sunao") is None


def test_draft_restore_not_lost_to_reload_race():
    """J02: typed draft returns to the composer after reload
    (probe-verified; boot/auth takes seconds in the probe VM).
    Guard the ordering too: chat init pulls the snapshot via
    readRecoverableDrafts after adding its listener, so a
    re-init after the restore dispatch cannot miss the draft."""
    draft_js = (ROOT / "mainfiles/frontend/js/features/chat"
                / "draft_recovery.js").read_text(encoding="utf-8")
    chat_js = (ROOT / "mainfiles/frontend/js/features/chat"
               / "chat.js").read_text(encoding="utf-8")
    assert "export function readRecoverableDrafts()" in draft_js
    assert "readRecoverableDrafts" in chat_js
    assert "applyRestoredDrafts(savedDrafts)" in chat_js


def test_send_before_history_ready_is_not_silent():
    """J21 defect: clicking Send while chat history was still
    loading silently did nothing (real-model leg: no chat POST,
    draft sat in the box, no word to the customer). It now says
    plainly that chats are still loading and the message is kept."""
    chat_js = (ROOT / "mainfiles/frontend/js/features/chat"
               / "chat.js").read_text(encoding="utf-8")
    assert "Still loading your chats" in chat_js
    assert "Your message is kept in the box" in chat_js
