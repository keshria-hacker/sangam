"""P51B79-B: remaining ambiguous out-of / Hindi verbless forms.

Probed before fix (b78 remaining): bare "50 thousand out of
1 lakh" and "1 lakh se 50 hazaar" are ambiguous (share or
remainder) and stay unguessed, but the marked forms fell
through while their twins answered ("50 thousand out of
1 lakh kitna bacha", "1 lakh me se 50 hazaar bacha", "50 out
of 100 kitna percent", "1 lakh se 50 hazaar kam", "1 lakh
less 50 thousand"). Also: "sava do lakh" fell through in
instant while Analyze/the sheet/documents counted it, ".5
lakh" was read by documents as "5 lakh" (ten times stated)
and typed text / #VALUE! / fell through elsewhere, and bare
"1 lakh 50 thousand" kept only "1 lakh" in documents.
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


def test_bare_ambiguous_stays_unguessed():
    for text in ("50 thousand out of 1 lakh",
                 "1 lakh me se 50 hazaar",
                 "1 lakh mein se 50 hazaar",
                 "1 lakh se 50 hazaar",
                 "50 out of 100",
                 "50 thousand from Delhi",
                 "less is more"):
        assert p(text) is None, text


def test_marked_out_of_and_me_se():
    for text, expr in [
            ("50 thousand out of 1 lakh kitna bacha",
             "(100000)-(50000)"),
            ("50 thousand out of 1 lakh how much left",
             "(100000)-(50000)"),
            ("how much is left if 50 thousand out of 1 lakh",
             "(100000)-(50000)"),
            ("what remains of 1 lakh after 50 thousand",
             "(100000)-(50000)"),
            ("remaining 50 thousand from 1 lakh",
             "(100000)-(50000)"),
            ("1 lakh 50 thousand out of 2 lakh kitna bacha",
             "(200000)-(150000)"),
            ("1 lakh me se 50 hazaar kitna bacha",
             "(100000)-(50000)"),
            ("1 lakh mein se 50 hazaar bacha",
             "(100000)-(50000)"),
            ("ek lakh mein se pachas hazaar bacha",
             "(100000)-(50000)"),
            ("500 rupees me se 100 rupees bacha", "(500)-(100)"),
            ("2 lakh me se 1 lakh 50 thousand bacha",
             "(200000)-(150000)"),
            ("1 lakh me se 50 hazaar kharch kitna bacha",
             "(100000)-(50000)"),
            ("1 lakh me se 50 hazaar nikalo",
             "(100000)-(50000)"),
            ("100 me se 30 minus", "(100)-(30)"),
            ("take out 50 thousand from 1 lakh",
             "(100000)-(50000)")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)
    assert _run("1 lakh me se 50 hazaar kitna bacha")[
        "message"] == "(100000)-(50000) = 50000."


def test_marked_percent_and_hindi_less():
    for text, expr in [
            ("50 out of 100 kitna percent", "(50/100)*100"),
            ("50 out of 100 kitne percent", "(50/100)*100"),
            ("50 out of 100 marks", "(50/100)*100"),
            ("80 out of 100 pratishat", "(80/100)*100"),
            ("50 thousand out of 1 lakh percent",
             "(50000/100000)*100"),
            ("100 me se 80 kitna percent", "(80/100)*100"),
            ("100 mein se 80 percent kitna", "(80/100)*100"),
            ("1 lakh me se 50 hazaar kitna percent",
             "(50000/100000)*100"),
            ("1 lakh se 50 hazaar kam", "(100000)-(50000)"),
            ("50 hazaar 1 lakh se kam", "(100000)-(50000)"),
            ("pachas hazaar ek lakh se kam hai",
             "(100000)-(50000)"),
            ("100 se 30 kam", "(100)-(30)"),
            ("30 100 se kam", "(100)-(30)"),
            ("100 se 30 ghatao", "(100)-(30)"),
            ("50 hazaar nikalo 1 lakh se", "(100000)-(50000)"),
            ("1 lakh less 50 thousand", "(100000)-(50000)"),
            ("100 less 30", "(100)-(30)")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)
    # Discount twins and divide-by-zero stay as they were.
    assert p("500 me se 10 percent kam kitna bachega")[
        "expression"] == "(500)-((10/100)*(500))"
    assert p("50 out of 0 kitna percent") is None


def test_sava_unit_and_leading_dot_all_surfaces():
    for text, expr in [
            ("sava do lakh plus sava do lakh",
             "(225000)+(225000)"),
            ("sava teen lakh plus 1", "(325000)+(1)"),
            ("sava do lakh 50 thousand plus 1", "(275000)+(1)"),
            ("paune do lakh 50 thousand plus 1", "(225000)+(1)"),
            ("सवा दो लाख जमा सवा दो लाख", "225000+225000"),
            (".5 lakh plus .5 lakh", "(50000)+(50000)"),
            (".5 plus .5", "(0.5)+(0.5)")]:
        result = p(text)
        assert result is not None and result["expression"] == \
            expr, (text, result)
    assert p("sava do lakh kitna hota hai")["value"] == 2.25
    # Nonsense fraction+unit stays unguessed.
    assert p("dedh do lakh plus 1") is None
    for text, value in [(".5 lakh", 50000.0),
                        (".5 crore", 5000000.0),
                        ("₹.5 lakh", 50000.0),
                        (".75 lakh", 75000.0),
                        (".5 rupees", 0.5)]:
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
    ds = parse_csv("naam,rashi\nram,.5 lakh\ngeeta,1 lakh")
    assert ds.columns[1].kind == "numeric"
    for text in (".5 lakh", ".5 lakh rupaye", "₹.5 lakh",
                 "Rs .5 lakh", ".5 crore", ".75 lakh",
                 ".5 thousand rupees", ".5 rupees",
                 ".50 rupees", ".5 लाख रुपये"):
        assert text in [s[2] for s in _money_spans(text)], text
    assert ".5 lakh rupees" in [
        s[2] for s in _money_spans("paid .5 lakh rupees total")]
    # Letter-glued amounts are still not money.
    assert _money_spans("abc500 rupees") == []
    assert _money_spans("x.5 lakh") == []


def test_document_bare_compound_thousand_tail():
    for text in ("1 lakh 50 thousand",
                 "budget 1 lakh 50 thousand hai",
                 "ek lakh 50 thousand",
                 "sava lakh 50 thousand",
                 "2 crore 50 thousand"):
        spans = [s[2] for s in _money_spans(text)]
        assert any("50 thousand" in span and "lakh" in span
                   or "crore" in span for span in spans), \
            (text, spans)
    assert [s[2] for s in _money_spans(
        "1 lakh 50 thousand")] == ["1 lakh 50 thousand"]
