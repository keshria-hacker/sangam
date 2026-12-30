"""P51B76-A: general stretched-scale dictation normalisation.

Batches 63-75 enumerated one elongation at a time; the next stretch
(or one in a different position) still stayed words beside "dedh"
(probed before fix: dedh laaaakh / haaaazaar / karorrrrrrrrrr /
shankhhh all unchanged). Any scale skeleton with a letter run >=3
now normalises to its canonical word, backend + browser mirror.
Bare canonical words still stay words; non-scale stretched words
and short forms (neela) are untouched by the new rule.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_bytes()


def test_general_stretched_scales_convert():
    from backend.voice.dictation_cleanup import clean_dictation

    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    # Next elongation beyond the B75 enumeration:
    assert t("dedh hajjaaaaaaaaaaaaarrrrrrrrrrrrr") == "1500"
    assert t("dedh laakhkhaaaaaaaaaaaaa") == "150000"
    assert t("dedh arrabbbbaaaaaaaaaaaaa") == "1500000000"
    assert t("dedh kharrabbbbaaaaaaaaaaaaa") == "150000000000"
    assert t("dedh neelllllaaaaaaaaaaaaa") == "15000000000000"
    assert t("dedh paddmmaaaaaaaaaaaaaaa") == "1500000000000000"
    # Stretch in a different position than ever enumerated:
    assert t("dedh haaaazaar") == "1500"
    assert t("dedh laaaakh") == "150000"
    assert t("dedh karorrrrrrrrrr") == "15000000"
    assert t("dedh crorrrre") == "15000000"
    assert t("dedh shankhhh") == "150000000000000000"
    assert t("saadhe paanch laaaakh") == "550000"


def test_no_regression_bare_and_non_scale():
    from backend.voice.dictation_cleanup import clean_dictation

    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh hazaar") == "1500"
    assert t("dedh mahaashankh") == "15000000000000000000"
    assert t("hazaar") == "Hazaar"  # bare stays a word
    assert t("paanch lakh rupaye") == "Paanch lakh rupaye"
    assert t("neela rang") == "Neela rang"  # short form untouched
    assert t("helllo dost") == "Helllo dost"  # non-scale untouched
    # Bare stretched stays verbatim (B63-B75 contract, fraction-only fix):
    assert t("paanch arrabbbbaaaaaaaaaaaaa rupaye") == (
        "Paanch arrabbbbaaaaaaaaaaaaa rupaye")


def test_browser_mirror_present_and_clean():
    assert b"P51B76-A" in CTRL
    assert b"\x08" not in CTRL  # no backspace bytes in mirror
    assert b"\n    replace(/" not in CTRL  # no dot-less mirror line
