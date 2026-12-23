"""P51B87-B: chat/Thinking/dictation/Continue/reminder pins
from the P51B86-G record — real defects fixed, stale pins
re-based in their own files.

Real defects (all in the instant-reminder grammar):
- "tomorrow 5 pm to call" refused whole and "tomorrow 17:30
  to call" saved 09:00 titled "17:30 to call" (the FIX43-B
  no-"to" rewrite inserted "to" before a stated clock).
- "in 2 minutes 30 seconds to call" / "in 2 hours 30 minutes
  to call" saved the first half only, titled with the second
  (the simple after/in form ate a compound span).
- "submit the form by Friday" / "call home this friday" kept
  "by"/"this" in the title.
- "tomorrow 5 to call" (bare ambiguous hour) saved due-less.

The phrases the FIX8/11/13 refusal lists lost are asserted
here with their exact due + clean title, so "honoured" is
proven, not assumed. JS Continue parity is executed in node
(display == saved), not pinned by comment text.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
JOIN_JS = (ROOT / "mainfiles/frontend/js/features/chat"
           / "continuation_join.js").read_text(encoding="utf-8")  # P51B118-A


def _parse(text):
    from backend.instant_commands import parse_instant_command
    return parse_instant_command(text)


def test_leading_day_clock_forms_honoured():
    assert _parse("remind me tomorrow 5 pm to call") == {
        "command": "reminder", "title": "call",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 17, "minute": 0}}
    assert _parse("remind me today 5 pm to call")["due"] == {
        "kind": "day_at", "day": "today", "hour": 17, "minute": 0}
    plan = _parse("remind me tomorrow 17:30 to call")
    assert plan["title"] == "call"
    assert plan["due"] == {"kind": "day_at", "day": "tomorrow",
                           "hour": 17, "minute": 30}
    # The no-"to" form the rewrite exists for still works.
    assert _parse("remind me tomorrow call home")["title"] == "call home"
    # A bare hour after the day is ambiguous: refuse whole.
    assert _parse("remind me tomorrow 5 to call") is None
    assert _parse("remind me to call tomorrow 5") is None


def test_leading_compound_spans_honoured_whole():
    assert _parse("remind me in 2 minutes 30 seconds to call") == {
        "command": "reminder", "title": "call",
        "due": {"kind": "in_seconds", "seconds": 150}}
    assert _parse("remind me in 2 hours 30 minutes to call")["due"] == {
        "kind": "in_minutes", "minutes": 150}
    assert _parse(
        "remind me in 2 minutes and 30 seconds to call")["due"] == {
        "kind": "in_seconds", "seconds": 150}
    # Simple spans unchanged.
    assert _parse("remind me to call in 2 minutes")["due"] == {
        "kind": "in_minutes", "minutes": 2}
    assert _parse("remind me after 10 minutes drink water") == {
        "command": "reminder", "title": "drink water",
        "due": {"kind": "in_minutes", "minutes": 10}}


def test_weekday_by_this_clean_title():
    plan = _parse("remind me to submit the form by Friday")
    assert plan["title"] == "submit the form"
    assert plan["due"] == {"kind": "weekday_at", "weekday": 4,
                           "hour": 9, "minute": 0, "allow_today": True}
    plan = _parse("remind me to call home this friday")
    assert plan["title"] == "call home"
    assert plan["due"]["weekday"] == 4
    assert _parse("remind me by friday to submit")["title"] == "submit"
    assert _parse(
        "remind me this friday at 5 pm to call")["due"]["hour"] == 17


# Phrases removed from the FIX8/11/13 refusal lists: each is
# honoured exactly (stated time + clean title), verified here.
HONOURED = [
    ("remind me to call mom at noon", "call mom",
     {"kind": "next_at", "hour": 12, "minute": 0}),
    ("remind me to call mom tomorrow at midnight", "call mom",
     {"kind": "day_at", "day": "tomorrow", "hour": 0, "minute": 0}),
    ("remind me to call mom this evening", "call mom",
     {"kind": "day_at", "day": "today", "hour": 18, "minute": 0}),
    ("remind me to wake up at 6 in the morning", "wake up",
     {"kind": "next_at", "hour": 6, "minute": 0}),
    ("remind me to call mom at 5 in the evening tomorrow", "call mom",
     {"kind": "day_at", "day": "tomorrow", "hour": 17, "minute": 0}),
    ("remind me to call home at 5.30 pm", "call home",
     {"kind": "next_at", "hour": 17, "minute": 30}),
    ("remind me to call home on monday at 5 pm", "call home",
     {"kind": "weekday_at", "weekday": 0, "hour": 17, "minute": 0,
      "allow_today": True}),
    ("remind me to call home friday at 5 pm", "call home",
     {"kind": "weekday_at", "weekday": 4, "hour": 17, "minute": 0,
      "allow_today": True}),
    ("remind me to call home monday", "call home",
     {"kind": "weekday_at", "weekday": 0, "hour": 9, "minute": 0,
      "allow_today": True}),
    ("remind me tomorrow call home", "call home",
     {"kind": "day_at", "day": "tomorrow", "hour": 9, "minute": 0}),
    ("remind me to call home in half hour", "call home",
     {"kind": "in_minutes", "minutes": 30}),
    ("remind me to call home tomorrow 5 pm", "call home",
     {"kind": "day_at", "day": "tomorrow", "hour": 17, "minute": 0}),
]


@pytest.mark.parametrize("text,title,due", HONOURED)
def test_formerly_refused_times_honoured_exactly(text, title, due):
    plan = _parse(text)
    assert plan is not None, text
    assert plan["title"] == title, text
    assert plan["due"] == due, text


def test_js_continue_join_matches_backend():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    from backend.continuation import join_continuation
    cases = [
        ("I don", "don't know."), ("we", "we're ready"),
        ("The answer is **bo", "bold** text"),
        ("गुरुत्वाकर्षण एक ब", "बल है।"),
        ("Year 202", "2026 plan"), ("Pi is 3.1", "3.14159 approx"),
        ("Items:", "- one\n- two"), ("Hello wor", "world again"),
        ("abc", "def"),
    ]
    start = JOIN_JS.index("export function joinContinuation")
    fn = JOIN_JS[start:]
    fn = fn.replace("export function", "function", 1)
    script = (fn + "\nconsole.log(JSON.stringify("
              + json.dumps(cases)
              + ".map(c => joinContinuation(c[0], c[1]))))")
    out = subprocess.run([node, "-e", script], capture_output=True,
                         text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        join_continuation(a, b) for a, b in cases]
