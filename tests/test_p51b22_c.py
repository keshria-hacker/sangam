"""P51B22-C: artwork ground text clears AA, last of the saved look
paints first, long banner cannot push the composer off-screen.

Measured before (probe_p51b22_c_ui, 463/547): over worst-case
artwork at strength 1 the 72% scrim left light-theme accent text
(links) at 3.86-4.18:1, dark ground tertiary at 4.43, status text
at 4.13-4.45 and the banner focus ring at 2.94-2.97; the user
bubble's 16% accent mix put dark secondary at 3.94-4.16; a long
announcement banner at max look on a 280px fold pushed Send to
y=1137 (off-screen); true first paint (app bundle delayed) flashed
defaults for browser theme-color, code theme, custom fonts, custom
tokens, custom CSS, the announcement banner and scene artwork.
After: probe all-pass (see P51B22-C.md), first load 454,810 /
455,000 B gz (dead rules + whole comments reclaimed the bytes).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
APPEARANCE = (ROOT / "mainfiles/frontend/js/features/settings/"
              "appearance.js").read_text(encoding="utf-8")


def test_artwork_ground_text_clears_aa():
    # Scrim 78% (was 72%) in both scopes; links take the text-safe
    # accent variant; user-bubble accent mix 7% (was 16%).
    assert CSS.count("color-mix(in srgb,var(--bg-base) 78%,transparent)") == 4
    assert "color-mix(in srgb,var(--bg-base) 72%,transparent)" not in CSS
    # P51B122-I: accent-soft still failed for custom accents
    # (yellow soft ~1.9:1); links now take the guarded accent-text.
    assert "a{color:var(--accent-text);}" in CSS
    assert ("background:color-mix(in srgb,var(--accent) 7%,"
            "var(--user-bubble));") in CSS


def test_long_banner_cannot_push_composer_off_screen():
    assert ("max-height:25dvh;overflow-y:auto;overflow-wrap:anywhere}"
            in CSS)


def test_last_of_saved_look_paints_first():
    # Browser chrome colour + code theme follow the saved theme.
    assert "meta[name=\"theme-color\"]" in INDEX
    assert "eff==='light'?'#F3EDE0':eff==='oled'?'#000000':'#1C1A17'" \
        in INDEX
    assert "'js/vendor/highlight/'+ct+'.min.css'" in INDEX
    # Custom fonts (same safe-name rule as appearance.js).
    for key in ("customFontFamily", "displayFontFamily",
                "monoFontFamily"):
        assert key in INDEX
    # Explicit custom tokens only, value-screened; custom CSS with
    # the same dangerous-pattern mirror as appearance.js.
    assert "JSON.parse(s.customThemeTokens||'{}')" in INDEX
    assert "r.style.setProperty(n,v)" in INDEX
    assert "st.id='sangam-custom-css'" in INDEX
    # Banner paints first (dismiss button still added at boot, so
    # exactly one); scene/god artwork from the resolved-variant
    # cache appearance.js writes, trusted only on id match.
    assert "bn.id='announcementBanner'" in INDEX
    assert "sangam:banner-dismissed" in INDEX
    assert "localStorage.getItem('sangam:bg-art')" in INDEX
    assert "bg[0]===s.chatBackground" in INDEX
    assert "localStorage.setItem('sangam:bg-art'" in APPEARANCE


def test_dead_rules_removed_not_regressed():
    # Later same-selector rules reasserted every property of these;
    # the surviving rules stay.
    assert CSS.count(".msg-reasoning details:hover{") == 1
    assert ".msg-reasoning details:hover{background:transparent;}" in CSS
    assert CSS.count(".code-document-status:empty{display:none;}") == 1
    assert CSS.count(".toast-container{top:60px;}") == 1
