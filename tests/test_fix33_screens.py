"""FIX33-C pins: non-chat screens UI/UX/a11y/content measured defects.

Probe: tests/e2e/probe_fix33_screens.py (real backend + Chromium,
internal only). New angles vs fix32: label-in-name (WCAG 2.5.3),
duplicate accessible names, table semantics, link safety,
non-semantic clickables, keyboard-unreachable scroll regions,
media/canvas/iframe labels, ARIA role completeness, deep inner
editor/builder states, every settings category, focus-ring tab
walks on all 30 tools.

Measured before -> after:
- "More · Diagrams/Research/Saved outputs/Quality & checks/
  Engineering/Night work/Security" buttons kept the aria-label
  "More Create/Work/Knowledge sections" — saying the visible words
  did not activate them. sync() now prefixes the visible text,
  keeping the owner's base name; inactive restores the base.
- Duplicate button names a screen-reader list cannot tell apart:
  "Show more" x5 on Library Extensions (x2 Skills) now names its
  card ("Show more: Delegate to agent"); Reference kind segments
  ("Tool servers" also the Library tab) are "Catalogue kind: ...";
  Agents' inner tab is "Your agents" (outer Work tab stays Agents,
  same precedent as Agent runs); on phones the Settings
  General>Notifications chip shared the top-bar bell's exact name,
  chips now read "General: Notifications" etc.
- Activity buried its footer: the test-suites developer-depth
  block (calibration/imports/image-template previews/trained
  models) rendered open at 6,253px inside the Quality panel on an
  empty account — page 8,131px, "See saved outputs" focused at
  top=7,743px, outside the viewport. It now rests in a closed
  "More test-suite tools" details (plain first, depth one click).
- Quality-loop criterion picker showed raw stored names
  (expected_content, max_steps, max_cost_usd...) and errors named
  them too; now plain labels (Reply contains, Most steps allowed,
  Highest cost allowed (US dollars)...), stored values unchanged.
  "2 tool(s) declare..." -> plural().
- Creating/importing a document opened the editor but left
  keyboard focus on the Create tab; it now lands on the title
  field. Deep-link opens do not steal focus. Editor Back button
  aria-label "Back" -> "Back to list" (its title already said so).
- Settings gateway toast "Enter an endpoint or API key first."
  -> "Enter a server address or an access key first."

Clean as measured, unchanged: tables (th/scope/caption), links
(_blank rel, no dead/vague/nameless), non-semantic clickables,
scroll regions, media/canvas/iframe labels, tab/switch/progress/
dialog/haspopup ARIA completeness, status dots, focus rings on
all 30 tools (26-28 stops each), deep inner states (automation
builder, project/prompt/event forms, design, document editor)
at 1440+390, every settings category. Icon-button "no title"
hits were content-visibility-skipped cards (text in DOM, title
mirroring already in surface.js); "Do it & download"/"Serve &
test"/shortcut label-in-name hits were probe normalization
false positives (aria starts with the visible words).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_more_button_label_in_name():
    src = _read("js/shared/section_tabs.js")
    assert "const baseName = moreBtn.getAttribute('aria-label')" in src
    assert "active ? `${label.textContent} (${baseName})` : baseName" in src


def test_duplicate_names_named():
    surf = _read("js/shared/surface.js")
    assert "el.parentElement?.closest('article, [class*=\"card\"], li, section')" in surf
    assert "`${open ? 'Show less' : 'Show more'}: ${context}`" in surf
    lib = _read("js/features/library/library.js")
    for label in ("All", "Tool servers", "AI patterns", "Notes"):
        assert f'aria-label="Catalogue kind: {label}">{label}<' in lib
    # There is a single Agents tab. No nested tab repeats its accessible name.
    tools = _read("js/features/tabs/features.js")
    assert tools.count("title: 'Agents'") == 1
    assert "data-agentsub" not in _read("js/features/agents/hub.js")
    sp = _read("js/features/settings/settings_page.js")
    assert "chip.setAttribute('aria-label', `${catLabel(activeCategory)}: ${g.label}`);" in sp


def test_activity_depth_collapsed():
    ev = _read("js/features/runs/evalsuites.js")
    assert "<summary>More test-suite tools: calibration, imports, templates and trained models</summary>" in ev
    assert '<div data-eval-depth role="region"' in ev


def test_quality_plain_words():
    q = _read("js/features/runs/quality.js")
    assert "expected_content: 'Reply contains'" in q
    assert "max_cost_usd: 'Highest cost allowed (US dollars)'" in q
    assert ">${criterionLabel(t)}</option>" in q
    assert "tool(s) declare" not in q
    assert "plural(tools.length, 'tool')" in q
    # stored values unchanged
    assert "'expected_content', 'max_steps', 'min_steps', 'max_tokens'," in q


def test_document_editor_focus_and_back():
    hub = _read("js/features/create/hub.js")
    assert "await openEditor(data.id, request, { focusTitle: true });" in hub
    assert "if (focusTitle) root.querySelector('#ceTitle')?.focus();" in hub
    assert 'id="ceBack" title="Back to list" aria-label="Back to list"' in hub


def test_gateway_plain_words():
    sec = _read("js/features/settings/sections.js")
    assert "'Enter a server address or an access key first.'" in sec
    assert "Enter an endpoint" not in sec
