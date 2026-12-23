"""P51B115-C pins: Settings self-organized re-probe.

Headingless schema rows, All-models order, exact/category search
ranking, ArrowUp/Escape search journey, Reset tab/truth, and the
back-to-search-results way home.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "mainfiles/frontend/js/features/settings/settings_page.js").read_text(encoding="utf-8")


def test_every_row_block_has_a_plain_heading():
    for heading in ("Notification switches", "Opening choices",
                    "Other model choices", "How replies are written",
                    "Speaking & listening", "Memory & uploads",
                    "Web search choices", "Agent limits & approvals",
                    "Data choices", "LAN access switches"):
        assert heading in PAGE
    assert "ROW_HEADINGS[" in PAGE


def test_all_models_default_first_and_hints_name_contents():
    assert "activeGroup[activeCategory] === 'catalog'" in PAGE
    assert "opening & about" in PAGE
    assert "local models, and which model answers" in PAGE
    assert "Pair a phone on your Wi-Fi, and LAN access." in PAGE


def test_search_exact_name_and_category_word_rank_first():
    assert "(label || '').toLowerCase() === query.toLowerCase() ? 2 : 0" in PAGE
    assert "catLabel(category).toLowerCase().split(/[^a-z0-9]+/)" in PAGE
    # Every result kind carries its category into the score.
    assert PAGE.count("section.category)"), PAGE.count("section.category)")
    assert "def.description, def.category" in PAGE


def test_search_keyboard_journey_and_way_back():
    assert "backQuery = query; showCategory(section.category" in PAGE
    assert "Back to search results for" in PAGE
    assert "event.key === 'Escape'" in PAGE
    assert "document.activeElement !== first" in PAGE
    # Manual navigation clears the way-back chip.
    assert "backQuery = ''; showCategory(c.id)" in PAGE


def test_reset_only_a_tab_stop_when_changed_and_tells_truth():
    assert "resetBtn.tabIndex = isChanged(def) ? 0 : -1;" in PAGE
    assert "btn.tabIndex = isChanged(def) ? 0 : -1;" in PAGE
    assert "Already at default" in PAGE
    assert "is already at its default." in PAGE
