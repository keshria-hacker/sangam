"""FIX28-E pins: customer E2E round 28 (worker E).

Evidence: tests/e2e/probe_fix28_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix28/FIX28-E.md.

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

import gzip
import os
import re
import sys
from pathlib import Path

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
    assert source_gz <= 454_000, source_gz
    assert source_gz <= 455_000
    names = {p.name for p in files}
    # Lazy split modules stay out; eager slices stay in.
    assert "search_rank.js" not in names
    assert "search.js" in names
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


def test_probe_covers_round28_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix28_e2e.py").read_text(encoding="utf-8")
    for marker in ("J02 welcome", "J03 office", "J04 chat export",
                   "J05 notebook", "J06 agent", "J07 delete notebook",
                   "J08 telling", "J09 spoken", "J10 instant",
                   "J11 mobile", "J13 REAL mini model"):
        assert marker in probe
