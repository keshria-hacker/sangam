"""FIX42-D screens/content/buttons/a11y (probe_fix42*_screens.py).

New angles vs fix41: sibling-row button height/radius/font mismatch,
duplicate + vague action labels, destructive-vs-primary hierarchy,
filled-primary count, target size + adjacent spacing, real text and
placeholder contrast (effective background), clipped text without a
name twin, viewport overflow, ALL-CAPS/jargon copy, heading order,
inputmode/autocomplete/spellcheck, new-tab link warning, cursor-pointer
non-interactive, focus order vs visual order, above-fold density,
disabled-without-reason, icon-only tooltip. All 30 tools at 1440+390,
19 Settings categories at both widths, dark-theme contrast subset,
tab picker open state. Measured before -> after (real backend +
Chromium):

1. Section-strip scroll-snap fought the active-tab reveal: reveal set
   scrollLeft, snap pulled it back to the nearest tab start, active
   tab clipped again (390px: Library Prompts x300..405 in a 40..350
   strip, Extensions scrollLeft stuck 0 with active x262..383, Work
   Calendar x311..395 in 20..370). Snap removed; reveal also re-runs
   on fonts-ready and strip/tab resize until the person scrolls the
   strip themselves. After: Prompts 237..342, Extensions 221..342,
   Calendar 278..362, Poster 249..342 — active fully inside.
2. .switch-row was a dead class (no CSS rule anywhere): the four
   Context-efficiency toggles were inline text, switch trailing the
   words, 17px-tall label target. Now one deliberate row (words left,
   switch right, 44px desktop / 52px phone) with plain labels
   ("Shrink long tool output without losing anything", ...) instead
   of "Lossless context compression" / "Prompt-cache affinity".
3. Destructive plain: "Delete chosen research" and "Delete model"
   were ordinary secondary buttons (ink on tan). Now hub-danger
   (danger words, measured rgb(160,44,44)), the established
   secondary-destructive pattern — not filled red, so they do not
   out-shout the primary action beside them.
4. Empty preview/log strips: Terminal output (18px) and Handoff
   preview (24px) rendered as random empty bars and dead Tab stops.
   :empty hides them; filling shows them again (verified display
   none / height 0 while empty).
5. Placement polish: poster layer pick radius 0 beside 8px icon
   buttons -> radius-xs (6px measured, row 44px on phone); Usage
   "Save budgets"/"Download usage CSV" touched at 0px gap when
   wrapped on 390px -> flex row, 8px gap both widths; Appearance
   theme-preview "Accent button" is a span with pointer cursor ->
   cursor:default (aria-hidden already).
6. Plain words: webhook named after its plain meaning ("Another app
   tells me (webhook)", "special web address for other apps
   (webhook)", devqa hint/empty state), Usage "Latency p50/p95/p99"
   -> "Reply speed — typical / slow / slowest (latency ...)".

Verified not defects: duplicate visible labels (Copy x8, Use
template x16, Enable/Disable, Reset x35...) all carry distinct
accessible names (dupAccessibleNames [] on every screen checked);
checkbox/radio label targets >=40px except group 2; text +
placeholder contrast clean light and dark (poster kicker is cream
on the accent band shape behind it, not on paper); filled-button
counts are one primary per panel/form; library-tab overflow is the
scrollable strip itself; sg-dup-title is the visually-hidden
duplicate heading; icon-only "no tooltip" hits are below-fold
content-visibility cards whose text innerText cannot see.
Chat/composer findings noted only (batch A): composer radius/font
mix in the sibling row, Format pill 55x28 on phone.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_section_strip_no_snap_fighting_reveal():
    css = _read("css/style.css")
    assert "scroll-snap-type:x proximity" not in css
    assert "scroll-snap-align:start" not in css
    tabs = _read("js/shared/section_tabs.js")
    assert "document.fonts?.ready?.then(revealInitial)" in tabs
    assert "const ro = new ResizeObserver(revealInitial);" in tabs
    assert "stripTouched = true" in tabs
    assert "revealInStrip(tabList, selected);\n        return;" in tabs


def test_switch_row_real_row_plain_labels():
    css = _read("css/style.css")
    assert ".switch-row{display:flex; align-items:center; justify-content:space-between;" in css
    assert "min-height:44px" in css.split(".switch-row{")[1].split("}")[0]
    routes = _read("js/features/routing/routes.js")
    assert "'Shrink long tool output without losing anything'" in routes
    assert "'Reuse an identical reply instead of asking again'" in routes
    assert "'Keep the same model for a conversation when possible'" in routes
    assert "'Hand over a summary when the model changes'" in routes
    assert "Lossless context compression" not in routes
    assert "Prompt-cache affinity" not in routes


def test_destructive_buttons_danger_words():
    research = _read("js/features/knowledge/research.js")
    assert 'class="btn-secondary btn-sm hub-danger" data-jobs-delete' in research
    fit = _read("js/features/create/fit.js")
    assert 'class="btn-secondary btn-sm hub-danger" type="button" data-fit-delete' in fit


def test_empty_preview_log_strips_hidden():
    css = _read("css/surfaces.css")  # RAM-F: stale pin, rule lives here
    assert ".lib-skill-md:empty,.term-log:empty{display:none;}" in css


def test_placement_polish():
    css = _read("css/style.css") + _read("css/surfaces.css")
    assert "border:none; border-radius:var(--radius-xs); color:var(--text-primary); font-size:var(--text-sm);" in css
    assert ".budget-actions{display:flex; flex-wrap:wrap; gap:var(--space-4);}" in css
    assert ".studio-preview .studio-preview-btn{display:inline-flex; align-items:center; cursor:default;}" in _read("css/surfaces.css")  # RAM-F deferred
    budgets = _read("js/features/settings/budgets.js")
    assert '<p class="budget-actions">' in budgets


def test_plain_words_webhook_and_latency():
    devqa = _read("js/features/work/devqa.js")
    assert "Messages your other apps or services send to Sangam" in devqa
    assert "No messages from your other apps yet." in devqa
    workflows = _read("js/features/workflows/workflows.js")
    assert "Special web address for other apps (webhook):" in workflows
    graph = (ROOT / "mainfiles/backend/graph_canvas.py").read_text(encoding="utf-8")
    assert '"name": "Another app tells me (webhook)"' in graph
    assert "Another app sends a message to your special Sangam web address" in graph
    budgets = _read("js/features/settings/budgets.js")
    assert "Reply speed — typical / slow / slowest (latency p50 / p95 / p99)" in budgets
