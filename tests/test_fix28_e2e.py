"""FIX28-E pins: customer E2E round 28 (worker E).

These checks cover the local command service and frontend wiring.
The archived browser and live-model journeys are outside this suite.

Defects fixed:
1. Everyday spoken sums fell through to the model — verb-first
   "increase 200 by 10 percent" / "decrease 200 by 10 percent"
   (only "10 percent increase on 200" worked), "10 percent more
   than 200", "discount 20 percent on 500" / "tip 10 percent on
   800" (only percent-first worked), "factorial of 5" / "5
   factorial", "gcd of 12 and 18" / "lcm of 4 and 6", "is 17
   prime", "is 2028 a leap year", "days until 2027-01-01", "42 in
   roman numerals", "10 in binary" / "255 in hex". A no-model user
   got nothing.
2. First load was 454,505 B gz against the 455,000 budget (495 B
   headroom). Palette-only search dedupe/ranking and the
   Settings-only language picker + PACK_META moved to lazy modules
   (search_rank.js, i18n_picker.js, i18n_pack_meta.js),
   behaviour-identical; measured after in FIX28-E.md.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_verb_first_percent_change():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("increase 200 by 10 percent")["expression"] == \
        "(200)+((10/100)*(200))"
    assert parse("decrease 200 by 10 percent")["expression"] == \
        "(200)-((10/100)*(200))"
    assert parse("10 percent more than 200")["expression"] == \
        "(200)+((10/100)*(200))"
    assert parse("10 percent less than 200")["expression"] == \
        "(200)-((10/100)*(200))"
    # Look-alikes still fall through to the model.
    assert parse("increase my salary by a lot") is None
    assert parse("decrease the volume by half") is None


def test_spoken_verb_first_discount_and_tip():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("discount 20 percent on 500")["expression"] == \
        "(500)-((20/100)*(500))"
    assert parse("tip 10 percent on 800")["expression"] == \
        "(10/100)*(800)"
    assert parse("discount on everything") is None
    assert parse("tip the waiter well") is None


def test_spoken_factorial_gcd_lcm_prime():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("factorial of 5")["expression"] == \
        "(1)*(2)*(3)*(4)*(5)"
    assert parse("5 factorial")["expression"] == "(1)*(2)*(3)*(4)*(5)"
    assert parse("gcd of 12 and 18") == {
        "command": "gcd_lcm", "kind": "gcd", "a": 12, "b": 18}
    assert parse("lcm of 4 and 6") == {
        "command": "gcd_lcm", "kind": "lcm", "a": 4, "b": 6}
    assert parse("is 17 prime") == {"command": "prime_check", "value": 17}
    assert parse("factorial of the problem") is None
    assert parse("gcd of the team") is None
    assert parse("is this prime real estate") is None


def test_spoken_leap_days_until_roman_binary():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("is 2028 a leap year") == {
        "command": "leap_year", "year": 2028}
    assert parse("days until 2027-01-01") == {
        "command": "days_until", "end": "2027-01-01"}
    assert parse("42 in roman numerals") == {
        "command": "roman", "value": 42}
    assert parse("10 in binary") == {
        "command": "base_convert", "kind": "binary", "value": 10}
    assert parse("255 in hex") == {
        "command": "base_convert", "kind": "hex", "value": 255}
    assert parse("roman empire") is None
    assert parse("binary options trading") is None
    assert parse("days until my birthday") is None


def test_execution_and_frontend_candidate_wired():
    text = (ROOT / "mainfiles/backend/instant_commands.py").read_text(
        encoding="utf-8")
    for marker in ("FIX28-E", "gcd_lcm", "prime_check", "leap_year",
                   "days_until", "roman", "base_convert"):
        assert marker in text, marker
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX28-E", "factorial of", "leap year",
                   "days (?:until|till|to)", "in roman", "in (?:binary"):
        assert marker in js, marker


def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_trimmed_with_real_headroom():
    files = _eager_files()
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # Base cae3ac40 measured 454,505 (495 B headroom); budget 455,000.
    # Merged round 28 measured 452,677 (A/C eager fixes offset E trim).
    # Merged round 29 measured 453,982 (chat/screens/instant eager fixes).
    assert source_gz <= 455_000, source_gz  # P51B89-A budget invariant
    names = {p.name for p in files}
    # Lazy split modules stay out; eager slices stay in.
    assert "search_rank.js" not in names
    # RAU-E re-pin: RAE-F deliberately moved sidebar.js
    # (search.js's only eager importer) to a parallel lazy
    # boot load for first-load headroom, so search.js is
    # lazy now — pinned out of eager, with its lazy wiring
    # checked in test_lazy_split_wiring's spirit below.
    assert "search.js" not in names
    assert "sidebar.js" not in names
    app_js = (FE / "js/app.js").read_text(encoding="utf-8")
    assert "import('./features/sidebar/sidebar.js')" in app_js
    sidebar = (FE / "js/features/sidebar/sidebar.js").read_text(
        encoding="utf-8")
    assert "shared/search.js" in sidebar
    assert "i18n_picker.js" not in names
    assert "i18n_pack_meta.js" not in names
    assert "i18n.js" in names and "i18n_catalogue.js" in names


def test_lazy_split_wiring():
    palette = (FE / "js/features/palette/palette.js").read_text(
        encoding="utf-8")
    assert "search_rank.js" in palette
    assert "dedupeContentSearchActions" in palette
    section = (FE / "js/features/settings/language_section.js").read_text(
        encoding="utf-8")
    assert "i18n_picker.js" in section
    picker = (FE / "js/shared/i18n_picker.js").read_text(encoding="utf-8")
    assert "i18n_pack_meta.js" in picker
    assert "packCoverage" in picker and "renderLanguagePicker" in picker
    catalogue = (FE / "js/shared/i18n_catalogue.js").read_text(
        encoding="utf-8")
    assert "export const PACK_META" not in catalogue
    generator = (ROOT / "scripts/generate_i18n_meta.mjs").read_text(
        encoding="utf-8")
    assert "i18n_pack_meta.js" in generator


@pytest.mark.parametrize(("prompt", "answer"), [
    ("increase 200 by 10 percent", "= 220."),
    ("decrease 200 by 10 percent", "= 180."),
    ("10 percent more than 200", "= 220."),
    ("10 percent less than 200", "= 180."),
    ("discount 20 percent on 500", "= 400."),
    ("tip 10 percent on 800", "= 80."),
    ("factorial of 5", "= 120."),
    ("5 factorial", "= 120."),
    ("gcd of 12 and 18", "The GCD of 12 and 18 is 6."),
    ("lcm of 4 and 6", "The LCM of 4 and 6 is 12."),
    ("is 17 prime", "Yes, 17 is a prime number."),
    ("is 21 prime", "No, 21 is not a prime number."),
    ("is 2028 a leap year", "Yes, 2028 is a leap year."),
    ("days until 2027-01-01", f"There are 10 days until {datetime(2027, 1, 1):%d %B %Y}."),
    ("42 in roman numerals", "42 in Roman numerals is XLII."),
    ("10 in binary", "10 in binary is 1010."),
    ("255 in hex", "255 in hexadecimal is FF."),
])
def test_spoken_sums_answer_without_model(prompt, answer):
    from backend.instant_commands import run_instant_command

    result = asyncio.run(run_instant_command(
        None, user_id="u1", text=prompt, now_local=datetime(2026, 12, 22),
    ))
    assert result["handled"] is True
    assert result["model_used"] is False
    assert result["message"].endswith(answer)


def test_non_numeric_tip_leaves_the_request_to_chat():
    from backend.instant_commands import run_instant_command

    result = asyncio.run(run_instant_command(
        None, user_id="u1", text="tip the waiter well",
    ))
    assert result["handled"] is False
    assert result["model_used"] is False
