"""P14-UI7 round-7 pins: right primary, plain first lines, named repeats.

Fresh-eyes Chromium audit (all 28 sections + Settings categories,
empty then seeded, desktop + 390px) found: the surface rescue
promoting utility verbs (Security's "Check scope" over step-1 "Add
target", Activity's "Search runs", Engineering's "Record idea",
Skills' repeated card "Run checks") while plain `.btn` main actions
were invisible to it; Multi-step media showing three primaries;
Extensions' repeated card links each taking a Tab stop with identical
names; "MCP servers" as the first words of Tool servers; host/embedding
jargon on Activity; a dead focusable "Accent button" preview; sliders
16px tall and tabs 26px; "Settings saved." before any change; and
20 identical "Use template" accessible names. Behaviour is proven by
the Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_surface_promotion_is_creation_only_and_sees_plain_btn():
    surface = _read("js/shared/surface.js")
    verb = surface.split("MAIN_VERB = ")[1].split(";")[0]
    for utility in ("search", "check", "record", "scan", "watch"):
        assert utility not in verb, utility
    # Plain .btn is the secondary look (D-POL-1); a main action authored
    # with it (Security "Add target") must still be promotable.
    assert "button.btn-secondary, button.btn:not(.btn-primary)" in surface
    # Repeated/card row actions never become the screen's primary.
    assert "uniqueCandidate" in surface


def test_studio_has_one_primary():
    studio = _read("js/features/media/studio.js")
    assert 'class="btn-primary" id="studioCreate"' in studio
    assert 'class="btn-primary" id="genCreate"' in studio  # P51B89-C: own panel, own primary
    polish = _read("js/features/polish/polish.js")
    assert 'class="btn-secondary btn-sm" type="button" data-pod-create' in polish


def test_extensions_card_links_one_tab_stop_and_named():
    lib = _read("js/features/library/library.js")
    assert "syncCardLinkTabStops" in lib
    assert "View in Skills: ${escapeHtml(plainExtensionName(ext.name))}" in lib  # P51B89-C
    assert "Version ${escapeHtml(e.version" in lib
    assert ">v${escapeHtml(e.version" not in lib


def test_tool_servers_one_plain_name():
    lib = _read("js/features/library/library.js")
    assert "Tool servers give agents extra tools" in lib
    assert "MCP servers give" not in lib
    assert "Add a tool server" in lib
    assert 'aria-label="Add ${escapeHtml(entry.name)}"' in lib


def test_activity_and_data_speak_plainly():
    runs = _read("js/features/runs/runs.js")
    assert "This computer" in runs and "Host · health" not in runs
    assert "Embedding warning" not in runs and "Embedding baseline" not in runs
    # Crew vs team: the difference is stated where each starts.
    assert "separate copies of your code" in runs
    assert "plan, build and check" in runs
    data = _read("js/features/create/data_analysis.js")
    assert "Sandboxed:" not in data
    assert "only the steps you pick run" in data


def test_settings_saved_not_shown_before_a_change():
    page = _read("js/features/settings/settings_page.js")
    assert "spSaveArmed" in page


def test_use_template_buttons_name_their_template():
    hub = _read("js/features/agents/hub.js")
    assert 'aria-label="Use template: ${escapeHtml(t.name)}"' in hub
    wf = _read("js/features/workflows/workflows.js")
    assert 'aria-label="Use template: ${escapeHtml(t.name)}"' in wf


def test_accent_preview_is_not_a_dead_button():
    theme = _read("js/features/settings/theme_tokens.js")
    assert '<button type="button" class="btn-primary">Accent button</button>' not in theme
    assert "Accent button" not in theme  # P51B89-C: dead preview removed entirely


def test_comfort_floors_tabs_and_sliders():
    css = _read("css/style.css")
    flat = css.replace(" ", "").replace("\n", "")
    assert 'input[type="range"]{min-height:32px' in flat
    # P38-TABBAR preview rule (.studio-tabbar-preview .tab) sits earlier;
    # anchor on the real tab rule at line start.
    tab = css.split("\n.tab{", 1)[1].split("}", 1)[0]
    assert "min-height:32px" in tab.replace(" ", "")


def test_extensions_developer_tools_collapsed():
    tools = _read("js/features/library/tools.js")
    assert "Tools for developers" in tools
    assert '<details class="lib-tools' in tools
    polish = _read("js/features/polish/polish.js")
    assert 'class="btn-secondary btn-sm" type="button" data-pod-render' in polish
