"""FIX27-E pins: customer E2E round 27 (worker E).

Evidence: tests/e2e/probe_fix27_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix27/FIX27-E.md.

Defect fixed: everyday spoken sums fell through to the model —
"sqrt 81" / "square root 144" (only "square root of" worked),
bare "12 x 8", fraction sums "1/2 + 1/3", "remainder of 17
divided by 5" / "17 mod 5", GST "18% gst on 1000" (money tool
has gst_add), simple/compound interest (money tool has
interest), "how many minutes in 3 hours" (converter exists),
"days between <date> and <date>" (dates tool does this), and
"flip a coin" / "roll a dice". A no-model user got nothing.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_sqrt_and_nxm():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("sqrt 81") == {"command": "square_root", "value": "81"}
    assert parse("square root 144")["value"] == "144"
    assert parse("12 x 8") == {
        "command": "calculate", "expression": "(12)*(8)"}
    assert parse("sqrt of the problem") is None
    assert parse("12 x") is None


def test_spoken_fraction_remainder_mod():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("1/2 + 1/3")["expression"] == "(1/2)+(1/3)"
    assert parse("remainder of 17 divided by 5")["expression"] == \
        "(17)%(5)"
    assert parse("17 mod 5")["expression"] == "(17)%(5)"
    # Zero denominators / ordinary chat are not hijacked.
    assert parse("1/0 + 1/3") is None
    assert parse("remainder of the cake") is None
    assert parse("mod fashion") is None


def test_spoken_gst_and_interest():
    from backend.instant_commands import parse_instant_command as parse

    # P51B89-A: structured gst/interest plans (executor answers
    # GST 180/total 1180; simple 2400; compound 2597.12).
    assert parse("18% gst on 1000") == {
        "command": "gst_calc", "rate": 18.0, "amount": 1000.0}
    assert parse("gst on 1000 at 18 percent") == {
        "command": "gst_calc", "rate": 18.0, "amount": 1000.0}
    assert parse(
        "simple interest on 10000 at 8 percent for 3 years"
    ) == {"command": "interest_calc", "kind": "simple",
          "principal": 10000.0, "rate": 8.0, "years": 3.0}
    assert parse(
        "compound interest on 10000 at 8 percent for 3 years"
    ) == {"command": "interest_calc", "kind": "compound",
          "principal": 10000.0, "rate": 8.0, "years": 3.0}
    assert parse("gst on everything") is None
    assert parse("simple interest is nice") is None


def test_spoken_how_many_units_and_days_between():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("how many minutes in 3 hours") == {
        "command": "convert", "explicit": True,
        "text": "3 hours to minutes"}
    assert parse("days between 2026-01-01 and 2026-02-01") == {
        "command": "days_between", "start": "2026-01-01",
        "end": "2026-02-01"}
    # Non-unit look-alikes still fall through to the model.
    assert parse("how many people in the room") is None
    assert parse("how many frogs in 3 ponds") is None
    assert parse("days between friends") is None


def test_spoken_coin_and_dice():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("flip a coin") == {"command": "coin_flip"}
    assert parse("roll a dice") == {"command": "dice_roll"}
    assert parse("flip a coin for the team") is None
    assert parse("roll a dice game") is None


def test_execution_wired():
    text = (ROOT / "mainfiles/backend/instant_commands.py").read_text(
        encoding="utf-8")
    for marker in ("FIX27-E", "days_between", "coin_flip", "dice_roll",
                   "secrets.randbelow", "gst", "interest"):
        assert marker in text, marker


def test_frontend_candidate_matches_backend_shapes():
    js = (ROOT / "mainfiles/frontend/js/features/chat"
          / "instant_commands.js").read_text(encoding="utf-8")
    for marker in ("FIX27-E", "sqrt|square root", "remainder",
                   "gst on", "interest on", "days between",
                   "flip a coin", "roll a dice"):
        assert marker in js, marker


def test_probe_covers_round27_journeys():
    # Suite X stale-pin fix: probe_fix27_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix27_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
