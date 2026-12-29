"""FIX41-D screens/content/buttons/a11y (probe_fix41*_screens.py).

New angles vs fix40: aria-label on generic/focusable-generic, invalid
aria state values, details/summary structure, radio/checkbox grouping,
select option sanity, number/date/time/color/file semantics,
pointer-only instruction copy, copy tone, user-select on text,
icon-text alignment, abbr/time/media semantics, aria-busy settle,
real Tab-walk focus indicator, seeded slide editor + Settings
sections. Plus owner order 2026-12-19: output transparent, no
white/black box (batch A owns chat reply/bubble/code; this batch
checked the other screens and notes chat findings only).

Measured before -> after (real backend + Chromium, 1440 + 390):
1. Transparent output, non-chat: Writing output was a mono box
   (bg rgb(248,243,232), 1px border, radius 8, JetBrains Mono 13px,
   pad 8) inside the panel card of the same fill — border in border.
   Now transparent (rgba(0,0,0,0)), border 0, Inter 13px, pad 0,
   height 58 -> 43px at 390; code/BibTeX keep mono (.writing-code,
   previously a dead class). Same flattening for skill-result pre,
   agent/run-log/code-agent result details (hairline top only,
   error keeps danger top), inspector message preview.
2. Slide thumbs were focusable <li> with aria-label + aria-current
   (name prohibited on generic, ignored by AT), aria-current="false"
   on every non-current slide, move buttons nested in the tab stop.
   Now a real button.slide-thumb-main inside the li, aria-current
   only on the current slide, geometry unchanged (168x162 desktop,
   128x148 phone). List label + hub job line name the keyboard twins.
3. Sidebar chat rename was double-click or menu only; measured F2
   did nothing. F2 renames (sheet-tab twin), label says so:
   "Open chat: X. Press F2 to rename." Re-probe: rename input
   focused with its label.
4. aria-busy stuck true after settling: Files main region and
   Settings Privacy/Security section (measured >=6.5s). Causes:
   loading region fell back to #toolViewBody outside the observed
   tab container, reconcile never returned the root itself, and a
   skeleton in a closed disclosure held busy. Region now stays
   inside the surface, root is reconciled, only visible skeletons
   count. Re-probe: Files busy [] at 1/3/5s, Privacy clears.
5. Artwork twins: chalk and oil Krishna shared one label, so the
   slide artwork select had two identical options and the poster
   picker two identical buttons. Both now name the medium
   ("— dry chalk" / "— oil", Settings' words). Manifest untouched
   (generated file).
6. Pointer-only copy: tab title said right-click only though
   Shift+F10 works — title names both. Reference prose "..." ->
   "…" in the life-entries tool description.

Verified not defects: real Tab walk (chat 22 stops, writing 29)
shows focus indicator everywhere; search/composer/resize rings are
wrapper/pseudo-element rings (programmatic-focus audit was a false
positive, probe note kept). Settings sections otherwise clean on
the new census; empty role=status lines are live regions by design;
poster hint names arrow keys (clamped behind Show details); slide
canvas text user-select:none is drag-editing canvas behaviour;
remaining reference "..." are literal schema/input examples.
Chat findings noted for batch A only: model button "Click to
switch" copy, .chat-panel-answer boxed, composer textarea ring is
the wrapper's. No chat CSS touched.
"""

from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_transparent_output_non_chat():
    css = _read("css/style.css")
    assert ".writing-output{white-space:pre-wrap; word-break:break-word; padding:0; background:transparent; border:none;" in SURFACES
    assert ".writing-output.writing-code{font-family:var(--font-mono);}" in SURFACES
    # RW-E: .skill-result/.agent-result classes are never emitted
    # by JS/HTML/backend (corpus scan), so their rules were dead
    # first-load CSS and are gone; live result rules stay below.
    assert ".skill-result" not in css
    assert ".agent-result" not in css
    assert ".rl-result{border-top:1px solid var(--border-soft); padding:var(--space-4) 0; background:transparent;}" in SURFACES
    # RW-E: .ca-result moved to deferred surfaces.css earlier;
    # the pin followed it instead of failing on style.css.
    assert ".ca-result{border-top:1px solid var(--border-soft); padding:var(--space-4) 0; background:transparent;}" in _read("css/surfaces.css")
    assert ".insp-msg-preview{font-size:var(--text-meta); color:var(--text-secondary); background:transparent;" in SURFACES
    writing = _read("js/features/create/writing_studio.js")
    assert '<pre class="writing-output writing-code">${escapeHtml(data.bibtex)}</pre>' in writing


def test_slide_thumb_real_button():
    slides = _read("js/features/create/slide_editor.js")
    assert 'class="slide-thumb-main" data-slide-main' in slides
    assert 'tabindex="0" aria-current="${i === current}"' not in slides
    assert "${i === current ? 'aria-current=\"true\"' : ''}" in slides
    assert "thumb.querySelector('[data-slide-main]')" in slides
    assert 'aria-label="Slides. Drag to reorder, or use the arrow buttons on each slide."' in slides
    css = _read("css/surfaces.css")
    assert ".slide-thumb-main{display:block; width:100%;" in css
    assert ".slide-thumb-main:focus-visible{outline:2px solid var(--focus-ring);" in css  # P51B89-C: focus token
    hub = _read("js/features/create/hub.js")
    assert "drag slides to reorder (or use the arrow buttons)" in hub
    assert "double-click text to type (or press Enter on it)" in hub


def test_sidebar_f2_rename():
    sidebar = _read("js/features/sidebar/sidebar.js")
    assert "'Open chat: ' + chat.title + '. Press F2 to rename.'" in sidebar
    assert "e.key === 'F2'" in sidebar
    assert "startInlineRename(chat.id);" in sidebar


def test_aria_busy_reconcile_inside_surface():
    surface = _read("js/shared/surface.js")
    assert "if (root.dataset?.sgBusy) regions.push(root);" in surface
    assert "details:not([open])" in surface
    assert "(panel && root.contains(panel)) ? panel" in surface
    assert "(regionEl && root.contains(regionEl)) ? regionEl : root" in surface


def test_artwork_twin_names():
    slides = _read("js/features/create/slide_editor.js")
    assert "a.id.endsWith('-chalk') ? `${a.label} — dry chalk`" in slides
    assert "escapeHtml(artworkName(a))" in slides
    poster = _read("js/features/design/poster-canvas.js")
    assert "a.id.endsWith('-oil') ? `${a.label} — oil`" in poster
    assert "escapeHtml(artworkName(art))" in poster


def test_pointer_copy_and_ellipsis():
    tabs = _read("js/features/tabs/tabs.js")
    assert "Right-click or Shift+F10 for tab actions" in tabs
    assert "' Right-click for tab actions.'" not in tabs
    tools = (ROOT / "mainfiles/backend/tools/feature_tools.py").read_text(
        encoding="utf-8")
    assert "(reminder, expense, shopping item…)" in tools
