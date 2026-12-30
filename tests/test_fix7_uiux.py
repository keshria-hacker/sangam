"""FIX7-UIUX pins: measured contrast, targets, landmarks, plain words.

Black-box evidence: tests/e2e/probe_fix7_uiux.py (36 screens light+dark
contrast sweep, Tab walk, palette trap, text-spacing, touch targets).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURFACES = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")  # RBA-F
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def _lum(hexv):
    h = hexv.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def test_placeholder_uses_aa_token_not_browser_grey():
    # Browser default #757575 measured 4.38/3.48 light, 3.26/2.84 dark.
    assert "::placeholder{color:var(--text-tertiary);opacity:1;}" in CSS
    # tertiary token itself is AA on the sunken field ground, both themes
    assert _ratio("#5C5344", "#E9DFCB") >= 4.5   # light tertiary/sunken
    assert _ratio("#B0A58F", "#353027") >= 4.5   # dark tertiary/sunken


def test_field_boundaries_reach_nontext_contrast():
    assert "color-mix(in srgb,var(--text-tertiary) 60%,var(--border))" in CSS


def test_auth_primary_targets_44():
    assert ".auth-submit{min-height:44px;}" in CSS
    assert ".auth-forgot-link .auth-link-btn{min-height:44px;" in CSS  # P51B22-C dead dup removed


def test_format_pill_hit_halo_and_format_bar_targets():
    assert "[data-format-toggle].pill-control::after" in CSS
    assert "inset:-8px 0" in CSS
    assert ".format-bar-btn{min-width:44px;min-height:44px;}" in SURFACES


def test_skip_link_no_page_height_travel():
    assert ".skip-link{top:10px;transform:translate(-50%,-300%);min-height:44px;" in CSS  # FIX9 seam: 44px floor added
    assert ".skip-link:focus{transform:translate(-50%,0);}" in CSS


def test_landmarks_named_and_welcome_has_h1():
    assert 'aria-label="Chats and profile"' in HTML
    assert 'aria-label="Details panel"' in HTML
    assert '<h1 class="auth-welcome-greeting" id="authWelcomeGreeting">' in HTML
    settings = (ROOT / "mainfiles/frontend/js/features/settings"
                / "settings_page.js").read_text(encoding="utf-8")
    assert '<aside class="sp-sidebar" aria-label="Settings list">' in settings


def test_diagram_preview_named_for_screen_readers():
    js = (ROOT / "mainfiles/frontend/js/features/create/diagrams.js").read_text(encoding="utf-8")
    # FIX40-C: region, not img — role=img swallowed the error and
    # import-findings text rendered inside the preview.
    assert 'role="region" aria-label="Diagram preview.' in js


def test_voice_plain_words_and_rebind_label_in_name():
    voice = (ROOT / "mainfiles/frontend/js/features/voice/studio.js").read_text(encoding="utf-8")
    assert "synthesize" not in voice.split("placeholder=")[1].split('"')[1]
    assert "Type the words to hear them spoken" in voice
    shortcuts = (ROOT / "mainfiles/frontend/js/features/settings"
                 / "shortcuts.js").read_text(encoding="utf-8")
    assert "— rebind ${escapeHtml(action.label)}" in shortcuts


def test_browser_chrome_follows_theme():
    assert '<meta name="theme-color" content="#FAFAF8">' in HTML
    appearance = (ROOT / "mainfiles/frontend/js/features/settings"
                  / "appearance.js").read_text(encoding="utf-8")
    assert "meta[name=\"theme-color\"]" in appearance


def test_body_text_tokens_aa_on_all_grounds():
    light_bg = ["#F3EDE0", "#F8F3E8", "#FCF9F1", "#E9DFCB"]
    for fg in ["#262019", "#5C5344"]:
        assert all(_ratio(fg, bg) >= 4.5 for bg in light_bg), fg
    dark_bg = ["#1C1A17", "#23201B", "#2A2620", "#353027"]
    for fg in ["#EFE7D8", "#B4AA97", "#B0A58F"]:
        assert all(_ratio(fg, bg) >= 4.5 for bg in dark_bg), fg
