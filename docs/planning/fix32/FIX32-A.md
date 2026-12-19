# FIX32-A — chat/composer premium placement

Base `5058bc63`, branch `fix32-a`, worktree
`~/workspace/sangam-fix32-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge; input text >= message text; states never move other
controls; suggestions belong under the reply) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix32_chat.py` + `probe_fix32b_chat.py`
before, `probe_fix32c_chat.py` after — real backend + Chromium,
internal screenshots only, no page errors, overflow 0. Owner
guards: desktop composer **788x100 before and after**, phone 390
composer **374x134 before and after** (now also with follow-up
chips on screen). Clean as measured (no change): typing/token
counter, stop-in-Send's-corner, hover meta (time expands 0->55px
with nothing after it to shift, CLS 0), drag-over, one menu at a
time, message More, RTL/emoji, draft saved to storage, scroll-to-
latest centred 12px above the composer, image attachment refused
plainly when the model cannot take images, duplicate-looking
toasts were probe-selector artefacts (dedup already works),
hidden message-menu items are display:none (not tabbable).

## Defect groups fixed (5, measured before -> after)

1. **Follow-up chips lived inside the composer and moved it.**
   Chips landing grew the composer 100->142px at 1440x900 (stream
   CLS 0.021->0.025) and 134->280px at 390x844, where chips
   wrapped into four rows 146px tall and squeezed the
   conversation; the same chips then stayed up through the next
   reply. Chips now sit in the message flow under the reply they
   belong to (pinned chat + workspace template), one scrolling
   row at every width on the message-column edge (x461 desktop,
   x10 phone), fade while more sits past the edge, leave the
   moment a new turn starts, and scroll into view only for a
   reader already following the bottom. After: composer 788x100
   / 374x134 with chips landed, chip row 44px both widths, chips
   gone 350ms after sending the next question, landing adds no
   CLS (0.021 before and after landing; the 0.021 is streaming).
2. **Typed text smaller than the reply.** Input was 15px under
   16px/27.2 assistant prose (reference: input >= message; left
   as a density choice in FIX31). Desktop input is now prose
   size, still growing with the user's font setting. After: 16px,
   one-line slot still 36px, composer still 788x100, multiline
   growth 36->58->82px for 1/2/3 lines.
3. **Edit Save clickable while empty.** Clearing an edit left
   Save enabled; clicking only toasted "Message cannot be
   empty". Save now disables live while the edit is empty or
   whitespace (and re-enabling after a save attempt respects
   that), and the edit box matches the user bubble's size at
   every font setting instead of fixed 14px. After: disabled
   empty, enabled with words, Enter-save toast guard kept.
4. **Format bar Escape dead from the message box.** Opening
   Format focuses the textarea, but Escape only closed the bar
   when focus was inside the bar itself. Escape in the textarea
   now closes it (aria-expanded false), while a running reply
   and open menus keep their own Escape first. After: bar open
   -> Escape -> closed, focus stays in the box.
5. **Attachment chip was a 67px block for a name and a size.**
   Padding/line-height tightened to one deliberate card; remove
   target (36px, 44 coarse) and phone floor unchanged. After:
   212x61px, composer growth for one chip 77->71px.

First-load: the fix13 chatbox pin (<=455,000 B gz) passes in the
suite below; no budget change claimed beyond that.

## Tests

- `tests/test_fix32_chatui.py` (7 pins) + fix31/30/29/28/27/26/
  21 chat, fix13 chatbox, fix6 chat, fix17/19 UI: **104 passed,
  1 failed** isolated (`run_isolated_tests.py
  --cached-embeddings --scratch-dir /dev/shm/sangam-fix32a`).
  The one failure is pre-existing at base: `test_fix19_ui`
  asserts no `max-width` anywhere after the FIX19 CSS block,
  which FIX31's 431-640px menu media queries already broke
  (present at `5058bc63`, untouched here).
- Probe after-run: chips in flow at 1440x900 + 390x844, composer
  constant both, chips leave on send, input 16px, edit Save
  states, format Escape, file chip 212x61, no page errors.

## Honest remaining

- Composer is still two-row (textarea over controls), busier
  than ChatGPT's single row; mic still lives behind More, not
  in the row; cold local first reply unchanged.
- Queue-while-streaming and Stop could not be exercised: the
  mock reply finishes before a second message can be typed.
  Queue code paths were read, not proven live here.
- Reload lands on a fresh chat; the typed draft is saved under
  its chat and returns when that chat is reopened, but the
  conversation itself is not restored on reload. Bigger app
  behaviour, not changed in this round.
- Short windows with attachment chips + many lines still leave
  little conversation; textarea cap is 40dvh already.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
