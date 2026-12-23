"""P51B120-C pins: Design your Sangam Current honesty + plain words.

A saved image-background look never claims Current (its link is
never captured), applying a saved theme asks before replacing
colours set by hand, and Design words/errors are plain with a
refused import marking the pasted words.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKENS = (ROOT / "mainfiles/frontend/js/features/settings"
          / "theme_tokens.js").read_text(encoding="utf-8")


def test_image_look_never_claims_current():
    body = TOKENS.split("function savedThemeIsCurrent")[1].split(
        "function renderSavedThemes")[0]
    assert "theme.look?.chatBackground !== 'image'" in body
    # Banner/message-box words honesty from P51B95-C stands.
    assert "!getSetting('announcementBanner')" in body
    assert "!getSetting('composerPlaceholder')" in body
    # Changing the image link elsewhere re-renders the marks.
    assert "'chatBackgroundImage'" in TOKENS


def test_saved_apply_asks_before_replacing_own_colours():
    body = TOKENS.split("[data-saved-apply]")[1].split(
        "[data-saved-duplicate]")[0]
    assert "colours you set yourself" in body
    assert "Save your current theme first" in body
    assert "if (!ok) return;" in body


def test_design_words_plain():
    for jargon in ("'override'", "(WCAG AA)", "Theme JSON",
                   "Reset all theme tokens", "Override ${",
                   "Download design tokens"):
        assert jargon not in TOKENS, jargon
    assert "own ${tokenCount(theme.tokens) === 1 ? 'colour' : 'colours'}" in TOKENS
    assert "Reset your own colours?" in TOKENS
    assert "Meaning colours" in TOKENS and "Code block" in TOKENS
    assert "text stays readable" in TOKENS


def test_theme_errors_plain_and_import_marks_words():
    assert "already uses that name. Pick another name." in TOKENS
    assert "Keep the name to 64 characters or fewer." in TOKENS
    assert "Sangam could not read that theme." in TOKENS
    tail = TOKENS.split("importThemeText(pasteInput.value);")[1][:400]
    assert "markInvalid(pasteInput)" in tail
