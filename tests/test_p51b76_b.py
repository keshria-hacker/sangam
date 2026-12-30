"""P51B76-B: Hindi/documents defects probed before fix.

- गुना/जोड़ो spellings fell through (गुणा/jama worked).
- Money operands (₹500 jama ₹300, 500 rupaye ghata …,
  पाँच सौ रुपये जमा …) fell through.
- arab/kharab/neel/padma/shankh (अरब…शंख) were #VALUE!/text
  in sheet+Analyze and fell through in instant commands;
  "2 kharab" must not read as 2k.
- Trailing "500 ₹" was #VALUE!/text.
- मुझे/mujhe title-final reminder fell through.
- Email no-send-setup error was SMTP jargon (plain now);
  sending still needs an explicit confirmed draft send.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.data_analysis import _parse_number, parse_csv  # noqa: E402
from backend.instant_commands import parse_instant_command as p  # noqa: E402
from backend.spreadsheet import _indian_number  # noqa: E402


def test_guna_jodo_spellings():
    assert p("दस गुना पाँच")["expression"] == "10*5"
    assert p("10 गुना 5")["expression"] == "10*5"
    assert p("दस जोड़ो पाँच")["expression"] == "10+5"
    assert p("das jodo paanch")["expression"] == "10+5"
    assert p("teen sau aur do sau jodo")["expression"] == "300+200"


def test_money_operands():
    assert p("₹500 jama ₹300")["expression"] == "500+300"
    assert p("₹1,00,000 जमा ₹50,000")["expression"] == "100000+50000"
    assert p("500 rupaye ghata 200 rupaye")["expression"] == "500-200"
    assert p("पाँच सौ रुपये जमा तीन सौ रुपये")["expression"] == "500+300"
    assert p("₹ jama ₹") is None


def test_arab_scales_all_surfaces():
    for text, value in [("1 arab", 10**9), ("1 अरब", 10**9),
                        ("2 kharab", 2 * 10**11), ("2 खरब", 2 * 10**11),
                        ("1 neel", 10**13), ("500 ₹", 500.0),
                        ("dedh arab", 1.5 * 10**9), ("ek arab", 10**9)]:
        assert _parse_number(text) == value, text
        assert _indian_number(text) == value, text
    assert _parse_number("10k") is None  # bare k still unguessed
    assert _indian_number("10k rupees") == 10_000
    assert p("ek arab jama ek arab")["expression"] == \
        "1000000000+1000000000"
    assert p("1 arab jama 1 arab")["expression"] == \
        "1000000000+1000000000"
    ds = parse_csv("नाम,राशि\nराम,\"₹1,00,000\"\nगीता,1 arab")
    assert ds.columns[1].kind == "numeric"


def test_mujhe_title_final_reminder():
    for text, title in [("मुझे कल 9 बजे दूध याद दिलाओ", "दूध"),
                        ("mujhe kal 9 baje doodh yaad dilao", "doodh")]:
        r = p(text)
        assert r["command"] == "reminder" and r["title"] == title
        assert r["due"] == {"kind": "day_at", "day": "tomorrow",
                            "hour": 9, "minute": 0}
    assert p("कल सुबह 9 बजे याद दिलाओ") is None  # title-less refuses


def test_email_plain_no_setup_words():
    src = (Path(__file__).resolve().parents[1]
           / "mainfiles/backend/email_inbox.py").read_text(encoding="utf-8")
    assert "SMTP is not configured" not in src
    assert "Sending is not set up for this account" in src
