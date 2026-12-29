"""FIX10-UI pins: filled-state / ARIA-integrity / settings-truth hunt.

Black-box evidence: tests/e2e/probe_fix10_ui.py (ARIA integrity all 36
screens, accent presets x themes, code-theme mismatch, largest font +
roomy density, filled long-content chat, many tabs, dialogs at 320px,
composer/toast/offline stress).
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _lum(hex_color):
    h = hex_color.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_filled_message_controls_44px_on_touch():
    # Measured 32px tall at 360px touch: Copy table / Download CSV /
    # Copy code / Wrap / Line numbers / Download code. Empty-screen
    # sweeps never see them; they only exist inside a filled message.
    block = CSS.split("FIX10-UI */", 1)[1]  # P51B89-C: marker shortened, rules intact
    assert ".copy-code-btn,.code-block-controls button{min-height:44px;}" in block
    assert ".slide-thumb-move button{min-width:44px;min-height:44px;}" in block
    assert 'input[type="range"]{min-height:44px;}' in block


def test_explicit_code_theme_choice_wins():
    # Was: token overrides always followed the app theme, so choosing
    # GitHub light in the dark app still painted a dark code block
    # (measured rgb(23,21,18)) and GitHub dark in light a light one.
    assert 'body[data-code-theme="github"]{' in CSS
    assert 'body[data-code-theme="github-dark"]{' in CSS
    # Header/button text re-pointed so it stays AA on the flipped ground.
    assert ('body[data-code-theme="github"] .code-block{\n'
            '  --text-primary:#262019;') in CSS
    assert ('body[data-code-theme="github-dark"] .code-block{\n'
            '  --text-primary:#EFE7D8;') in CSS
    # Syntax tokens AA on the flipped code ground, both palettes.
    for token in ("#B4233A", "#032f62", "#005cc5", "#57606A", "#6f42c1",
                  "#9A4A08"):
        assert _contrast(token, "#F1EAD9") >= 4.5, token
    for token in ("#ff7b72", "#a5d6ff", "#79c0ff", "#8b949e", "#d2a8ff",
                  "#ffa657"):
        assert _contrast(token, "#171512") >= 4.5, token
    # Header text on flipped grounds.
    assert _contrast("#5C5344", "#F1EAD9") >= 4.5
    assert _contrast("#B0A58F", "#171512") >= 4.5


def test_expanded_controls_name_what_they_control():
    # Measured 32 aria-expanded controls with no aria-controls on the
    # empty sweep alone (More sections x3 hubs, Skills Preview,
    # Knowledge sources, Format), plus filled-state ones (message
    # More menu, editor History/Contents/Review, sheet rule panels,
    # tab-picker All features, runs/security downloads).
    section_tabs = read("js/shared/section_tabs.js")
    assert "moreBtn.setAttribute('aria-controls'" in section_tabs
    library = read("js/features/library/library.js")
    assert "previewCtl.setAttribute('aria-controls', detail.id)" in library
    fmt = read("js/features/composer/format_toolbar.js")
    assert "toggle.setAttribute('aria-controls', bar.id)" in fmt
    assert 'id="sourcesBtn" aria-controls="notebookSourcePicker"' in HTML
    # The picker panel exists (hidden) before first open, so the
    # reference never dangles.
    assert 'id="notebookSourcePicker" hidden' in HTML
    message_view = read("js/features/chat/message_view.js")
    assert "trigger.setAttribute('aria-controls', menu.id)" in message_view
    hub = read("js/features/create/hub.js")
    assert 'id="ceVersions" aria-expanded="false" aria-controls="ceVersionsMenu"' in hub
    assert 'aria-controls="ceDocOutline"' in hub
    assert 'aria-controls="ceChangeReview"' in hub
    sheet = read("js/features/create/spreadsheet.js")
    assert "btn.setAttribute('aria-controls', panel.id)" in sheet
    tabs = read("js/features/tabs/tabs.js")
    assert 'aria-controls="tabPickerOthers"' in tabs
    assert 'aria-controls="browser-downloads-' in read("js/features/runs/runs.js")
    assert 'aria-controls="security-downloads-' in read(
        "js/features/security/security.js")


def test_required_fields_marked_before_submit():
    # 22 required fields measured with no visible required mark; the
    # surface pass marks the label (aria-hidden asterisk, the required
    # attribute already speaks) or the name on label-less forms.
    surface = read("js/shared/surface.js")
    assert "function fixRequiredMarks(root)" in surface
    assert "fixRequiredMarks(root);" in surface
    assert "mark.className = 'sg-required-mark'" in surface
    assert "`${name} (required)`" in surface
    assert ".sg-required-mark{color:var(--danger);font-weight:600;}" in CSS


def test_notebook_picker_uses_sangam_tokens():
    # Inline style carried a foreign token (--hatch-widget-border,
    # fallback #444) and hardcoded radius/padding.
    chat = read("js/features/chat/chat.js")
    assert "hatch-widget" not in chat
    assert "panel.className = 'nb-source-picker'" in chat
    assert ".nb-source-picker{border:1px solid var(--border);" in SURFACES


def test_search_files_button_type_explicit():
    files = read("js/features/knowledge/files.js")
    # FIX13-UIDOCS: submit renamed "Search" (input keeps the
    # "Search files" name); type stays explicit.
    assert ('<button class="btn-secondary" type="submit" '
            'aria-label="Search files now">Search</button>') in files


def test_no_foreign_tokens_in_frontend():
    # The picker was the only hatch-widget token in shipped frontend.
    offenders = []
    for path in FE.rglob("*"):
        if (path.suffix in (".js", ".css", ".html")
                and "vendor" not in path.parts
                and "hatch-widget" in path.read_text(
                    encoding="utf-8", errors="ignore")):
            offenders.append(path.relative_to(FE).as_posix())
    assert offenders == []


def test_accent_presets_exist_for_both_themes():
    # Probe measured every accent x theme leaf-contrast clean; pin the
    # token blocks the measurement relied on.
    for accent in ("blue", "teal"):
        assert f'[data-accent="{accent}"]' in CSS
    assert re.search(r'--accent:#8A4B12|--swatch-color:#8A4B12', CSS)
