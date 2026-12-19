# FIX23-UI — composer surfaces: one at a time, opens on click

Base `00a7a839` (729/4/0), branch `fix23-ui`, worktree
`~/workspace/sangam-fix23-ui`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus anchored and quiet, states never move other
controls) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix23_ui.py` (composer states, chips,
token dialog, More/Mode/Tools/Tune, model no-match, dark, phone)
+ `probe_fix23b_ui.py` (true multiline, slash, Format, Sources
timing/stacking, popover scroll, messages) — real backend +
Chromium at 1440x900/1024x768/1440x600/768x1024/390x844;
internal screenshots only, no page errors, overflow 0.
Owner guards: phone 390 composer **374x134 before and after**;
desktop composer 788x100 at 1440; multiline growth clean before
and after (36->78->190->200px cap, controls fixed); chips,
Format bar (762x37, 32px buttons), follow-up chips and message
chrome measured clean, unchanged.

## Defect groups fixed (5, measured before → after at 1440px)

1. **Three composer menus stacked open at once.** Sources
   (462,483 786x300) + More (736,389 320x393) + model menu
   (474,342 360x440) all floated over the chat together (model
   button `stopPropagation` defeated More's outside-click close;
   Sources had no exclusion at all). Escape closed only Sources
   and stole focus to its button under the two remaining menus.
   Now one surface at a time at every probed width: opening any
   of Sources/More/model closes the other two (model opening
   announces via `sangam:composer-surface-open`, since models.js
   cannot import chat.js); Escape returns focus to the model
   button with nothing left open.
2. **Sources panel opened seconds after its click.** Three
   sequential fetches ran before unhiding: measured 141ms-3.2s
   of nothing, `aria-expanded` still false, Escape/clicks during
   the wait lost, then the panel popped open over whatever the
   user had moved on to. Now it unhides on the click (23-42ms
   measured) with loading hints holding each lane, fetches fill
   in parallel, and closing during the load bumps a sequence so
   a late answer can never reopen it.
3. **Mode/Tools rows ragged.** Descriptions wrapped 1-4 lines:
   rows 54/71/88/105px, Mode sheet scroll 834px in a 391px box.
   Descriptions clamp to two lines (full text stays in the DOM
   for assistive tech): rows 54/71px, scroll 767px. Tune selects
   34->36px, Reset 36px at 13px (was 12px).
4. **Model menu jumped while searching.** A no-match search
   shrank it 440->196px, moving the search field 244px under
   the typist; search-clear was 28x20 and provider filters 28px
   beside 46px rows. The list lane now holds a floor
   (`min(300px,40dvh)`): no-match menu 431px, search moves 9px;
   clear 32x32, filters 32px.
5. **Dialog/panel edges off the grid.** Budget (token) dialog h3
   at UA 16.38px beside the 17px title, list text 21px off the
   title edge — now 14px chosen type, 18px list indent, dialog
   328->316px. Sources and slash panels sat 1px inside the
   composer edge (462/786 vs 461/788) with sources text 5px off
   the composer text axis — both share the outer edge now,
   sources text on the 21px axis.

All CSS is `>=641px`; the JS exclusion/instant-open behaviour is
width-independent and geometry-neutral on phones.

## Tests

- `tests/test_fix23_ui.py` (7 pins) + neighbours (see commit):
  isolated via `run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/s23ui`.
- Probe after-runs: one surface at a time at 1440/1024/600h/768,
  Sources visible 23-42ms, Mode rows 54/71, model no-match
  360x431, token h3 14px, phone composer 374x134; no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest
  after a push he instructs is the real proof.
- Sources panel height still settles as lanes fill (331px
  loading -> 300px loaded in the empty state); it no longer
  delays or stacks, but the settle is visible on slow loads.
- Mode descriptions over two lines are visually clamped (full
  text in DOM/assistive tech, no tooltip).
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
