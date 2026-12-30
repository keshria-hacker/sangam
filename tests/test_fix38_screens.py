"""FIX38-C screens/content/buttons/a11y (probe_fix38_screens.py).

New angles vs fix37: WCAG 1.4.12 text-spacing override, reduced-motion
emulation, heading order, table headers, required indication, input
type/autocomplete semantics, fine-pointer 24px AA targets (2.5.8),
prose-link underline, progress/combobox/tab/dialog ARIA wiring,
radio-group fieldsets, scrollable-region keyboard access, placeholder
contrast, focus-obscured Tab walk, and naming-prohibited generic
elements carrying aria-label (static census).

Measured before -> after (390/1440, real backend + Chromium):
1. Template preview scroll trap: .lib-tools pre / .library
   [data-results] pre out-specified .lib-template-body, turning the
   faded 6-line preview into a scrollable region (165px content in a
   128px box at 390) with no tabindex — keyboard users could not
   scroll it. .tool-tab-body pre.lib-template-body restores
   overflow:hidden; census scrollNoKeyboard now clean.
2. Switch track was 40x23, under the 24px AA target floor on fine
   pointers (coarse already had a 44px label row). Track 40x24,
   thumb 18px, checked travel 16px.
3. aria-label on naming-prohibited generics is ignored by assistive
   tech, losing real information: habit "last 7 days: N of 7 done"
   (dots aria-hidden, count never announced) and spreadsheet cell
   "has a note" dot now role=img; message labels, slide canvas
   instructions, diagram builder, sheet charts, learn deck, theme
   preview and quality criteria groups now role=group; the redundant
   "Security steps" label on a paragraph (its text already reads)
   removed.
4. Scrollable <pre> regions: aria-label on a generic pre is likewise
   ignored, and several lib-skill-md previews (max-height 300px,
   overflow-y auto) had no tabindex at all. All labelled pres now
   carry role=region (matching the existing tool input/result
   pattern); skill/scaffold/stage-artifact/handoff/convergence/file
   previews gain tabindex=0 + a name.

Verified not defects, unchanged: text-spacing override (line-height
1.5, letter .12em, word .16em, paragraph 2em) — no spill on any tool
at 390/1440, clips are the intentional 1px duplicate titles and
Show-more card clamps; reduced-motion emulation — no running
animations on any tool; Tab walk at 390 (chrome/calendar/models) —
no focus obscured by sticky chrome or offscreen; heading order,
table th/scope, required indication, email/url/tel semantics,
placeholder contrast, prose-link underline, ARIA wiring and radio
fieldsets all clean in census; calendar "New password" is a readonly
generated-password output field (text by design, to read/copy);
agents required select is disabled with "Create an agent first"
until an agent exists; plain checkbox/radio boxes are 16-18px but
sit in >=32px clickable label rows (44px coarse).
"""

from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_template_preview_not_scroll_trap():
    css = _read("css/surfaces.css")
    assert ".tool-tab-body pre.lib-template-body{overflow:hidden;}" in css


def test_switch_track_meets_24px_floor():
    css = _read("css/style.css")
    assert "width:40px; height:24px;" in SURFACES
    assert "width:18px; height:18px;" in css
    assert ".switch input:checked + .switch-track .switch-thumb{transform:translateX(16px);}" in SURFACES


def test_generic_aria_labels_have_roles():
    assert '<span role="img" aria-label="Last 7 days:' in _read(
        "js/features/calendar/life.js")
    assert '<span role="img" aria-label="has a note">' in _read(
        "js/features/create/spreadsheet.js")
    assert 'role="group" aria-label="Message labels"' in _read(
        "js/features/chat/message_view.js")
    assert 'class="slide-canvas" role="group" aria-label=' in _read(
        "js/features/create/slide_editor.js")
    assert 'class="diagrams-builder" role="group" aria-label=' in _read(
        "js/features/create/diagrams.js")
    assert 'class="sheet-charts" role="group" aria-label="Charts"' in _read(
        "js/features/create/spreadsheet.js")
    assert 'tabindex="-1" role="group" aria-label="Slide deck"' in _read(
        "js/features/learn/learn.js")
    assert 'role="group" aria-label="Theme preview"' in _read(
        "js/features/settings/theme_tokens.js")
    quality = _read("js/features/runs/quality.js")
    assert quality.count('role="group" aria-label=') >= 3
    assert 'aria-label="Security steps"' not in _read(
        "js/features/security/security.js")


def test_scrollable_pre_regions_named_and_focusable():
    code = _read("js/features/code-agent/code-agent.js")
    assert code.count('<pre role="region" class="ca-') == 6
    assert "preview.setAttribute('role', 'region');" in code
    assert '<pre role="region" tabindex="0" aria-label="Diagnostics report text">' in _read(
        "js/features/home/home.js")
    assert '<pre role="region" tabindex="0" aria-label="Saved text" hidden>' in _read(
        "js/features/knowledge/search_preview.js")
    library = _read("js/features/library/library.js")
    assert 'id="libScaffoldPreview" tabindex="0" role="region"' in library
    assert 'class="lib-skill-md" tabindex="0" role="region" aria-label="SKILL.md preview"' in library
    engineering = _read("js/features/work/engineering.js")
    assert 'class="lib-skill-md" tabindex="0" aria-label="Handoff preview"' in engineering
    assert 'data-converge-report tabindex="0" aria-label="Convergence report"' in engineering
    assert 'class="lib-skill-md" tabindex="0" role="region" aria-label="Stage artifact"' in engineering
    files = _read("js/features/knowledge/files.js")
    assert "preview.tabIndex = 0;" in files
    assert "preview.setAttribute('aria-label', 'File preview text');" in files
