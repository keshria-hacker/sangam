"""P51B78-A: bare JS dictation respellings removed (mirror parity).

Probed before fix on 3c5d73002: extracting every enumerated
variant from the JS bare-respelling block (213 tokens) and
running backend clean_dictation vs the extracted JS
cleanBrowserDictation in node, 212/213 bare forms diverged --
the backend keeps bare words verbatim (only fraction+scale
converts, B63-B77 contract) while JS canonicalised them, e.g.
"kharaab hai" (the real word for bad) -> "Kharab hai",
"karod rupaye" -> "Crore rupaye", "paadma hai" -> "Padma hai",
"maha shankh hai" -> "Mahaashankh hai". All fraction forms
agreed, but only via those bare lines. The bare lines are
deleted; the general skeleton rule (widened in both mirrors
for crora/croraa and shankhkhhaa-class forms, which only the
bare lines / enumerated lists covered) carries every fraction
form. After fix: 1,327 probed cases, 0 divergences.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_bytes()


def _t(s):
    from backend.voice.dictation_cleanup import clean_dictation

    return clean_dictation(s)["text"]


def test_bare_words_stay_verbatim():
    assert _t("kharaab hai") == "Kharaab hai"
    assert _t("karod rupaye") == "Karod rupaye"
    assert _t("paadma hai") == "Paadma hai"
    assert _t("shaankha hai") == "Shaankha hai"
    assert _t("maha shankh hai") == "Maha shankh hai"
    assert _t("hazar rupaye") == "Hazar rupaye"
    assert _t("crora hai") == "Crora hai"
    assert _t("paanch karod rupaye") == "Paanch karod rupaye"
    assert _t("neela rang") == "Neela rang"
    assert _t("helllo dost") == "Helllo dost"


def test_fraction_forms_still_convert():
    assert _t("dedh karod") == "15000000"
    assert _t("dedh crora") == "15000000"
    assert _t("dedh croraa") == "15000000"
    assert _t("dedh paadma") == "1500000000000000"
    assert _t("dedh shaankha") == "150000000000000000"
    assert _t("dedh shankhkhhaa") == "150000000000000000"
    assert _t("dedh maha shankh") == "15000000000000000000"
    assert _t("dedh maha shankhkhhaa") == "15000000000000000000"
    assert _t("dedh kharaab") == "150000000000"
    assert _t("dedh hazar") == "1500"
    assert _t("saadhe paanch karod") == "55000000"
    assert _t("paune do crora") == "17500000"
    assert _t("dedh lakh") == "150000"


def test_browser_mirror_bare_lines_gone():
    assert b"P51B78-A" in CTRL
    # The bare canonicalisation patterns themselves are deleted;
    # fraction forms go through the widened skeleton rule.
    assert b"\\bkaro[dr]\\b" not in CTRL
    assert b"\\bpaadma\\b" not in CTRL
    assert b"\\bmaha\\s?shankh\\b" not in CTRL
    assert b"c+r+o+r+[ae]*" in CTRL
    assert b"s+h+a+n+(?:k+h+)+a*" in CTRL
    assert b"\x08" not in CTRL
