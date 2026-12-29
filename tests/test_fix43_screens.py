"""FIX43-C screens/content/buttons/a11y (probe_fix43*_screens.py).

New angles vs fix42: label-in-name, nested interactives, aria-hidden
focusable, invalid ARIA values, input type/spellcheck semantics,
non-text field-border contrast, scroll-region keyboard access, table
semantics, link hygiene, ragged edges/card-row variance, text measure,
320px reflow, expanded details/Show-details states, settings subnav,
welcome/login/tab-picker/profile/palette open states. All 30 tools at
1440+390 (touch), 320 reflow, 12 Settings categories + models subnav.
Measured before -> after (real backend + Chromium):

1. Code/data fields spellchecked prose-style: Diagram JSON, subtitle
   segments, Agent bundle, MCP client config, Workflow definition /
   prompt graph / test input / pinned data / node config, security
   code review, CSV data, diagram source, tidy-data + result — red
   squiggles and autocapitalise on JSON/CSV/code. Now
   spellcheck=false + autocapitalize=off on each (probe
   inputSemantics clean after).
2. Disabled without a reason: subtitle Download .srt/.vtt/.ass,
   Files refresh pair (before first summary load), Code "Ask",
   Workflows "Submit to my server", delegate Agent select, Files
   "Refresh files" while loading. Each now carries a title naming
   what to do first, cleared/updated when the state changes.
3. Quality & checks starter JSON <pre> scrolled sideways at 390px
   (733/342) with no keyboard way in. Now tabindex=0 role=region
   with a named label; hint says "Copy a starter" plainly.
4. Plain words: reply speed (latency) in routing + privacy,
   local model servers (inference servers), voice service address
   (voice endpoint, backend detail), Brave key glossed, subtitle
   formats glossed, custom quick actions / speech / graph-server
   setting descriptions rewritten plain-first.
5. Transparent output: .lib-skill-md / .ca-file-preview /
   .ca-map-out were filled boxes (bg-elevated/sunken + radius)
   around file/markdown/program output. Now transparent ground,
   no radius, text on the panel edge; mono + scroll cap kept
   (they are files). Terminal log keeps its sunken identity.
   Welcome suggestion rows 41px on coarse pointers -> 44px floor.
6. Settings string fields: web-address settings (…Url / "URL")
   render type=url + inputmode=url + autocomplete off; JSON-shaped
   settings get spellcheck/autocapitalise off. Before, every
   string setting was a plain text box.

Verified not defects: label-in-name hits are shortcut kbd pills
("CtrlK" visual, aria "Ctrl K — rebind …") and the new-tab link
whose visible words are contained; duplicate ids / broken refs /
nested interactives / bad ARIA / table semantics / link hygiene /
card-row variance all clean at 1440+390+320 (overflow 0 every
tool at 320); field borders >=3:1 (FIX11 border-control holds);
phone targets 44 with touch emulation (40 without is the
fine-pointer rule, not the phone); password-maker output is text
on purpose (shown to copy, autocomplete off); wake-word switch
reason sits in the hint directly below; poster "YOU ARE INVITED"
is poster artwork copy; OAuth/API-key wording in Settings Keys is
the developer-depth section naming the real mechanism. Chat/
composer findings noted only (batch A): Format pill 55x28 phone,
composer/tab 36px desktop rows, palette mode buttons 36px.
"""

from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_code_data_fields_no_spellcheck():
    life = _read("js/features/calendar/life.js")
    assert 'spellcheck="false" autocapitalize="off" aria-label="Data to tidy or check"' in life
    studio = _read("js/features/media/studio.js")
    assert 'spellcheck="false" autocapitalize="off" aria-label="Diagram JSON"' in studio
    assert 'spellcheck="false" autocapitalize="off" aria-label="Timed subtitle segments and script"' in studio
    hub = _read("js/features/agents/hub.js")
    assert '<textarea name="bundle" rows="4" spellcheck="false" autocapitalize="off"' in hub
    wf = _read("js/features/workflows/workflows.js")
    for marker in ('id="wfDefinition"', 'id="wfExtPrompt"', 'id="wfPlayInput"',
                   'id="wfEdPin"', 'id="wfEdConfig"'):
        line = [ln for ln in wf.splitlines() if marker in ln][0]
        assert 'spellcheck="false"' in line, marker
    assert 'aria-label="Test input (JSON)"' in wf
    devqa = _read("js/features/work/devqa.js")
    assert 'id="dqSecCode" class="provider-key-input w-full" rows="6" spellcheck="false"' in devqa
    assert 'id="daCsv" name="csv" class="provider-key-input" rows="6" spellcheck="false"' in _read(
        "js/features/create/data_analysis.js")
    assert 'data-diag-editor rows="10" spellcheck="false"' in _read(
        "js/features/create/diagrams.js")


def test_disabled_controls_name_the_reason():
    studio = _read("js/features/media/studio.js")
    assert studio.count('disabled title="Build subtitles first"') == 3
    assert "btn.title = btn.disabled ? 'Build subtitles again for the current words first' : '';" in studio
    files = _read("js/features/knowledge/files.js")
    assert files.count('disabled title="Checking your files first…"') == 2
    assert "fileRefresh.title = 'Loading projects…';" in files
    code = _read("js/features/code-agent/code-agent.js")
    assert "ask.title = pending ? 'Looking up code…'" in code
    wf = _read("js/features/workflows/workflows.js")
    assert '\'disabled title="Connect your graph server first"\'' in wf
    hub = _read("js/features/agents/hub.js")
    assert "select.title = agents.length ? '' : 'Create an agent first (above)';" in hub


def test_devqa_starter_json_keyboard_region():
    devqa = _read("js/features/work/devqa.js")
    assert '<pre tabindex="0" role="region" aria-label="Starter definition for' in devqa
    assert "Copy a starter, then paste it into Create workflow" in devqa
    assert "Starter graph (JSON)" not in devqa


def test_plain_words():
    routes = _read("js/features/routing/routes.js")
    assert "picked by what it can do, recorded reply speed" in routes
    assert "Recorded reply speed (latency) and cost" in routes
    assert "Detect local model servers (inference servers)" in _read(
        "js/features/create/fit.js")
    assert "reply speed (latency)" in _read("js/features/settings/privacy.js")
    schema = _read("js/shared/settings_schema.js")
    assert "Advanced: your own selection-toolbar actions" in schema
    assert "Web address of a local speech service" in schema
    assert "Web address of a graph server you run yourself" in schema
    catalogue = (ROOT / "mainfiles/backend/mcp_catalogue.py").read_text(encoding="utf-8")
    assert "Brave Search key (API key — a secret code from Brave)" in catalogue
    polish = (ROOT / "mainfiles/backend/polish_cluster.py").read_text(encoding="utf-8")
    assert "set a voice service address in Voice settings" in polish
    assert "voice endpoint" not in polish


def test_transparent_output_and_suggestion_floor():
    css = _read("css/style.css")
    # RO-E: ca preview/map rules + this override live in deferred
    # surfaces.css along with lib-skill-md. Same look.
    surfaces = _read("css/surfaces.css")
    assert ".lib-skill-md{background:transparent;" in SURFACES
    assert ".ca-file-preview,.ca-map-out{background:transparent;" in surfaces
    assert ".suggestion-card{min-height:44px;}" in css


def test_settings_string_field_semantics():
    page = _read("js/features/settings/settings_page.js")
    assert "const isUrlSetting = /url$/i.test(def.key)" in page
    assert "el.type = isUrlSetting ? 'url' : 'text';" in page
    assert "el.spellcheck = false; el.autocapitalize = 'off';" in page
