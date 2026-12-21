"""P51B86-C pins: measured premium UI/settings/customization.

Full crawl (1280+390, every category/group) after P51B85 found:
ready looks ~2,800px down below 124 design controls (hint promised
"pick a ready look" first), preview/accent/saved themes similarly
buried, a prose-clamp "Show details" above Mode, design-group and
artwork sub-group labels at the wrong heading level, and search
substring noise ("reset" -> six presets via p-reset, "sound" ->
voice typing, "delete" -> analytics rows, "cost" -> image width
via "width cap").
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
TT = (FE / "js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
SCHEMA = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
ART = (FE / "js/features/settings/artwork_section.js").read_text(encoding="utf-8")


def _node(expr):
    out = subprocess.run(
        ["node", "--input-type=module", "-e", expr],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_design_order_ready_looks_first():
    order = [TT.index(x) for x in (
        "<div data-preset-gallery>", "data-studio-preview",
        "<div data-saved-themes>", "data-accent-section",
        "<div data-design-groups>", "data-tabbar-section",
        "data-token-editor")]
    assert order == sorted(order)


def test_heading_hierarchy():
    assert '<h4 class="sp-section-subtitle">Ready looks</h4>' in TT
    assert '<h4 class="design-group-label">' in TT
    assert '<h4 class="artwork-group-title">' in ART
    assert '<h3 class="artwork-group-title">' not in ART


def test_search_word_start_not_substring():
    assert _node(
        "import {matchesSettingsQuery as m} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(m('reset',['Minimal preset','workspace defaults']),"
        "m('reset',['Reset design to Sangam default']),"
        "m('notif',['Notification sound']),"
        "m('wi-fi',['Allow devices on my Wi-Fi (LAN mode)']))"
    ) == "false true true true"


def test_synonyms_narrowed_and_reset_findable():
    assert "sound: ['notification']" in SCHEMA
    assert "delete:" not in SCHEMA  # matched Privacy category label
    assert "'cap'" not in SCHEMA[SCHEMA.index("const SEARCH_SYNONYMS"):
                                 SCHEMA.index("export function searchSettings")]
    assert "['Reset design to Sangam default'" in PAGE
    assert "'[data-appearance-reset-all]'" in PAGE
    assert "delete remove erase" in PAGE  # Data overview terms
