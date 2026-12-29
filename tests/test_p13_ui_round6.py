"""P13-UI6 round-6 pins: hierarchy, keyboard journeys, plain copy.

Fresh-eyes Chromium audit (empty + seeded, desktop + 390px, keyboard
trail, API-down) found: the surface layer re-promoting buttons a batch
had deliberately demoted (Automations showed three primaries again,
Media's empty-state CTA duplicated "Create job"), 42 calendar day
buttons / 123 Library switches / 19 Settings nav buttons each taking
a Tab stop, Agents showing four authored primaries, Knowledge naming
the same thing "MCP servers" and "Tool servers" in one sentence,
"backend" jargon (plus an unproven "secure connection" claim) on the
connection screens, and sub-32px comfort targets (Show details,
calendar Previous/Next, poster colour). Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_surface_never_promotes_beside_an_existing_primary():
    surface = _read("js/shared/surface.js")
    # Promotion is only for a screen with no main action at all; a
    # secondary authored beside another panel's primary stays quiet.
    assert "rootHasPrimary" in surface
    assert "if (primaries.length === 0 && !rootHasPrimary)" in surface


def test_calendar_month_grid_is_one_tab_stop():
    cal = _read("js/features/calendar/calendar.js")
    assert "syncCalendarTabStops" in cal
    assert "calendar-daynum" in cal
    for key in ("ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "Home", "End"):
        assert f"'{key}'" in cal, key


def test_library_switches_are_one_tab_stop():
    lib = _read("js/features/library/library.js")
    assert "syncSwitchTabStops" in lib
    for key in ("ArrowDown", "ArrowUp", "Home", "End"):
        assert f"'{key}'" in lib, key


def test_settings_nav_is_one_tab_stop_and_quick_links_named():
    page = _read("js/features/settings/settings_page.js")
    assert "syncCatsTabStops" in page
    # P51B84-SETTINGS: the "Most used" shortcut list repeated seven
    # sections already in the categories — gone. One nav list, so
    # nothing reads as a duplicate.
    assert "QUICK_LINKS" not in page and "sp-quick-link" not in page


def test_agents_has_one_primary():
    hub = _read("js/features/agents/hub.js")
    assert 'class="btn-secondary btn-sm" type="submit">Delegate' in hub
    assert 'class="btn-secondary btn-sm" type="button" data-create-agent' in hub
    polish = _read("js/features/polish/polish.js")
    assert 'class="btn-secondary btn-sm" type="button" data-gc-create' in polish
    assert 'class="btn-secondary btn-sm" type="button" data-gc-send' in polish
    # Seeded card actions stay quiet beside the header primary, and
    # the card meta line speaks plainly (no raw policy key / v1 / MCP).
    assert 'class="btn-secondary btn-sm" data-act="run"' in hub
    assert "Asks before changes" in hub and "Tool server on" in hub
    assert "· Version ${a.config_version" in hub


def test_knowledge_uses_one_plain_name_for_tool_servers():
    know = _read("js/features/knowledge/knowledge.js")
    assert "Tool servers are managed in Library." in know
    assert "MCP servers are managed" not in know


def test_connection_copy_is_plain_and_honest():
    auth = _read("js/features/auth/auth.js")
    assert "backend" not in auth.split("showAuthConnectionRetry(")[1].split(")")[0]
    assert "Connecting to backend" not in auth
    assert "Establishing secure connection" not in auth
    assert "Could not reach Sangam" in auth


def test_comfort_targets_reach_32px():
    css = _read("css/style.css")
    flat = (css + _read("css/surfaces.css")).replace(" ", "").replace("\n", "")
    assert "min-height:36px" in css.split(".sg-prose-toggle{", 1)[1].split("}", 1)[0]  # P51B89-C: grew 32->36
    assert "[data-cal=\"prev\"],[data-cal=\"next\"]{min-width:40px" in flat
    assert "input[type=\"color\"]{min-width:32px;min-height:32px" in flat  # P51B89-C
