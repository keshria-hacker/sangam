# P39-UI32-CUSTOM — UI round 32 (Email, Calendar) + customization depth

Branch `p39-ui`, base `19decf52` (Phase 38 COMPLETE). Counts 729/4/0
unchanged; language held; flagged decisions untouched; no
push/packaging. Root `DESIGN.md` followed and updated (UI32 line,
"+" menu, letter spacing/exact width, saved-theme tab bar). Phase 23
laws kept exact: compact composer default (130.6px measured), no
duplicate title bar, sidebar toggle untouched, 43px see-through tab
strip default, draft never lost (probe-checked across a
picker/settings trip). RESUME/CODEX/CHANGELOG/ARCHITECTURE are the
coordinator's — not edited here.

Shape change for the coordinator: **settings 164 → 168**
(`pickerStartHere`, `pickerHiddenFeatures`, `letterSpacing`,
`chatColumnWidth`); no new route/table/tool/step type/tab, no Alembic
migration (settings ride the existing per-user blob,
server-validated in `backend/schema_migration.py` mirroring
`settings_schema.js`, incl. content validators for the picker lists
and the saved-theme `tabBar` field). First-load **449,895 B gz**
(< 455,000; +1,230 on the 448,665 baseline — picker/schema/appearance/
CSS are eager, Email/Calendar/personalization/studio stay lazy).

Honest headline: **literal 100% customizable is still not claimed.**
The remaining-fixed list at the end is the updated truth.

## UI round 32 — Email and Calendar tell the truth

Surfaces rounds 17–31 had not carried deep. Classes hunted:
fake-empty/fake-success, duplicate submit/spend, lost typed words,
stale results presented as current, confirmation carried to edited
words, contradictory siblings, silent drops, dead-end errors.

### Email (`email/email.js`)

- **Typed draft words silently discarded (P1):** opening
  Compose/Edit/Reply/Copy or cancelling replaced whatever was typed
  in the draft editor; the connect form (incl. the app password) had
  the same hole. Both now snapshot their fields and ask before
  discarding, with a dialog-edit recheck; declining keeps the words
  (a created reply/copy draft still waits in the list).
- **Words typed while saving wiped (P1):** the success close erased
  edits made during the save. They now stay in the editor on the
  saved draft, named unsaved.
- **Stale send (P1):** sending from the list while the editor held
  newer unsaved edits to that draft sent the older saved words while
  the screen showed different ones. The send is now held in plain
  words ("Save your changes first…"). Email still never auto-sends;
  the confirm dialog is unchanged.
- **Ghost editor (P2):** deleting (or sending) the draft open in the
  editor left it editing a deleted/sent id; it now closes with a
  plain note.
- **Loads lied (P1/P2):** a failed message load after first paint
  was an unhandled rejection with the stale list standing as
  current, and the ticked selection was cleared before the fetch;
  draft loads were unsequenced (slow earlier search overwrote a
  newer one) and failure wiped the shown drafts; show-more could
  double-fire; folder-load failure was silent. Lists now stay,
  labelled "may be out of date", with retry in place; selection
  clears only on success; draft loads are sequenced.
- **Stale reader / wiped query (P2):** switching account/folder
  left the previous message in the reader, still reply-able; server
  search wiped the typed query (and anything typed while it ran).
  The reader clears on switch; the query stays. Reader actions
  (reply/AI-reply/triage/mark-seen) are one-at-a-time siblings now;
  attachment download uses the real filename, not button text.

### Calendar (`calendar/calendar.js`)

- **Typed event edits silently discarded (P1):** opening another
  event/day/New, cancelling, or duplicating replaced unsaved edits;
  words typed while saving were wiped by the success close. Same
  snapshot/ask/keep-named-unsaved treatment as Email; re-saving
  after a kept edit updates the saved event, never duplicates it.
- **Sibling races (P2):** save/skip/duplicate/delete each guarded
  only themselves; subscription sync/remove likewise; export could
  double-download; import could double-fire. One at a time now.
- **Window loads unsequenced + dead-end failure (P1):** a slow
  earlier month could land under the newer title; a failure wiped
  the grid. Loads are sequenced; failure keeps the shown calendar
  labelled possibly out of date with retry (first-load failure
  keeps the plain error panel). Subscription refresh failure no
  longer wipes the list. Chip opens are sequenced (slow earlier
  event cannot replace the last-clicked editor).
- **Search dishonesty (P2):** clearing search did not stop an
  in-flight search resurrecting results; a failed search/load-more
  wiped shown matches. Clear invalidates in-flight; failure keeps
  matches labelled with retry. Subscribe reset wiped a next link
  typed while subscribing; it is kept and named.

## Customization depth — recorded gaps closed

1. **"+" menu is the user's** (the P38-CUSTOMIZE deferral):
   `pickerStartHere` (chosen Start-here jobs, user order, max 10,
   empty respected, unreadable stored list falls back to shipped)
   and `pickerHiddenFeatures` (hidden from groups, Start here,
   picker search and Pages name hints — still reachable from Pages
   and Ctrl+P, so hiding never removes a destination). Friendly
   editor in Personalization › **Your + menu** (move up/down,
   remove, add, grouped hide checkboxes, reset; applies right
   away, focus restored, details stays open while ticking); the
   picker itself gains a quiet **Customise this menu** entry that
   deep-links there. Both keys are friendly-editor-only (no raw
   JSON row), searchable, export/import, resettable, and
   content-validated server-side (unique well-formed feature ids;
   unknown ids filtered by the registry, never invalidating the
   stored choice).
2. **Saved themes capture the tab-bar look** (P38-TABBAR leftover):
   optional `tabBar: {style, opacity}` captured on save, restored
   on apply, carried on duplicate and through export/import,
   validated identically in JS and backend; a theme without the
   field leaves the current tab bar untouched (the accent-preset
   presence rule).
3. **Letter spacing** (`letterSpacing`: Normal/Wide/Wider) — plain
   Appearance control; Normal writes no rule, so reset is exact.
4. **Exact chat width** (`chatColumnWidth`): 0 keeps the Widescreen
   preset; 560–1600 sets exact pixels for messages + composer
   together (out-of-range held to the range, named in the
   description). Closes "chat column exact pixels: 4 presets".

All new settings: defaults reproduce previous behaviour exactly,
per-row Reset (picker pair via the editor's reset), searchable,
live apply, server-validated (invalid stored values reset to
default on migration, 422 on PUT via the existing pipeline).

## Remaining fixed surfaces, with reasons (not literal 100%)

Updated from P38-CUSTOMIZE; closed items removed, nothing silently
dropped:

- **Syntax-highlight palette (`--hljs-*`):** preset-linked to the
  code theme by the standing D-FIN-2 decision (3 code themes).
- **Raw type-scale steps, spacing scale, z-index, shadows, motion
  durations:** internal tokens; font size, UI scale, density, line
  spacing, letter spacing and corner style cover the user-visible
  effect without breaking hierarchy/layout invariants. Sanitized
  custom CSS is the developer-depth escape hatch (incl. word
  spacing).
- **Sidebar destinations:** law — New chat, Search, profile only;
  their words are renamable. **Logo/icon family:** one brand, one
  icon set (DESIGN.md). **Welcome artwork set:** curated; choice of
  art/greeting/shloka/language is the user's. **Composer height:**
  auto-grows within fixed bounds; size/words/transparency/tint/
  spacing/corners/buttons are customizable (P38-COMPOSER).
  **Accent presets:** 3 one-click, any colour via the picker.
  **Per-tab themes:** global only (D-FIN-5). **Language
  expansion:** held by Abhishek's standing instruction.
- **Inspector panel width:** fixed 300px, not merged into the side
  panel (P38-ARTIFACT-PANEL leftover; different job). **Panel
  auto-open on generation:** deliberately not (focus yank).
  **Embedded web-browser panel:** sites refuse framing; revisit
  only with a proxied reader view as its own batch.
- **Preset gallery themes** do not carry a tab-bar look (only
  user-saved themes capture one); applying a preset leaves the tab
  bar as the user set it.

## Evidence

- Failing-first `tests/test_p39_ui32_custom.py` (10 tests, 10 failed
  on base, 10 passed after): Email/Calendar honesty pins, schema
  defaults + friendly-editor-only, backend mirror + content
  validators + migration reset, picker wiring, live-apply wiring,
  saved-theme tab-bar JS+backend validation and export/import
  round-trip via real Node import.
- Neighbours (isolated runner, `--scratch-dir /dev/shm/s39ui`):
  new suite + p38-customize/tabbar/ui31 + saved-themes + settings
  API + export/import cluster + extensibility + design tokens +
  calendar/email/personalization + bb-tabs + tabs-refine =
  **252 passed / 1 failed**, the failure being
  `test_memory_export_downloads` (embeddings external-connection
  artifact; passes standalone with `--cached-embeddings`, 1/1).
  Perf/composer/sidebar-border/artifact-panel/p23-compact =
  **29 passed** (first-load budget + 452k tripwire hold).
- Chromium probe `tests/e2e/probe_p39_ui32_custom.py` (real
  backend, fresh account, fetch-level delay/failure injection,
  desktop 1280×900 + mobile 390×844, internal only):
  **36/36 PASS, 0 page errors** — welcome first, 43px see-through
  strip, 130.6px composer, Start-here default/custom order/hidden/
  reset, chat draft surviving the trip, letter spacing + 900px
  width live and reset exact, saved theme capturing tint 0.5 and
  restoring it over Solid, Email discard-ask/keep, stale-send
  hold, typed-while-saving kept, failed-load label + retry,
  Calendar discard-ask/keep, typed-while-saving kept, search
  failure keeps matches, cleared search does not resurrect, no
  horizontal overflow either width.
- `node --check` clean on all 149 non-vendor frontend modules;
  design-slop 0 FAIL / 1 deliberate WARN; icons clean; ruff clean
  on touched tests; `git diff --check` clean.

## Leftovers (honest)

- Full smoke/tabs harness runs are the coordinator milestone's;
  this batch verified the changed surfaces in the probe.
- Live legs unproven as ever: a real mailbox sync/send, real
  calendar subscription sync, real phone pairing (not claimed
  working), physical screen reader, laptop retest.
- Toast/status-only validation may remain on surfaces beyond
  Email/Calendar; the patterns here (snapshot + ask-before-discard
  with dialog-edit recheck, keep-named-unsaved on save, hold the
  stale send, keep-the-list labelled on load failure, sequenced
  loads, sibling busy) are in each touched module to copy.
