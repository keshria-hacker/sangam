"""P51B86-A: REQ-A 18 UNVERIFIED rows extracted/refreshed (incl.
#97/#98 enumerated) + council outcome-ledger hardening (#42)."""
import re
from pathlib import Path

import pytest

from backend.council_mode import OutcomeLedger

ROOT = Path(__file__).resolve().parents[1]
REQ = (ROOT / "docs/planning/requirements/REQ-A-GIVEN-PROJECTS.md"
       ).read_text(encoding="utf-8")
ALL = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text(
    encoding="utf-8")
FORMER = [2, 18, 20, 22, 34, 42, 43, 52, 54, 60, 62, 65, 72, 75,
          91, 95, 97, 98]


def _row(text, n):
    for line in text.splitlines():
        if re.match(rf"\| {n} \|", line):
            return line
    raise AssertionError(f"row {n} missing")


def test_no_req_a_row_is_unverified_any_more():
    for n in range(1, 106):
        assert "UNVERIFIED:" not in _row(REQ, n), n
    assert "UNVERIFIED rows after B86: 0" in REQ


def test_former_unverified_rows_carry_extraction_and_evidence():
    for n in FORMER:
        row = _row(REQ, n)
        assert "Extracted 2026-12-21" in row, n
        assert "REQ-A refreshed 2026-12-21" in _row(ALL, n), n


def test_97_and_98_enumerated_not_invented():
    row97 = _row(REQ, 97)
    for name in ("Superpowers", "Plannotator", "Impeccable",
                 "HyperFrames", "Firecrawl", "Archify", "gstack",
                 "BugHunter"):
        assert name in row97
    assert "30 Claude skills in 5 teams" in row97
    row98 = _row(REQ, 98)
    for name in ("yt-dlp", "Handy", "Diagram Design", "Humanizer",
                 "OpenMontage", "Chatterbox", "Ollama",
                 "Superpowers", "Paperclip"):
        assert name in row98
    assert "10 repos" in row98


def test_refreshed_counts_add_to_105_and_122_rows_exist():
    assert ("have 18, partial 76, flagged + partial 7, missing 2, "
            "not-required (duplicate/container) 2 (total 105)") in REQ
    nums = [int(m.group(1)) for m in
            re.finditer(r"^\| (\d+) \|", ALL, re.M)]
    assert nums == list(range(1, 123))


def test_ledger_rejects_empty_and_non_date_entries(tmp_path):
    ledger = OutcomeLedger(tmp_path / "l.json")
    for args in [("", "o", "2027-01-01", "k"),
                 ("p", "", "2027-01-01", "k"),
                 ("p", "o", "not-a-date", "k"),
                 ("p", "o", "2027-01-01", ""),
                 ("p", "o", None, "k")]:
        with pytest.raises(ValueError):
            ledger.record(*args)
    assert ledger.entries == {}


def test_ledger_checked_outcome_is_history_not_rewritable(tmp_path):
    ledger = OutcomeLedger(tmp_path / "l.json")
    entry = ledger.record("Ship", "owner", "2027-01-01", "churn > 5%")
    ledger.mark(entry.id, "confirmed", "held")
    with pytest.raises(ValueError, match="already marked"):
        ledger.mark(entry.id, "reversed")
    # Same-status re-mark may only refresh notes.
    again = ledger.mark(entry.id, "confirmed", "still held")
    assert again.status == "confirmed"
    assert again.original_prediction == "Ship"


def test_corrupt_ledger_is_preserved_not_silently_wiped(tmp_path):
    path = tmp_path / "l.json"
    path.write_text('[{"id": "oc-1", BROKEN', encoding="utf-8")
    ledger = OutcomeLedger(path)
    assert ledger.entries == {}
    backup = tmp_path / "l.json.corrupt"
    assert backup.exists() and "BROKEN" in backup.read_text(encoding="utf-8")
    ledger.record("New", "owner", "2027-01-01", "kill")
    assert "BROKEN" in backup.read_text(encoding="utf-8")  # original bytes survive
    assert OutcomeLedger(path).entries  # new ledger loads cleanly
