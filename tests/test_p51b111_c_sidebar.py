"""P51B111-C: sidebar/search state tells the truth.

Measured at base 96ac47f66 (1280 + 390): archived view invisible and
uncounted, Clear filters left archived on, Escape stranded
"Searching…" while archived/filters were on, New chat kept the old
search view, no visible search-clear button, results unannounced,
active/pinned visual-only, dead arrows, IME Escape cleared search.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
JS = (ROOT / "mainfiles/frontend/js/features/sidebar/sidebar.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_search_has_visible_clear_and_live_status():
    assert 'id="searchChatsClear"' in HTML
    assert 'aria-label="Clear search"' in HTML
    assert 'id="chatHistoryStatus" class="sr-only" role="status"' in HTML
    assert ".sidebar-search-clear{" in CSS
    assert "@media (pointer:coarse){.sidebar-search-clear{min-width:44px" in CSS
    assert "conversation${allChats.length === 1 ? '' : 's'} shown" in JS
    assert "in archived chats" in JS


def test_archived_view_labelled_counted_and_clearable():
    assert "archivedLabel.textContent = 'Archived chats';" in JS
    assert "Object.keys(historyFilters).length + (archivedView ? 1 : 0)" in JS
    assert "Showing archived chats — filter chat history" in JS
    # Clear filters exits archived too; Filters never traps disabled.
    clear = JS[JS.index("[data-clear]"):]
    assert "archivedView = false;" in clear[:300]
    assert "&& !Object.keys(historyFilters).length && !archivedView;" in JS


def test_clearing_words_reruns_remaining_search():
    assert "function clearSearchQuery()" in JS
    assert "if (archivedView || Object.keys(historyFilters).length) searchHistory();" in JS
    assert "function resetHistoryView()" in JS
    # RAE-B wrapped the reset in a block (Back-place naming too).
    assert "if (started !== false) {\n      resetHistoryView();" in JS


def test_row_truth_and_keyboard():
    assert "item.setAttribute('aria-current', 'true')" in JS
    assert "isPinned ? 'Pinned.'" in JS
    assert "archivedView ? 'Archived chat.'" in JS
    assert "if (!target && key === 'ArrowUp' && index === 0)" in JS
    assert "elements.searchChats?.focus();" in JS


def test_ime_and_short_query_and_empty_rename():
    assert "if (event?.isComposing) return;" in JS
    assert "addEventListener('compositionend', scheduleSearch)" in JS
    assert "!event.isComposing && event.keyCode !== 229" in JS
    # IME Escape must not close the phone drawer either.
    assert "if (e.isComposing || e.keyCode === 229) return;" in JS
    assert "const shortQuery = Boolean(q && q.length < SEARCH_MIN_LENGTH);" in JS
    assert "Chat name cannot be empty" in JS
    assert "archived view is labelled" in DESIGN
    assert "visible clear button" in DESIGN
    assert "IME composing words are not a search" in DESIGN
