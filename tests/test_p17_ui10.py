"""P17-UI10 round-10 pins: carried roving lists + toolbar roving.

Round 9 named but did not rove fit rows, distribution, calendar,
library drafts/MCP and tool servers, and poster/composer toolbar
roving was carried from round 8. Round 10 closes those, names the
published-page actions round 9 missed, gives the remaining load
errors a retry, and stops raw JSON reaching the user in the lead
report and the memory clean-up toast. Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_fit_rows_roving():
    fit = _read("js/features/create/fit.js")
    assert "syncRovingTabStops(cookbookOut, '[data-fit-action]')" in fit
    assert "syncRovingTabStops(hfOut, '[data-fit-action]')" in fit
    assert fit.count("data-fit-action") >= 5


def test_distribution_named_roving_and_retry():
    dist = _read("js/features/settings/distribution.js")
    for label in ("What changed in published page ${escapeHtml(p.title)}",
                  "Republish ${escapeHtml(p.title)}",
                  "Revoke published page ${escapeHtml(p.title)}"):
        assert f'aria-label="{label}"' in dist, label
    for sel in ("[data-pub-list]", "[data-emb-list]", "[data-eval-list]"):
        assert sel in dist
    assert "syncRovingTabStops(body.querySelector(sel), '[data-dist-action]')" in dist
    assert "data-dist-retry" in dist and 'role="alert"' in dist
    assert 'role="status">Loading sharing settings' in dist


def test_calendar_and_life_roving_and_retry():
    cal = _read("js/features/calendar/calendar.js")
    assert cal.count("syncRovingTabStops(body, '[data-cal-event]')") == 2
    assert "syncRovingTabStops(wrap, '[data-cal-sub-action]')" in cal
    assert "data-cal-retry" in cal and "data-cal-sub-retry" in cal
    life = _read("js/features/calendar/life.js")
    assert "syncRovingTabStops(listEl, '[data-life-action]')" in life
    assert "data-life-retry" in life
    assert 'role="status">Loading your lists' in life


def test_library_drafts_mcp_tools_roving_and_retry():
    lib = _read("js/features/library/library.js")
    assert "syncRovingTabStops(el, '[data-draft-action]')" in lib
    assert "syncRovingTabStops(mine, '[data-mcp-action]')" in lib
    assert "syncRovingTabStops(catalogueEl, '[data-mcp-action]')" in lib
    assert "data-mcp-mine-retry" in lib and "data-mcp-cat-retry" in lib
    tools = _read("js/features/library/tools.js")
    assert "syncRovingTabStops(body.querySelector('[data-servers]'), '[data-server-action]')" in tools
    assert "data-tools-retry" in tools


def test_poster_and_composer_toolbars_roving():
    poster = _read("js/features/design/poster-canvas.js")
    assert "data-poster-toolbar" in poster
    assert "syncRovingTabStops(bar, 'button')" in poster
    assert "syncRovingTabStops(list, 'button')" in poster  # layers
    assert "syncRovingTabStops(box, '.poster-swatch')" in poster
    assert "syncRovingTabStops(artworkBox, '[data-poster-art]')" in poster
    assert "data-poster-files-retry" in poster
    fmt = _read("js/features/composer/format_toolbar.js")
    assert "syncRovingTabStops(bar, '[data-format-action]')" in fmt


def test_no_raw_json_shown_to_user():
    hub = _read("js/features/agents/hub.js")
    assert "JSON.stringify(r.verdicts" not in hub
    assert "JSON.stringify(r.unmet_goals" not in hub
    kn = _read("js/features/knowledge/knowledge.js")
    assert "message: JSON.stringify(data)" not in kn
