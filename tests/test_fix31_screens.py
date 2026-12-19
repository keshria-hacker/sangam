"""FIX31-D pins: non-chat screens UI/UX/a11y/content measured defects.

Probe: tests/e2e/probe_fix31_screens.py (real backend + Chromium,
internal only). New angles vs fix30: 320/768/1920 widths (alignment
+ spill census), snake/camel/ALL-CAPS visible text, CLS with shift
sources on every tool at 1440+390, API-500 + slow-loading states,
focus-obscured tab walks, forced-colors / reduced-motion.

Measured before -> after:
- 320px spills: Templates cards 350px wide (L55 R405, also at
  390px), MCP catalogue Add buttons past the edge, Agents
  Template-division select, Code terminal filter label (R358),
  Poster fields; Poster actions row spilled at 768px (Download
  JPG/SVG to R978). Grid children may shrink, template text
  wraps, selects/inputs cap at container width, poster row wraps
  below 1100px, terminal toolbar wraps.
- Activity CLS 0.051 desktop / 0.071 phone: loading reserves
  (#liveRuns 9rem, #needsYou 3.5rem, crew 3.2rem) collapsed to
  19px settled empty panels, pulling panels below up 113px.
  Reserves now match the settled empty state and runs.js
  remembers the settled height per width for filled accounts.
- Create/Work job line: one-line -> two-line description pushed
  the sub-body down 18-20px (Documents CLS 0.030). Two-line
  reserve; body starts at the same place on every section.
- Plain words: Extensions kind badge/filter showed raw
  mcp_server (Reference already said Tool server); DevQA starter
  description said "human_input node". Now Tool server /
  approval step; stored values unchanged.

Clean as measured, unchanged: forced-colors (no borderless
buttons), reduced-motion (no running animations), API-500 states
on 12 tools (plain words + retry, no raw 500; Documents landing
loads no list, so no fake-empty), focus walks (switch focus ring
on its track, calendar Due outline solid 3px), calendar password
field types (length + generated output, deliberate), media
segment 2px gaps (segmented control), Extensions exact registry
name under the plain name (developer depth, plain first).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_no_spill_at_320_and_768():
    assert ".tool-tab-body :is(.lib-grid,.hub-grid,.sg-card-grid) > *{min-width:0;}" in SURF
    assert ".lib-template-body{overflow-wrap:anywhere;}" in SURF
    assert ".tool-tab-body select,.tool-tab-body input{max-width:100%;}" in SURF
    assert ".tool-tab-body label{min-width:0;}" in SURF
    # poster nowrap row only where it fits
    assert "@media (max-width:1100px){\n  .poster-top-actions{flex-wrap:wrap;}" in SURF
    assert ".poster-field{min-width:0;}" in SURF
    assert ".term-toolbar{flex-wrap:wrap;}" in SURF
    assert ".term-search{min-width:0;width:100%;}" in SURF
    # MCP catalogue row: unbreakable command code pushed Add out
    assert ".lib-row-main{min-width:0;}" in SURF
    assert ".lib-row code{overflow-wrap:anywhere;}" in SURF
    assert ".poster-top-actions{min-width:0;max-width:100%;}" in SURF
    assert ".poster-field select{width:100%;}" in SURF


def test_activity_cls_reserves_match_settled():
    assert "#liveRuns{min-height:0;}" in SURF
    assert "[data-crew-list]:empty{min-height:1.4rem;}" in SURF
    assert "#opsStrip{min-height:2.7rem;}" in SURF
    runs = _read("js/features/runs/runs.js")
    assert "reserveActivityShape(bodyEl.querySelector('#liveRuns'), 'live'" in runs
    assert "reserveActivityShape(bodyEl.querySelector('#needsYou'), 'needs', 19)" in runs
    assert "settleActivityShape(wrap, 'live')" in runs
    assert "settleActivityShape(wrap, 'needs')" in runs
    # remembered per width, clamped
    assert "sg-activity-${name}-${window.innerWidth <= 760 ? 'm' : 'd'}" in runs
    assert "Math.min(640, Math.max(fallbackPx, h))" in runs


def test_section_job_line_reserve():
    assert ".create-subview-job,#workSectionDesc{min-height:2.6em;}" in SURF
    assert ".create-subview-job,#workSectionDesc{min-height:3.4em;}" in SURF


def test_plain_kind_and_devqa_words():
    lib = _read("js/features/library/library.js")
    assert "mcp_server: 'Tool server'" in lib
    assert "escapeHtml(kindLabel(kind))" in lib
    assert "escapeHtml(kindLabel(k))" in lib
    # stored filter value unchanged
    assert "'mcp_server'" in lib
    devqa = (ROOT / "mainfiles/backend/qa/devqa.py").read_text(encoding="utf-8")
    assert "human_input node is the approval gate" not in devqa
    assert "The approval step is the gate" in devqa
    # stored node type unchanged
    assert '"type": "human_input"' in devqa
