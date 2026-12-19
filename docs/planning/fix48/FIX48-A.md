# FIX48-A — chat/output/customization premium UI (fix round 48)

Base `aad45942`, branch `fix48-a`, worktree `~/workspace/sangam-fix48-a`.
No redesign, no new features/settings, no push/ZIP. Paper+chalk identity,
transparent assistant output, composer geometry held. Probe:
`tests/e2e/probe_fix48_a.py` (real backend + Chromium; empty state,
rich reply, 12-line draft, More menu, Tab walk, Design your Sangam
Paper/Ink at 1440/390/320, coarse touch on phones). CSS-only batch:
one appended FIX48-A block in `mainfiles/frontend/css/style.css`.

## Defects fixed (4 groups, measured before → after)

1. **Design your Sangam controls started wherever wrap flow left
   them (desktop).** Segmented groups began at x=598/680/725/741/
   772/794/828 — no lane, exactly the "random placement" the owner
   rejects. Now a grid: group label lane (9.5em) + control-name lane
   (9em), every segmented group starting at x=873, one control per
   row. Sliders were 129px with empty space beside them (background
   strength 0–100 in 129px ≈ 6px per step): 224px desktop, filling
   the row on phones (285px at 390, 215px at 320), value beside the
   track. Phone segmented grid (FIX47-A) unchanged.
2. **320px composer crushed the model name to 31px ("Mo…").** Five
   44px buttons left the model button 64px. At ≤380px icon buttons
   step 44→40px and gaps close; the controls row keeps its 44px
   height so the composer does not shrink. Name 31px → 55px
   ("Mock (s…"), composer held 304×102 at 320, 374×102 at 390,
   788×100 desktop, overflow 0 everywhere.
3. **Phone More menu lost its icons and submenu chevrons.** The
   narrow-composer icon-hiding rule also matched inside the menu,
   so Chat/Tools/Tune showed no chevron affordance and rows were
   bare text; the "My sources only" checkbox row sat 6px off its
   neighbour at 12px type beside 14px rows. Menu now keeps an 18px
   icon lane, chevrons at the row edge, checkbox row 44px on the
   same line and type size as every other row.
4. **Phone user bubble was a full-width sheet** (`max-width:100%`,
   370px at 390 / 300px at 320, edge to edge). Now 88% (326px /
   264px), right-hand lane like desktop's 75%; short messages still
   fit-content. Long prompts wrap a little taller — the deliberate
   bubble trade every reference makes.

## Verified held / not defects

- Assistant output transparent: `.msg.assistant`/`.msg-body`
  computed `rgba(0,0,0,0)`, 0px border, no shadow, Paper and Ink,
  all widths. No white/black box.
- Overflow 0, no page errors, focus outlines visible on Tab walk,
  segmented groups `role=group` + `aria-labelledby`, segments
  `aria-pressed`, 16px phone input font, draft grows composer
  (788×264 desktop / 374×198 phone for 12 lines) and clears back
  to held geometry.
- One after-probe run's sends did not land under parallel-agent
  load (draft preserved, no message); probe send now retries and
  the rerun landed both messages. Not a CSS regression.

## Tests

`tests/test_fix48_a_chat.py` (6). Isolated run
(`scripts/run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/s48a`, main-repo venv): fix48_a_chat +
fix47_a + fix46_l_customization + fix46_a_chat **23 passed**.

## Honest remaining

- Very long model names still ellipsize on phones (deliberate);
  55px at 320 now vs 31px, full name in dropdown/title. Icon
  buttons at ≤380px are 40px, below the 44px coarse floor used
  elsewhere — the trade that buys the readable model name.
- Design panel is taller on desktop (one control per row); that is
  the aligned-lane trade, page scrolls as before.
- Mock echo truncates before code/table markup, so rich code/table
  rendering was not re-measured this round (covered by FIX45-A).
- Owner's laptop/phone retest is the real proof; no zero-defect claim.
