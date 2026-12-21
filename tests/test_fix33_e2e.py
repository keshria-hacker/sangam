"""FIX33-E pins: customer E2E + white/black-box round 33.

Evidence: tests/e2e/probe_fix33_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix33/FIX33-E.md.

Defects fixed: (1) everyday no-AI spoken floor fell through to the
model — "good night", "thanks a lot", "dark/light theme"
(the settings screen's own word), "table of 7", "prime
numbers up to 20", "spell necessary", "reverse Sangam",
"uppercase/lowercase …", "count words in …", "days in
february 2028", bare "leap year 2028", "roman numeral for
42", "morse code for sos", "bmi for 70 kg and 170 cm".
Strict whole-message grammar; look-alikes still fall
through. Frontend candidates in step. White-box route sweep
sample (83 GETs, no 500) + black-box malformed sample found
no other product defect.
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


def test_greeting_thanks_theme_synonyms():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("good night") == {"command": "greeting",
                                   "kind": "night"}
    assert parse("thanks a lot")["kind"] == "thanks"
    assert parse("dark theme") == {"command": "theme",
                                   "value": "dark"}
    assert parse("switch to light theme")["value"] == "light"
    assert parse("turn off dark theme")["value"] == "light"
    assert parse("good night wishes for my friend") is None
    assert parse("dark theme is better for eyes") is None


def test_table_primes_spell():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("table of 7") == {"command": "times_table",
                                   "value": 7}
    assert parse("multiplication table of 9")["value"] == 9
    assert parse("12 times table")["value"] == 12
    assert parse("prime numbers up to 20") == {
        "command": "prime_list", "value": 20}
    assert parse("prime numbers up to 5000") is None
    assert parse("spell necessary") == {"command": "spell_word",
                                        "word": "necessary"}
    assert parse("how do you spell sangam")["word"] == "sangam"
    assert parse("spell check my document please") is None
    assert parse("table of contents for my book") is None


def test_text_tools_keep_case():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("reverse Sangam") == {
        "command": "reverse_text", "text": "Sangam"}
    assert parse("reverse: hello world")["text"] == "hello world"
    assert parse("reverse engineering a motor") is None
    assert parse("uppercase hello sangam") == {
        "command": "case_text", "kind": "uppercase",
        "text": "hello sangam"}
    assert parse("lowercase HELLO Sangam")["text"] == "HELLO Sangam"
    assert parse("count words in the quick brown fox") == {
        "command": "word_count", "text": "the quick brown fox"}
    assert parse("how many words in one two three")["command"] \
        == "word_count"


def test_calendar_roman_morse_bmi():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("days in february 2028") == {
        "command": "month_days", "month": "february", "year": 2028}
    assert parse("how many days in february 2027")["year"] == 2027
    assert parse("leap year 2028") == {"command": "leap_year",
                                       "year": 2028}
    assert parse("roman numeral for 42") == {"command": "roman",
                                             "value": 42}
    assert parse("morse code for sos") == {
        "command": "morse_code", "text": "sos"}
    assert parse("morse code history essay") is None
    bmi = parse("bmi for 70 kg and 170 cm")
    assert bmi["command"] == "bmi" and bmi["weight_kg"] == 70
    assert abs(bmi["height_m"] - 1.7) < 1e-9
    assert parse("bmi chart for children") is None
    assert parse("bmi for 70 kg and 17 cm") is None


def test_execution_shapes():
    import asyncio

    from backend.instant_commands import run_instant_command

    def run(text):
        return asyncio.run(
            run_instant_command(None, user_id="1", text=text))

    assert "Good night" in run("good night")["message"]
    assert "7 x 10 = 70" in run("table of 7")["message"]
    assert "2, 3, 5, 7, 11, 13, 17, 19" in \
        run("prime numbers up to 20")["message"]
    assert "n-e-c-e-s-s-a-r-y" in run("spell necessary")["message"]
    assert "magnaS" in run("reverse Sangam")["message"]
    assert run("uppercase hello sangam")["message"] == "HELLO SANGAM"
    assert run("lowercase HELLO")["message"] == "hello"
    assert "4 words" in \
        run("count words in the quick brown fox")["message"]
    assert "29 days" in run("days in february 2028")["message"]
    assert "28 days" in run("days in february 2027")["message"]
    assert "XLII" in run("roman numeral for 42")["message"]
    assert "... --- ..." in run("morse code for sos")["message"]
    bmi = run("bmi for 70 kg and 170 cm")["message"]
    assert "24.2" in bmi and "not medical advice" in bmi
    dark = run("dark theme")
    assert dark["visible_action"]["value"] == "dark"
    assert run("table of contents")["handled"] is False


def test_bare_sum_no_longer_hijacks_incomplete():
    from backend.instant_commands import parse_instant_command as parse

    # FIX32 bare-sum shape hijacked these (FIX27 pins).
    assert parse("12 x") is None
    assert parse("12 +") is None
    assert parse("1/0 + 1/3") is None
    assert parse("2+2")["expression"] == "2+2"
    assert parse("10/0.5+1")["command"] == "calculate"


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX33-E2E", "good ?night", "thanks a lot",
                   "(?:dark|light) theme", "table (?:of )?[0-9]",
                   "prime numbers", "spell [a-z]",
                   "reverse[:", "uppercase|lowercase",
                   "count words in", "days in (?:january",
                   "leap year [0-9]", "roman numerals? for",
                   "morse code for", "bmi (?:for )?"):
        assert marker in js, marker


def test_probe_covers_round33_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix33_e2e.py").read_text(encoding="utf-8")
    for marker in ("M02 welcome", "M03 spoken",
                   "M04 white-box route sweep",
                   "M05 unauthenticated",
                   "M06 black-box malformed",
                   "M07 life CRUD", "M08 chat rename",
                   "M09 own-data search", "M10 backup",
                   "M11 agent", "M12 workflow",
                   "M13 image/media/voice",
                   "M14 profile", "M15 undo journal",
                   "M16 mobile", "M18 REAL mini model"):
        assert marker in probe
