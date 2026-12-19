# FIX45-C — screens/content/buttons/a11y (FIX round 45, no push)

Probe: `tests/e2e/probe_fix45_screens.py` (real backend + Chromium).
New angles vs fix44: duplicate ids, dangling aria refs
(controls/describedby/labelledby/owns/activedescendant/
errormessage/flowto/details + label-for), aria-hidden focusable,
positive tabindex, table th scope/caption, list structure,
inputmode/autocomplete/spellcheck semantics, new-tab warnings,
tablist semantics, radio-group fieldsets, duplicate accessible
names x3, empty heading/button/summary, img alt quality,
visual-vs-aria state mismatch, dialog labels, assertive live
regions, select placeholder options, details/summary, html lang,
h-scroll keyboard access, sticky inventory. Modes: all 30 tools
1440+390, 320x700 reflow, 844x390 landscape, 12 Settings
categories, seeded (prompts+agents landed; notebooks/projects/
memory/automations/workflows payloads 422 — honest limit) with
opened disclosures/menus per tool, keyboard tab-walk inside tools
(indicator/hidden/offscreen/sticky-obscured), empty-form submit
error association. Overflow 0 in every mode incl. 320/landscape.
Chat/composer/sidebar chrome is batch A's — noted only.

## Fixed (4 groups)
1. Invalid fields had no associated error words. Empty-submit
   measured every aria-invalid field (Design brief, New box name,
   Arrow from box, Media job input, Link to save from, Storyboard
   scenes, Pipeline script, What to generate, Coding task, ...)
   with neither aria-describedby nor aria-errormessage — zero
   errormessage in the whole frontend, 44 local markInvalid
   copies, reason only in a fading toast, red mark outliving it
   across tabs. One surface pass (`fixInvalidNotes`) anchors a
   persistent plain note under the field ("Add something in
   "Design brief" first." / "Pick something for ... first." /
   "Check ... and try again."), named in aria-describedby +
   aria-errormessage, removed when the mark clears on first
   input; the observer now watches aria-invalid attribute
   changes. After: NO-DESC 0, notes visible at 390, overflow 0.
2. Field semantics never read the `<label>`: Research "Only these
   websites" (label-only name, comma list of domains) got no
   inputmode/spellcheck/autocapitalize treatment — phone
   keyboards could autocorrect domain names. Hint now includes
   label text; websites/web-address join exact-value rules
   (inputmode=url, spellcheck off). Sidebar Search chats (outside
   the surface observer) gains enterkeyhint=search.
3. Poster stage scroller had no keyboard route at 320px
   (238/264px horizontal scroll, no tabindex/label/role). Now a
   named focusable region with focus ring, like Diagrams preview.
   After: hScrollNoKeyboard 0 at 320.
4. Controls that open to nothing stayed enabled: Email Account
   select with only "No account connected"; Diagrams Open/Copy
   diagram with nothing picked (pressing earned a toast + red
   select). Both disable with the reason in title until there is
   something to pick, matching Poster/Agent pickers; Diagrams
   sync respects the one-operation busy lock.

## Verified not defects
Duplicate ids, dangling refs, aria-hidden focusable, positive
tabindex, table semantics, list structure, new-tab warnings,
tablist selected counts, radio groups, duplicate names, empty
named elements, alt quality, state mismatch, dialog labels,
assertive live regions, details/summary, html lang, tool
tab-walk focus indicator/hidden/offscreen at 1440+390 — all
clean. Filters / Open-a-new-tab aria-expanded without
aria-controls while closed is correct (controls set while open,
removed on close). Empty-value first options meaning a real
default (Fit workspace, Default voice/style, Use current Chat
model, Idea decision —) are deliberate. Agents/Poster empty
selects already disabled with reasons. Sidebar Search chats /
Resize sidebar focus indicator not detected at 1440 — batch A
chrome (also noted fix44). Skip-link overlapping the mobile
topbar on focus is its z-10000 overlay design.

Tests: `tests/test_fix45_c_screens.py` (4) + fix40–44 screens
(33 passed together isolated), surface/poster/diagrams/email
neighbours 87 passed isolated. No push/ZIP.
