"""FIX41-E pins: customer E2E journeys round 41.

Evidence: tests/e2e/probe_fix41_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix41/FIX41-E.md. Owner feedback 18:36 IST
added analyze + every chat mode, code run valid+broken,
suggestion chip click, length-limit continue (J16-J20).

Defects fixed: next demo-day labelled asks fell through to
the model — bare unit spans, chained plus/minus, HCF
without "and", bare table, rectangle sides, EMI for-loan,
time distance/speed, price-with-GST/GST-included, tip on
bill, monthly salary annual, petrol/mileage, age from
named/DD-MM-YYYY birth date, marks percentage label,
offer price, ratio/fraction simplify suffix, fraction <->
percent, bare power, temperature f-to-c, rupees<->paise,
pick a number, hello sangam/your name, pass marks, word
number in numbers. Strict whole-message grammar;
look-alikes still fall through. Frontend candidates in
step.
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


def _run(text):
    import asyncio

    from backend.instant_commands import run_instant_command

    return asyncio.run(
        run_instant_command(None, user_id="1", text=text))


def test_unit_spans_chain_hcf_table():
    assert "365" in _run("days in a year")["message"]
    assert "52" in _run("weeks in a year")["message"]
    assert "24" in _run("hours in a day")["message"]
    assert _run("10 plus 20 plus 30")["message"].endswith("60.")
    assert _run("100 minus 30 minus 20")["message"].endswith("50.")
    assert "GCD of 12 and 18 is 6" in _run("hcf of 12 18")["message"]
    assert "7 x 10 = 70" in _run("7 table")["message"]
    assert "30" in _run("perimeter of rectangle 10 5")["message"]
    assert not _run("table for dinner booking please")["handled"]


def test_emi_gst_tip_salary():
    assert "8791" in _run(
        "emi for loan 100000 rate 10 percent 12 months")["message"]
    assert "1180" in _run(
        "price with gst 1000 18 percent")["message"]
    msg = _run("gst included 1180 at 18 percent")["message"]
    assert "1000" in msg and "180" in msg
    assert _run("10 percent tip on bill 500")["message"].endswith(
        "50.")
    assert "600000" in _run("monthly salary 50000 annual")["message"]
    assert "600000" in _run("50000 monthly in yearly")["message"]
    assert not _run("emi in my life story please write")["handled"]
    assert not _run("gst in india essay please write")["handled"]


def test_petrol_mileage_age_marks_offer():
    assert "1050" in _run(
        "petrol cost 10 litres rate 105")["message"]
    assert "30 km per litre" in _run(
        "mileage distance 300 fuel 10 litres")["message"]
    assert "30 km per litre" in _run(
        "fuel average 300 km 10 litres")["message"]
    assert "years" in _run(
        "age from date of birth 15 august 2005")["message"]
    assert "years" in _run("age calculator 01/01/2000")["message"]
    assert "70 percent" in _run(
        "marks percentage 420 out of 600")["message"]
    assert _run(
        "offer price mrp 2000 discount 30 percent"
    )["message"].endswith("1400.")
    assert "2 hours" in _run("time distance 120 speed 60")["message"]
    assert not _run(
        "mileage of my car story please write")["handled"]


def test_fraction_percent_power_paise():
    assert "1:2" in _run("ratio 10 20 simplify")["message"]
    assert "2/3" in _run("12/18 simplify")["message"]
    assert "75 percent" in _run("fraction to percent 3/4")["message"]
    assert "75 percent" in _run("3/4 in percent")["message"]
    assert _run("0.75 in percent")["message"].endswith("75.")
    assert "3/4" in _run("75 percent in fraction")["message"]
    assert _run("2 power 10")["message"].endswith("1024.")
    assert _run("what is 10 power 3")["message"].endswith("1000.")
    assert "37.78" in _run("temperature 100 f to c")["message"]
    assert "500 paise" in _run(
        "how many paise in 5 rupees")["message"]
    assert "5 rupees" in _run("500 paise in rupees")["message"]
    assert "between 1 and 10" in _run(
        "pick a number 1 to 10")["message"]
    assert "Namaste" in _run("hello sangam")["message"]
    assert "Sangam" in _run("your name")["message"]
    assert _run("pass marks 40 percent of 100")["message"].endswith(
        "40.")
    assert "500" in _run("five hundred in numbers")["message"]
    assert not _run("ratio in my class plan please")["handled"]


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX41-E2E",
                   "hello sangam|hi sangam",
                   "emi (?:for )?(?:a )?loan .+",
                   "price with gst .+|gst included .+",
                   "mileage distance .+|fuel average .+",
                   "age from date of birth .+",
                   "marks (?:percentage|percent) .+",
                   "offer price mrp .+",
                   "fraction to (?:percent|percentage) .+",
                   "pick a number .+",
                   "pass marks .+"):
        assert marker in js, marker


def test_probe_covers_round41_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix41_e2e.py").read_text(encoding="utf-8")
    for marker in ("J02 welcome->create, draft survives",
                   "J03 wrong-password",
                   "J04 spoken floor",
                   "J05 document office exports",
                   "J06 automation draft-first OFF",
                   "J07 email draft",
                   "J08 agent create+delete+undo",
                   "J09 telling",
                   "J10 settings theme persists",
                   "J11 mobile 390",
                   "J13 restart/old data",
                   "J14 REAL mini model",
                   "J16 every chat mode",
                   "J17 code run valid+broken",
                   "J18 suggestion chip click",
                   "J19 length-limit",
                   "J20 no-model analyze"):
        assert marker in probe


def test_suggestion_chips_are_plain_sentences():
    # Owner 18:36 IST: suggestions confusing. Reproduced: the
    # small model answered '{"answer": "Pune"}' and that JSON
    # became a chip. Chips must be plain sendable sentences;
    # empty parse falls back to heuristic chips in the route.
    from backend.chat_depth import parse_followups

    assert parse_followups('{"answer": "Pune"}') == []
    assert parse_followups(
        '["Tell me more about Pune", {"answer": "x"}, '
        '"What next?"]') == ["Tell me more about Pune",
                              "What next?"]
    assert parse_followups(
        "- Give an example\n- {bad json}\n"
        "What are the trade-offs?") == [
            "Give an example"]  # vague generic dropped (FIX41-A seam)
    route = (ROOT / "mainfiles/backend/api_routes"
             / "chat_depth_routes.py").read_text(encoding="utf-8")
    assert "parse_followups(json.dumps(cached" in route  # seam union


def test_suggestion_chips_are_sendable_requests():
    from backend.chat_depth import parse_followups

    # Statements from a small model are not next messages.
    assert parse_followups('["Pune", "I said Pune."]') == []
    assert parse_followups(
        '["Give me an example", "What next?"]') == [
            "Give me an example", "What next?"]
