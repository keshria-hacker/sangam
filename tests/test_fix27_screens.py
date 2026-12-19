"""FIX27-C pins: non-chat screens measured defects.

Probes: tests/e2e/probe_fix27_screens.py (all 30 tab tools at
1440 light, dark contrast, phone 390; overflow 0, no unnamed /
broken-aria / placeholder-contrast / tiny-text anywhere, dark
clean) plus settled/tab-stop/menu/settings/phone-44/720 passes.
Measured before -> after:
- Diagrams 51 Tab stops (25 type chips) and a second type select
  that never agreed with the chips; neither showed the current
  type -> one roving chip stop (51 -> 27 stops), aria-pressed
  current (Flowchart starter marked), chip and select sync both
  ways (Sequence chip -> select "sequence"), arrows move.
- Documents template wall 20 cards = 20 Tab stops (25 total)
  -> one roving stop (6 total), arrows/Home/End.
- Desktop sub-40 outliers: poster swatches/layer buttons/pick
  36, calendar day numbers 36, prev/next 36 wide, reference
  "All" segment 39 wide, notifications small buttons 36 (they
  live outside the tool body) -> all 40; swatch current colour
  was a visual ring only -> aria-pressed; calendar event chips
  truncated with no title and under 40 tall -> title + 40.
- Phone coarse width floor: sidebar search + empty-state link
  40 tall, poster zoom/Fit 41-42 wide, segment 39 wide -> 44.
- Reference had no heading until "Tool catalog" ~1,700px down,
  raw kind chips (mcp_server) and jargon-first intro -> h3
  Reference catalogue first, plain kind labels, plain intro.
- Saved outputs delete-old row sat unseparated under the empty
  state in a plain button -> separated "Tidy up" group, danger
  button, permanent/asks-first hint.
- Plain words: notifications still pointed at "Agents >
  Automations" (one home is Work since fix26) and named Gotify;
  Night intro repeated the strip description; Data had no
  heading and bare "CSV"; calendar said "Times shown in
  Asia/Calcutta"; picker descriptions said lint/playground/UI
  prototypes/registered capabilities/iCal/nodes. All plain now.
- Doctor "Review diagnostics" had aria-haspopup with no
  aria-expanded -> false/true/false around its dialog.
Clean as measured, unchanged: dark contrast all 30 tools,
phone 390/320 overflow 0, 720px overflow 0, More menu
Escape/focus, settings subnav, poster default artwork contrast
(the ratio-1.0 hit is paper text on the brown band).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(
    encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(
    encoding="utf-8")
DIAG = (ROOT / "mainfiles/frontend/js/features/create/diagrams.js"
        ).read_text(encoding="utf-8")
HUB = (ROOT / "mainfiles/frontend/js/features/create/hub.js"
       ).read_text(encoding="utf-8")
POSTER = (ROOT / "mainfiles/frontend/js/features/design"
          "/poster-canvas.js").read_text(encoding="utf-8")
CAL = (ROOT / "mainfiles/frontend/js/features/calendar/calendar.js"
       ).read_text(encoding="utf-8")
LIB = (ROOT / "mainfiles/frontend/js/features/library/library.js"
       ).read_text(encoding="utf-8")
RUNS = (ROOT / "mainfiles/frontend/js/features/runs/runs.js"
        ).read_text(encoding="utf-8")
HOME = (ROOT / "mainfiles/frontend/js/features/home/home.js"
        ).read_text(encoding="utf-8")
FEAT = (ROOT / "mainfiles/frontend/js/features/tabs/features.js"
        ).read_text(encoding="utf-8")
NIGHT = (ROOT / "mainfiles/frontend/js/features/night/night.js"
         ).read_text(encoding="utf-8")
DATA = (ROOT / "mainfiles/frontend/js/features/create"
        "/data_analysis.js").read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", SURF, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_diagrams_one_truth_one_tab_stop():
    assert "syncRovingTabStops(picker, '[data-diag-type]')" in DIAG
    assert 'aria-pressed="${c.id === currentChipId}"' in DIAG
    assert "markCurrentType(entry.id, entry.id)" in DIAG
    assert "markCurrentType(template.id, entry.id)" in DIAG
    assert "markCurrentType(starter.id, starter.id)" in DIAG
    assert 'role="group" aria-label="Diagram types"' in DIAG


def test_documents_template_wall_one_tab_stop():
    assert "syncRovingTabStops(wrap, '[data-tpl]')" in HUB


def test_desktop_outliers_reach_40():
    assert ".poster-swatch{width:40px;height:40px;}" in SURF
    assert ".poster-layer-btn{width:40px;height:40px;" in SURF
    assert ".poster-layer-pick{min-height:40px;}" in SURF
    assert ".calendar-daynum{min-width:40px;min-height:40px;}" in SURF
    assert '[data-cal="prev"],[data-cal="next"]{min-width:40px;}' in SURF
    assert ".sg-segment{min-width:40px;}" in SURF
    assert ".notifications-panel .btn-sm{min-height:40px;}" in SURF
    assert ".calendar-chip,.calendar-more{min-height:40px;}" in SURF
    assert 'title="${escapeHtml(label)}"' in CAL


def test_phone_coarse_width_floor():
    assert ".sidebar-search input{min-height:44px;}" in SURF
    assert ".sidebar-empty-hint-link{min-height:44px;}" in SURF
    assert "[data-poster-zoom-out],[data-poster-zoom-in]," \
        "[data-poster-zoom-fit]{min-width:44px;}" in SURF
    assert ".sg-segment{min-width:44px;}" in SURF
    assert ".notifications-panel .btn-sm{min-height:44px;}" in SURF


def test_swatch_current_is_pressed_not_only_a_ring():
    assert 'aria-pressed="${hex === current}"' in POSTER
    assert "syncRovingTabStops(box, '[data-prop-colour]')" in POSTER


def test_reference_heading_plain_kinds():
    assert "<h3>Reference catalogue</h3>" in LIB
    assert "mcp_server: 'Tool server'" in LIB
    assert "llm_pattern: 'AI pattern'" in LIB
    assert "MCP servers and AI patterns, with risk notes." not in LIB


def test_saved_outputs_prune_separated_danger():
    assert '<div class="runs-prune">' in RUNS
    assert "<h4>Tidy up old saved outputs</h4>" in RUNS
    assert 'class="btn-danger" id="pruneArtifacts"' in RUNS
    assert ".runs-prune{margin-top:var(--space-8);" in SURF


def test_plain_words_and_headings():
    assert "Agents › Automations" not in INDEX
    assert "Work › Automations" in INDEX
    assert "Gotify" not in INDEX
    assert "Queue work for while you sleep, inside budget caps" \
        not in NIGHT
    assert '<h3 class="sr-only">Explore data</h3>' in DATA
    assert "Times are in your local time" in CAL
    for jargon in ("Catalogue, lint", "playground",
                   "UI prototypes", "Registered capabilities",
                   "iCal import", "inspect nodes"):
        assert jargon not in FEAT


def test_doctor_review_expanded_state():
    assert 'aria-haspopup="dialog" aria-expanded="false"' in HOME
    assert "trigger.setAttribute('aria-expanded', 'true');" in HOME
    assert "trigger.setAttribute('aria-expanded', 'false');" in HOME
