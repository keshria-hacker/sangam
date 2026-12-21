"""P51B23-C: cross code theme carries every token, copied check
shows success green.

Measured before (probe_p51b23_c_ui, 707/803): with an explicit code
theme opposite the app theme, the flip rules changed text tokens
only — Theme Studio code preview 1.92-2.41:1, Run accent and the
focus ring inside the code ground 1.26-2.53, success 1.90-2.47;
and the copy button's copied state never showed at all (JS never
added the class, and the later toolbar rule had equal specificity
and won over .copy-code-btn.copied). After: probe 803/803 across
light/dark/oled/contrast x both code themes x every accent, first
load 454,413 / 455,000 B gz (two stale CSS comments reclaimed).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
MARKDOWN = (ROOT / "mainfiles/frontend/js/shared/markdown.js").read_text(
    encoding="utf-8")


def test_cross_code_theme_flips_success_focus_accent():
    # Dark/oled app + light code: light-ground values, accent-soft
    # mixed 40% toward ink so every accent keeps its hue at AA.
    assert "--success:#176324;--danger:#A02C2C;--warning:#7F4F12;--border:#DFD3BC;--border-strong:#C4B28F;--focus-ring:var(--text-primary);" in CSS
    assert "--accent-soft:color-mix(in srgb,var(--accent)40%,#262019);" in CSS
    # Light app + dark code: dark-ground values, mixed toward chalk.
    assert "--success:#54C07E;--danger:#F07F7F;--warning:#E2A13E;--border:#3D382E;--border-strong:#554E3E;--focus-ring:var(--text-primary);" in CSS
    assert "--accent-soft:color-mix(in srgb,var(--accent)40%,#EFE7D8);" in CSS


def test_studio_code_preview_follows_code_ground():
    # Was text-secondary (app theme) on the code ground: 1.92-2.41
    # cross-theme. The syntax colour flips with the code theme.
    assert (".studio-preview-code{background:var(--code-block-bg); "
            "color:var(--hljs-color);") in CSS


def test_copied_check_actually_shows_success():
    # JS adds/removes the class with the check icon...
    assert "copyBtn.classList.add('copied');" in MARKDOWN
    assert "copyBtn.classList.remove('copied');" in MARKDOWN
    # ...and the rule outranks the later toolbar colour rule.
    assert ".code-block-controls .copy-code-btn.copied{color:var(--success);}" in CSS
    assert "\n.copy-code-btn.copied{" not in CSS
