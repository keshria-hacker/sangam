"""P51B103-A: REQ-B H1-J8 final re-audit + p22 stale pin fix.

The p22 pin asserted the old "Test a pattern" label; the UI had
been clarified to "Test a text pattern (regex)" in life.js, so
the test failed on a stale string, not a product defect. Pin the
exact current plain-language label (not a weaker substring).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROWS = ("H1", "H2", "H3", "H4", "I1", "I2", "I3", "I4", "I5",
        "I6", "J1", "J2", "J3", "J4", "J5", "J6", "J7", "J8")


def test_req_b_h_to_j_rows_reaudited_b103():
    doc = (ROOT / "docs/planning/requirements/REQ-B-BIG-APPS.md").read_text(
        encoding="utf-8")
    for row in ROWS:
        line = next(ln for ln in doc.splitlines()
                    if ln.startswith(f"| {row} |"))
        assert "Re-audited 2026-12-22 (B103)" in line, row
        if row == "H3":
            assert "missing stands" in line, row
        else:
            assert "partial stands" in line, row
    assert "have 0, partial 17, missing 1" in doc
    assert "completes REQ-B A–J row-by-row" in doc


def test_p22_regex_label_pin_is_current_plain_words():
    life = (ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    assert "Test a text pattern (regex)" in life
    p22 = (ROOT / "tests/test_p22_creative_everyday.py").read_text(
        encoding="utf-8")
    assert '"Test a text pattern (regex)" in life' in p22
    assert '"Test a pattern" in life' not in p22
