"""FIX46-J pins: reference UI libraries Part 2 (2026-12-19).

Mechanism-only adaptations in lazy surfaces.css (first-load pin
untouched); verification table in docs/planning/fix46/FIX46-J.md.
No upstream code, assets, names or branding inside Sangam UI;
paid/murky kits (Craftwork, Skiper premium) study-only.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SECTION = SURF[SURF.index("/* FIX46-J reference UI libraries"):]


def test_css_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", SURF, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_approval_transparent_and_numbers_tabular():
    # Tool approval sits on the background like the reply itself:
    # hairline strip, no filled box (transparent-output order).
    assert ".approval-strip{background:transparent;}" in SECTION
    # Context/usage/elapsed/citation numbers never jitter.
    assert ".composer-usage,.token-counter,.think-elapsed," \
        ".citation-badge{" in SECTION
    assert "font-variant-numeric:tabular-nums;" in SECTION


def test_suggestion_chips_read_in_full():
    # A truncated suggestion is a mystery button: chips wrap.
    assert "max-width:min(420px,85vw);white-space:normal;" in SECTION
    assert "text-overflow:clip;" in SECTION
    assert ".chat-followup-chip:disabled{opacity:.55;" in SECTION
    assert ".chat-followup-chip:active{transform:translateY(1px);}" \
        in SECTION


def test_keyboard_and_caret_states():
    assert ".tool-call summary:focus-visible{" in SECTION
    assert ".file-chip-remove:focus-visible{" in SECTION
    # P51B123-I: caret is a foreground mark, takes --accent-text so a
    # pale/black custom accent never hides the typing caret.
    assert ".composer-textarea{caret-color:var(--accent-text);}" in SECTION
    assert "background:rgba(var(--accent-rgb),.28);" in SECTION


def test_citation_titles_wrap_on_phones():
    assert "@media (max-width:640px){" in SECTION
    assert ".citation-title{white-space:normal;" in SECTION


def test_reduced_motion_stream_cursor_still():
    assert "@media (prefers-reduced-motion:reduce){" in SECTION
    assert ".stream-cursor{animation:none;opacity:.7;}" in SECTION
    assert ".chat-followup-chip:active{transform:none;}" in SECTION


def test_no_kit_branding_in_frontend():
    names = ("craftwork", "react bits", "reactbits", "dice ui",
             "diceui", "kokonut", "coss ui", "base ui", "skiper")
    for path in FE.rglob("*"):
        if path.suffix in (".css", ".js", ".html") and \
                "vendor" not in path.parts:
            text = path.read_text(errors="ignore",
                                  encoding="utf-8").lower()
            for name in names:
                assert name not in text, (name, path)
