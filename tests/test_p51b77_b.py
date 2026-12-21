"""P51B77-B: English word-money sums + Hindi currency/unit.

Probed before fix (b76 remaining): "1 lakh plus 50 thousand" /
"what is 1 lakh + 50 thousand" fell through while the word
twin answered; "100 rupaye dollar mein" / "सौ रुपये कितने
डॉलर" / "पाँच किलोमीटर कितने मील" fell through while Roman
twins answered. Million/billion/trillion typed text / #VALUE!
in Analyze/sheet, fell through in instant sums, and documents
truncated "₹1 million"/"₹1 arab" to "₹1".
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.data_analysis import _parse_number, parse_csv  # noqa: E402
from backend.document_capability import _money_spans  # noqa: E402
from backend.instant_commands import parse_instant_command as p  # noqa: E402
from backend.spreadsheet import _indian_number  # noqa: E402


def test_english_digit_scale_money_sums():
    for text, expr in [
            ("1 lakh plus 50 thousand", "100000 + 50000"),
            ("what is 1 lakh + 50 thousand", "(100000)+(50000)"),
            ("1 lakh minus 50 thousand", "100000 - 50000"),
            ("2 lakh times 3", "200000 * 3"),
            ("1.5 lakh plus 50 thousand", "150000 + 50000"),
            ("₹1 lakh plus ₹50 thousand", "100000 + 50000"),
            ("1 lakh rupees plus 50 thousand rupees",
             "100000 + 50000"),
            ("one lakh rupees plus fifty thousand rupees",
             "100000 + 50000"),
            ("500 rupees plus 300 rupees", "(500)+(300)"),
            ("1 arab plus 1 arab", "1000000000 + 1000000000"),
            ("one arab plus one arab", "1000000000 + 1000000000"),
            ("1 million plus 1 million", "1000000 + 1000000"),
            ("one million plus one million", "1000000 + 1000000"),
            ("half lakh plus half lakh", "(50000)+(50000)"),
            ("10k plus 5k", "(10000)+(5000)"),
            ("add 1 lakh and 50 thousand", "(100000)+(50000)"),
            ("subtract 50 thousand from 1 lakh",
             "(100000)-(50000)"),
            ("15% of 1 lakh", "(15/100)*100000"),
            ("half of 1 lakh", "(100000)/2"),
            ("1 lakh / 2", "(100000)/(2)"),
            ("average of 1 lakh 2 lakh",
             "((100000)+(200000))/2"),
            ("aadha lakh jama aadha lakh", "50000+50000"),
            ("dedh lakh plus aadha lakh", "(150000)+(50000)")]:
        result = p(text)
        assert result is not None and result["expression"] == expr, \
            (text, result)
    assert p("square root of 1 lakh") == {
        "command": "square_root", "value": "100000"}
    # Look-alikes still fall through; plain shapes unchanged.
    assert p("five five plus three") is None
    assert p("1 lakh people plus 2") is None
    assert p("million plus million") is None
    assert p("what is 5+3")["expression"] == "5+3"
    assert p("5 plus 3")["expression"] == "(5)+(3)"


def test_hindi_currency_asks_honest_live_rate():
    for text, amount, frm, to in [
            ("100 rupaye dollar mein", "100", "rupees", "dollars"),
            ("सौ रुपये कितने डॉलर", "100", "rupees", "dollars"),
            ("100 dollar rupaye mein", "100", "dollars", "rupees"),
            ("सौ डॉलर कितने रुपये", "100", "dollars", "rupees"),
            ("ek lakh rupaye dollar mein", "100000", "rupees",
             "dollars"),
            ("one hundred rupees in dollars", "100", "rupees",
             "dollars"),
            ("100 रुपये डॉलर में", "100", "rupees", "dollars"),
            ("सौ यूरो कितने रुपये", "100", "euros", "rupees")]:
        assert p(text) == {"command": "currency_live_rate",
                           "amount": amount, "from": frm,
                           "to": to}, text
    # Weight pound is not currency pound.
    assert p("5 kilo kitne pound")["command"] == "convert"
    assert p("hello dollar mein") is None


def test_hindi_unit_asks():
    for text, converted in [
            ("पाँच किलोमीटर कितने मील", "5 kilometre to mile"),
            ("पाँच किलो कितने पाउंड", "5 kg to pound"),
            ("दस लीटर कितने गैलन", "10 litre to gallon"),
            ("सौ सेंटीमीटर कितने इंच", "100 centimetre to inch"),
            ("सैंतीस डिग्री सेल्सियस फारेनहाइट में",
             "37 celsius to fahrenheit"),
            ("37 degree celsius kitne fahrenheit",
             "37 celsius to fahrenheit"),
            ("5 kilo gram mein", "5 kilo to gram"),
            ("पाँच किलो ग्राम में", "5 kg to gram"),
            ("दस टन कितने किलो", "10 tonne to kg"),
            ("दो क्विंटल कितने किलो", "2 quintal to kg"),
            ("एक तोला कितने ग्राम", "1 tola to gram"),
            ("five kilometres in miles", "5 kilometres in miles")]:
        result = p(text)
        assert result is not None and result["command"] == "convert" \
            and result["text"] == converted, (text, result)
    assert p("ek mahine me kitne din") is None


def test_million_scales_sheet_analyze_documents():
    for text, value in [("1 million", 10**6),
                        ("1.5 million", 1.5 * 10**6),
                        ("2 billion", 2 * 10**9),
                        ("1 trillion", 10**12),
                        ("one million", 10**6),
                        ("dedh million", 1.5 * 10**6)]:
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
    assert _parse_number("10k") is None  # bare k still unguessed
    ds = parse_csv("नाम,राशि\nराम,1 million\nगीता,2 million")
    assert ds.columns[1].kind == "numeric"
    for text, span in [("Budget is 1 million rupees.",
                        "1 million rupees"),
                       ("Budget ₹1 million hai", "₹1 million"),
                       ("one million rupees", "one million rupees"),
                       ("1 arab rupaye", "1 arab rupaye"),
                       ("एक अरब रुपये", "एक अरब रुपये"),
                       ("₹1 arab", "₹1 arab"),
                       ("dedh arab rupaye", "dedh arab rupaye"),
                       ("डेढ़ अरब रुपये", "डेढ़ अरब रुपये"),
                       ("2 billion dollars", "2 billion dollars")]:
        assert span in [s[2] for s in _money_spans(text)], text
    # Million as a plain quantity is not money in documents.
    assert _money_spans("2 million people attended") == []
    assert _money_spans("one million people") == []
