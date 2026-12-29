"""FIX45-C screens/content/buttons/a11y (probe_fix45_screens.py).

Fresh angles vs fix44: duplicate ids, dangling aria refs,
aria-hidden focusable, table/list semantics, inputmode/autocomplete,
new-tab warnings, tablist/radio-group semantics, duplicate names,
empty headings, alt quality, state mismatch, dialogs, select
placeholder options, details structure, h-scroll keyboard access,
320px reflow, landscape phone, seeded/opened states, keyboard
tab-walk inside tools, and empty-form submit error association.
Modes: 30 tools 1440+390, 320x700, 844x390 landscape, 12 Settings
categories, seeded+opened disclosures, keys, formerr.

Measured before -> after (real backend + Chromium, overflow 0 in
every mode incl. 320 and landscape):
1. Invalid fields had no associated error words: every empty-submit
   aria-invalid field (Design brief, New box name, Arrow from box,
   Media job input, Link to save from, Storyboard scenes, Pipeline
   script, What to generate, Coding task, ...) had neither
   aria-describedby nor aria-errormessage (0 errormessage in the
   whole frontend, 44 local markInvalid copies); the reason lived
   only in a fading toast, and the red mark outlived it across
   tabs. One surface pass now anchors a persistent plain note
   ("Add something in ... first." / "Pick something for ... first."
   / "Check ... and try again.") named in both attributes, removed
   when the mark clears on first input. Observer now watches
   aria-invalid attribute changes. After: NO-DESC hits 0, notes
   visible at 390, overflow 0.
2. Field semantics never read the <label>: Research "Only these
   websites" (label-only name, comma list of domains) got no
   inputmode/spellcheck/autocapitalize treatment, so phone
   keyboards could autocorrect domain names. Hint now includes
   label text; websites/web-address join the exact-value rules
   (inputmode=url). Sidebar Search chats (outside the surface
   observer) gains enterkeyhint=search like every tool search box.
3. Poster stage scroller had no keyboard route at 320px
   (238/264px horizontal scroll, no tabindex/label/role). It is
   now a named focusable region with a focus ring, like the
   Diagrams preview. After: hScrollNoKeyboard 0 at 320.
4. Controls that open to nothing stayed enabled: Email Account
   select with only "No account connected", and Diagrams
   Open/Copy diagram with nothing picked (pressing earned a toast
   + red select). Both now disable with the reason in title until
   there is something to pick, matching Poster/Agent pickers;
   Diagrams sync respects the one-operation busy lock.

Verified not defects: duplicate ids, dangling refs, aria-hidden
focusable, positive tabindex, table th/caption, list structure,
new-tab warnings (surface pass), tablist selected counts, radio
groups, duplicate names x3, empty heading/button, alt quality,
visual-vs-aria state, dialog labels, assertive live regions,
details/summary, html lang, focus indicator + hidden/offscreen
focus in tool tab-walks at 1440+390 (sidebar Search chats /
Resize sidebar no-indicator is batch A chrome, noted in fix44),
Filters/Open-a-new-tab aria-expanded without aria-controls while
closed (controls is set while open, removed on close — correct),
empty-value first options that mean a real default (Fit
workspace, Default voice/style, Use current Chat model, Idea
decision em-dash), Agents/Poster empty selects already disabled.
Seed payloads for notebooks/projects/memory/automations/workflows
422'd, so seeded-list coverage is prompts+agents only — honest
limit, opened-disclosure states were audited on all 30 tools.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_invalid_field_error_note_association():
    surface = _read("js/shared/surface.js")
    assert "function fixInvalidNotes(root)" in surface
    assert "note.className = 'sg-field-error';" in surface
    assert "field.setAttribute('aria-errormessage', note.id);" in surface
    assert "described.push(note.id)" in surface
    assert "Add something in" in surface
    assert "Pick something for" in surface
    assert "fixInvalidNotes(root);" in surface
    # aria-invalid is an attribute change, not a childList mutation
    assert "attributeFilter: ['aria-invalid']" in surface
    css = _read("css/style.css")
    assert ".sg-field-error{display:block;flex:1 1 100%;color:var(--danger);" in css


def test_field_semantics_read_the_label():
    surface = _read("js/shared/surface.js")
    assert "const labelText = field.labels?.[0]?.textContent || '';" in surface
    assert "field.name, field.id, labelText].join(' ')" in surface
    assert "websites?|web address" in surface
    assert 'id="searchChats" enterkeyhint="search"' in _read("index.html")


def test_poster_stage_scroll_keyboard_region():
    poster = _read("js/features/design/poster-canvas.js")
    assert ('data-poster-scroll tabindex="0" role="region" '
            'aria-label="Poster page — scroll to see it all"') in poster
    assert ".poster-stage-scroll:focus-visible{" in _read("css/surfaces.css")


def test_empty_pick_controls_disabled_with_reason():
    email = _read("js/features/email/email.js")
    assert "accountSel.disabled = !state.accounts.length;" in email
    assert "No account connected — connect one to pick it here" in email
    diagrams = _read("js/features/create/diagrams.js")
    assert "function syncSavedPick()" in diagrams
    assert "btn.disabled = opBusy || !picked;" in diagrams
    assert "btn.title = picked ? '' : 'Pick a saved diagram first';" in diagrams
    assert "savedSel.addEventListener('change', syncSavedPick);" in diagrams
    assert "if (!busy) syncSavedPick();" in diagrams
