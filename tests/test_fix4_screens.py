"""FIX4-SCREENS-CLS static pins: measured CLS reserves stay in place."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
KN = (ROOT / "mainfiles/frontend/js/features/knowledge/knowledge.js").read_text(encoding="utf-8")
HOME = (ROOT / "mainfiles/frontend/js/features/home/home.js").read_text(encoding="utf-8")


def test_mobile_composer_controls_reserve():
    assert ".composer-controls{min-height:5.875rem" in CSS


def test_knowledge_tabs_reserve_rendered_and_removed():
    assert 'class="kn-tabs-reserve"' in KN
    assert "querySelector('.kn-tabs-reserve')?.remove()" in KN
    assert ".kn-tabs-reserve{height:2.5rem;}" in SURFACES


def test_loading_state_reserves():
    for sel in ("#secCatalog:has(>p:only-child)",
                "[data-email-list]:has(>p:only-child)",
                "[data-about-body]:has(>p:only-child)",
                "#needsYou:has(>p:only-child)",
                "#liveRuns:has(>p:only-child)",
                "#wfList:has(>p:only-child)",
                "#libMyPrompts:has(>.loading:only-child)",
                "#engList:has(>p:only-child)"):
        assert sel in CSS + SURFACES, sel


def test_settled_height_reserves():
    assert "[data-night-scheduler]{min-height:2.4rem;}" in CSS
    assert "#homeEveryday{min-height:30.4rem;}" in CSS


def test_home_needs_attention_empty_state_stays_visible():
    assert "Nothing needs your attention right now." in HOME
    assert "suggSection.hidden = suggEmpty" not in HOME
