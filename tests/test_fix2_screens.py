"""FIX2-SCREENS: whole-app black-box defect hunt (fix-and-perfect
round 2, batch B; phases stopped, no new features).

Sweep evidence (fresh + filled + simulated-500, desktop 1280 +
mobile 390, every destination and all 30 feature sections):
mobile form controls sat at 40px and plain .btn at 36px under the
44px coarse floor, flex form rows squeezed fields to 22-52px
slivers, first-open CLS reached 0.71 (Home mobile), Image/Code/
Design auto-focused a textarea on phones (keyboard over the tab),
and Library/Projects error states named the wrong screen or only
the raw server detail. Static pins here; behaviour in
tests/e2e/probe_fix2_screens.py.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CSS = _read("css/style.css")
LIBRARY = _read("js/features/library/library.js")
PROJECTS = _read("js/features/knowledge/projects.js")


def test_coarse_floor_covers_whole_tool_body():
    # The floor is functional and wins outright (P40 precedent):
    # specificity losses had left inputs at 40px and .btn at 36px.
    assert ".tool-tab-body button," in CSS
    assert "min-height:44px !important" in CSS
    assert ".tool-tab-body .poster-swatch{min-width:44px;}" in CSS


def test_mobile_form_rows_do_not_squeeze_fields_to_slivers():
    assert ".sg-prompt-row :is(input" in CSS
    assert ".vs-controls{flex-wrap:wrap;}" in CSS
    assert "flex:1 1 10rem;min-width:0" in CSS


def test_async_sections_reserve_space_against_layout_shift():
    for reserve in ("#homeEveryday{min-height:24rem;}",
                    "#homeStarts{min-height:15.5rem;}",
                    "#libRecommend{min-height:10.5rem;}",
                    "#libDiscovery{min-height:21rem;}",
                    "[data-night-caps]{min-height:25rem;}",
                    "[data-cal-body]{min-height:40rem;}"):
        assert reserve in CSS, reserve
    # The 200px Home loading block collapsed to a one-line empty state.
    assert ".home-recent .loading,.home-cards .loading{height:auto" in CSS


def test_no_textarea_autofocus_on_coarse_pointers():
    for rel in ("js/features/image/image.js",
                "js/features/code-agent/code-agent.js",
                "js/features/design/design-studio.js"):
        assert "matchMedia('(pointer:fine)').matches" in _read(rel), rel


def test_library_error_names_the_open_section_plainly():
    assert "Could not load ${sectionLabel} just now" in LIBRARY
    assert "Could not load extensions:" not in LIBRARY
    assert "Retry loading extensions" not in LIBRARY


def test_projects_error_is_plain_first():
    assert "Could not load projects just now" in PROJECTS
    body = PROJECTS.split("function projectLoadFailed")[1][:400]
    assert "status.textContent = error.message" not in body
