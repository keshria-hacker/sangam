"""P51B125-C pins: Settings one-place search, Design Current/reset,
draft/save truth (probe-verified 52/52, both widths).

At base, words typed while a Save was in flight were marked saved
and lost on a category switch; a saved profile showed untrimmed
spaces; customize/customise/speaker found nothing, 'mic' led with
Microsoft 365, and one-word category names (Appearance, Writing)
found only a fraction of their places.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "mainfiles/frontend/js/features/settings"
PAGE = (SETTINGS / "settings_page.js").read_text(encoding="utf-8")
PROFILE = (SETTINGS / "preferences_section.js").read_text(encoding="utf-8")


def test_save_success_only_clears_what_was_sent():
    # Values are captured at the Save press, not at the toast.
    assert "pendingSave = { host, values: new Map(" in PAGE
    assert "draftFields(host).map((el) => [el, fieldValue(el)])" in PAGE
    # A field edited during the save stays touched against the sent
    # value; an untouched field clears.
    assert "state.baseline.set(el, sent);" in PAGE
    assert "if (fieldValue(el) === sent) state.touched.delete(el);" in PAGE
    assert "else state.touched.add(el);" in PAGE
    assert "pendingSaveHost" not in PAGE


def test_saved_profile_shows_stored_words_without_overwriting():
    assert "const sent = {" in PROFILE
    assert "el.value === sent[key]" in PROFILE
    assert "saved[key] !== 'photo'" in PROFILE
    assert "el.value = saved[key];" in PROFILE


def test_everyday_words_reach_their_one_place():
    assert "customize customise personalize personalise" in PAGE
    assert "speaker speakers sound volume" in PAGE
    # An exact word in the terms outranks a prefix of a different
    # label word ('mic' -> Voice, not Microsoft 365).
    assert "(hit(label, true) ? 7 : hit(terms, true) ? 6" in PAGE
    assert ": hit(label) ? 5 : hit(desc, true) ? 4" in PAGE


def test_one_word_category_name_finds_that_category():
    assert "words.length === 1 && words[0] === qwords[0]" in PAGE
    # Multi-word full names keep the 121-C behaviour, deduped.
    assert "qwords.every((w) => words.includes(w))" in PAGE
    assert "def.category === namedCategory.id" in PAGE
    assert "section.category === namedCategory?.id" in PAGE
