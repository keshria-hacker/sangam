# FIX31-A — chat/composer premium placement

Base `0ed47c45`, branch `fix31-a`, worktree
`~/workspace/sangam-fix31-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(a menu never clips off-screen; it scrolls inside itself) +
`DESIGN.md`.

Probes: `tests/e2e/probe_fix31_chat.py` (CLS load/typing/stream/
hover, token-counter shift, menus, slash/@, drag-over, tab/focus
rings, message More, edit, RTL/emoji, dark, phone),
`probe_fix31b_chat.py` (real-visibility menu geometry vs anchor at
1440x900→480x800, resize-while-open, one-menu-at-a-time, sources,
drag state, Thinking) before, `probe_fix31c_chat.py` +
`probe_fix31d_chat.py` after — real backend + Chromium, internal
screenshots only, no page errors, overflow 0. Owner guards: phone
390 composer **374x134 before and after**, model sheet 352px and
More 358x298 unchanged; desktop composer 788x100 (788x142 with
follow-ups) unchanged. Clean as measured (no change): load CLS 0
desktop / 0.016 phone, typing CLS 0 with Send pinned x1200 while
the token counter grows leftward, stop swaps into Send's exact
36x36 corner, hover meta CLS 0, focus outlines 2px unclipped,
drag-over dashed outline with no layout move, one composer menu
at a time with Escape returning focus, sources panel on-screen at
1280x500, message More menu, edit geometry, RTL/emoji wrap,
collapsed Thinking body rect is phantom (response sits 8px under
the summary; nothing paints or reserves space).

## Defect groups fixed (4, measured before → after)

1. **Model menu clipped off the top in short windows.** The CSS
   cap `min(440px,100dvh-120px)` ignored where the composer sits:
   y=0 at 1440x600, y=-40 at 1440x500/450, y=-43 at 800x500 and
   720x450 — the focused search input cut off. Resize-while-open
   stranded it the same way (y=-40 after shrinking to 480 tall).
   `fitModelDropdown()` now caps height to the space above the
   anchor on open and on resize; the list scrolls inside and the
   selected model stays visible. After: y=8 at every size down to
   1440x400 (360x232), resize 900→480→900 re-fits (306px, then
   back to 440px).
2. **More menu flipped down off the bottom.** Top<8 flipped it
   below the composer unconditionally — right for a mid-screen
   workspace composer, wrong in chat: bottom 837 in a 500px
   window, 752/450, 803 after resize to 480; most rows
   unreachable. It now flips only when below truly has more room
   (and caps to that room); otherwise it caps to the space above
   and scrolls inside, like the message menu (FIX27-A). After:
   y=8, 320x332 at 1440x500, drill-in + last row reachable by
   scroll at 450 tall.
3. **Slash/@ menus shared the anchoring flaw.** Fixed 320px cap
   above the composer clipped the first commands in short
   windows. Both now cap to composer-top space on render. After:
   slash 440x282 y=9 at 1280x450, 440x232 at 400 tall, active
   item stays visible arrowing to the end; trigger menu same.
4. **431-640px menus ballooned to composer width.** Model menu
   602px at 640, 522 at 560, 442 at 480, snapping to 360px at
   641; More 400px two-column vs 320px single-column desktop.
   Reference menus are 320-360px lists. Model capped 360px at
   431-640; More single-column 320px there for fine pointers
   (split-screen/zoom). Phones <=430 keep their sheet, coarse
   tablets keep two-column More. After: 360/320 at 640/560/480/431.

First-load budget: additions measured 455,578 gz against the
455,000 pin; comments/code trimmed until the pin passed again
(<=455,000).

## Tests

- `tests/test_fix31_chat.py` (5 pins) + fix30/29/28/27/26/21
  chat, fix13 chatbox, fix6 chat: **83 passed** isolated
  (`run_isolated_tests.py --cached-embeddings`; scratch under
  `~/workspace/.sangam-fix31a-scratch` because `/dev/shm` was 88%
  full from parallel workers — same isolation).
- Probe after-runs: every menu on-screen (off-screen flags all
  zero) at 1440x600/500/450/400, 800x500, 720x450, 640/560/480/
  431x800, resize-while-open both ways, slash/trigger at
  1280x500/450/400, capped-menu scrolling, phone 390 unchanged,
  no page errors.

## Honest remaining

- Composer is still two-row (textarea over controls), busier
  than ChatGPT's single row; cold local first reply unchanged.
- Follow-up chips landing still grow the composer 100→142px and
  shift the conversation (stream CLS 0.025 measured); moving
  them into the message flow is a bigger change, not done here.
- Input text 15px vs assistant 16px on desktop (reference says
  input >= message); left as the shipped density choice.
- Short windows with chips + follow-ups + many lines still leave
  little conversation; textarea cap is 40dvh already.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect.
