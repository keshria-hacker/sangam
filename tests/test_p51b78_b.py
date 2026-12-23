"""P51B78-B: rupees identity, verbless from-subtraction, compound.

Probed before fix (b77 remaining): "100 rupees in rupees"
answered live-rate-needed; "50 thousand from 1 lakh" fell
through. Also: compound "1 lakh 50 thousand plus 50 thousand"
answered the broken expression "100000 50000 + 50000" ("I
cannot calculate that"), pauna/पौना fell through / typed text
on every surface while paune counted, "50 hazaar plus…",
"500/- plus 300/-" and bare "100 paise kitne rupaye" fell
through while their twins answered.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.data_analysis import _parse_number, parse_csv  # noqa: E402
from backend.document_capability import _money_spans  # noqa: E402
from backend.instant_commands import (  # noqa: E402
    parse_instant_command as p,
)
from backend.instant_commands import (
    run_instant_command,
)
from backend.spreadsheet import _indian_number  # noqa: E402


def _run(text):
    return asyncio.run(
        run_instant_command(None, user_id="probe", text=text))


def test_rupees_in_rupees_identity():
    for text in ("100 rupees in rupees", "100 inr to rupees",
                 "100 dollars in dollars",
                 "सौ रुपये कितने रुपये",
                 "1 lakh rupees in rupees"):
        message = _run(text)["message"]
        assert "same currency" in message, (text, message)
        assert "live exchange rate" not in message
    # A real conversion still needs the live rate, never guessed.
    assert "live exchange" in _run(
        "100 rupees in dollars")["message"]


def test_verbless_from_subtraction():
    for text in ("50 thousand from 1 lakh",
                 "fifty thousand from one lakh",
                 "take 50 thousand from 1 lakh",
                 "50 thousand less than 1 lakh",
                 "50 thousand deducted from 1 lakh",
                 "what is 50 thousand from 1 lakh",
                 "50 thousand from 1 lakh 50 thousand"):
        result = p(text)
        assert result is not None and result["command"] == \
            "calculate", (text, result)
    assert p("50 thousand from 1 lakh")["expression"] == \
        "(100000)-(50000)"
    # Look-alikes still fall through / keep their own command.
    assert p("50 thousand from Delhi") is None
    assert p("subtract 5 days from 2026-01-11")["command"] == \
        "date_shift"


def test_compound_digit_scale_sums_not_broken():
    for text, expr in [
            ("1 lakh 50 thousand plus 50 thousand",
             "150000 + 50000"),
            ("1 lakh and 50 thousand plus 50 thousand",
             "150000 + 50000"),
            ("1 lakh 500 plus 500", "100500 + 500"),
            ("15% of 1 lakh 50 thousand", "(15/100)*150000"),
            ("50 hazaar plus 50 hazaar", "50000 + 50000"),
            ("fifty hazaar plus fifty hazaar", "50000 + 50000"),
            ("5 sau plus 5 sau", "500 + 500"),
            ("500/- plus 300/-", "(500)+(300)")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)
    assert _run("1 lakh 50 thousand plus 50 thousand")[
        "message"] == "150000 + 50000 = 200000."
    # Malformed ascending compound falls through, not broken.
    assert p("1 lakh 2 lakh plus 1") is None
    assert p("five five plus three") is None


def test_pauna_and_paise_all_surfaces():
    assert p("pauna lakh plus pauna lakh")["expression"] == \
        "(75000)+(75000)"
    assert p("पौना लाख जमा पौना लाख") is not None
    assert p("pauna lakh kitna hota hai")["value"] == 0.75
    for text in ("pauna lakh", "पौना लाख", "pauna crore"):
        assert _parse_number(text) is not None, text
        assert _indian_number(text) == _parse_number(text), text
    assert _parse_number("pauna lakh") == 75000.0
    ds = parse_csv("नाम,राशि\nराम,pauna lakh\nगीता,1 lakh")
    assert ds.columns[1].kind == "numeric"
    for text, span in [("pauna lakh rupaye", "pauna lakh rupaye"),
                       ("पौना लाख रुपये", "पौना लाख रुपये")]:
        assert span in [s[2] for s in _money_spans(text)], text
    for text, amount, to_rupees in [
            ("100 paise kitne rupaye", 100.0, True),
            ("sau paise kitne rupaye", 100.0, True),
            ("ek rupaya kitne paise", 1.0, False),
            ("do rupaye kitne paise", 2.0, False)]:
        assert p(text) == {"command": "paise_calc",
                           "amount": amount,
                           "to_rupees": to_rupees}, text
