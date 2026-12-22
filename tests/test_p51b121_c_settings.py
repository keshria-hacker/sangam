"""P51B121-C pins: Settings self-organized re-probe, rename truth.

The 120-H rename to "Models & providers" left visible notes pointing
at "Providers & routing", and typing a category's full name in
search found almost nothing of that category.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "mainfiles/frontend/js/features/settings"
PAGE = (SETTINGS / "settings_page.js").read_text(encoding="utf-8")
SCHEMA = (ROOT / "mainfiles/frontend/js/shared/settings_schema.js").read_text(encoding="utf-8")
CATALOGUE = (ROOT / "mainfiles/frontend/js/shared/i18n_catalogue.js").read_text(encoding="utf-8")


def test_twelve_categories_in_self_organized_order():
    block = SCHEMA.split("SETTING_CATEGORIES = [")[1].split("];")[0]
    labels = re.findall(r"label: '([^']+)'", block)
    assert labels == [
        "General", "Appearance", "Chat & Composer", "Writing",
        "Voice & Output", "Knowledge & Memory", "Research & Web",
        "Models & providers", "Agents & Safety", "Usage",
        "Privacy & Data", "Devices",
    ]
    assert '"cat_models": "Models & providers"' in CATALOGUE


def test_every_category_has_a_plain_hint():
    hints = PAGE.split("const CATEGORY_HINTS = {")[1].split("};")[0]
    for cat in ("general", "appearance", "chat", "writing", "voice_output",
                "models", "knowledge", "research", "agents", "usage",
                "devices", "privacy"):
        assert re.search(rf"\b{cat}: '[^']{{12,}}'", hints), cat
    assert "local models, and which model answers" in hints


def test_rename_truth_no_visible_old_category_name():
    for path in SETTINGS.glob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert "Providers &amp; routing" not in text, path.name
        assert "Providers & routing" not in text, path.name
    for name in ("preferences_section.js", "personalization_section.js"):
        assert "Settings › Models &amp; providers › All models" in (
            SETTINGS / name).read_text(encoding="utf-8"), name


def test_full_category_name_search_finds_that_category():
    assert "qwords.length >= 2" in PAGE  # P51B125-C adds exact one-word names
    assert "qwords.every((w) => words.includes(w))" in PAGE
    # The named category's own rows and sections join the results,
    # deduped against the ordinary matches (one place per setting).
    assert "def.category === namedCategory.id" in PAGE
    assert "section.category === namedCategory?.id" in PAGE
    assert "const seen = new Set(defs.map((def) => def.key));" in PAGE
    # Category bonus covers the full name, not only one word.
    assert "qwords.length === 1 && category" not in PAGE
    assert "catLabel(category).toLowerCase().split(/[^a-z0-9]+/)" in PAGE
    # Sections, then controls, then rows lead a category-name search.
    assert "kind(section.category, 0.6)" in PAGE
    assert "kind(section.category, 0.3)" in PAGE
    assert "kind(def.category, 0.15)" in PAGE
