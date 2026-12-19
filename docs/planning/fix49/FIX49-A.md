# FIX49-A — chat/output/composer/customization premium UI (fix round 49)

Base `93a89fbb`, branch `fix49-a`, worktree `~/workspace/sangam-fix49-a`.
No redesign, no new features/settings, no push/ZIP. Paper+chalk identity,
transparent assistant output, resting composer geometry held
(788x100 desktop, 374x102 phone, 304x102 at 320, before and after).
Probe: `tests/e2e/probe_fix49_a.py` (real backend + Chromium;
1440x900, 844x390 landscape, 390x844, 320x640, 1024x600; rich
injected reply with long URL/inline-code/table/code, long follow-up
chips, three attachment chips, Design your Sangam + presets +
accent). CSS-only batch: one appended FIX49-A block in
`mainfiles/frontend/css/style.css`. Overflow 0 and no page errors
at every size, before and after.

## Defects fixed (6 groups, measured before → after)

1. **Design your Sangam collapsed at intermediate widths.** The
   FIX48 label lane (9.5em) + control-name lane (9em) left ~60px
   for the segmented control in the 382px panel at 1024px: Mode
   stacked one option per row in a tall oval (group 382x231,
   every segment at x=871, "Look" floating mid-height); at 844
   segments wrapped in a 204px lane. At 641–1200px the lanes now
   stack (group label on top, name lane + control below): 1024
   Mode group 382x135 with segments 3+2 on one lane (x=728),
   Text 499→281px tall; 844 groups 321→263 / 267→209. Desktop
   1440 lanes unchanged (segments still start x=876).
2. **Short-height landscape welcome was hidden behind the
   composer.** At 844x390 the subtitle was cut by the composer
   and all four starters sat behind it (y=322–424 vs composer
   y=273–381) — the empty state offered nothing tappable. At
   max-height 560px: decorative mark and key hints step aside,
   title 24px, subtitle one line, starters one row of four
   (y=190, 190x59, bottom 249, clear of the composer at 273).
3. **Three attachment chips ate the phone composer.** Chips
   stacked full-width (280/173/280px at 390), chip lane 245px,
   composer 347px tall at both 390 and 320. Now two per row
   where they fit (172px each at 390, lane 164px, composer
   266px) and the lane caps at 168px with its own scroll at 320
   (composer 270px); a single chip keeps its full card. The
   coarse 44px preview-name floor also wins on tablets now
   (32px at 844 coarse before; chip 61→73px there is the trade).
4. **Long follow-up chip filled the phone screen.** A long
   suggestion was 332px wide with no peek of the next chip, and
   row-mates floated at mixed heights (44px beside the 52px
   two-line chip). Capped at min(272px, 78vw) — next chip peeks —
   and the row stretches to one height (all 52px, label centred).
   Note: the cap needed `.chat-followups` specificity because
   `surfaces.css` (loaded after `style.css`) sets chip max-width.
5. **Preset gallery rows were ragged.** Only the current card
   carries the "Current" badge, so rows measured 237/183px on
   desktop (254/200 phone) with empty bottoms. Description lane
   reserved (2 lines desktop, 3 phone), badge pinned to the card
   foot, non-current cards reserve the badge lane: rows now
   237/218 desktop, 254/235 at 844/390.
6. **Accent and tab-bar choices wrapped ragged on phones.**
   Accent swatches wrapped 4+2, tab-bar buttons 3+1 with Reset
   orphaned on its own row. Equal grids now: swatches 3x2,
   tab-bar 2x2, every button the same width.

## Verified held / not defects

- Assistant output transparent, long URL/inline-code/unbreakable
  word wrap inside the column, wide table scrolls in its lane
  (416px table in 370/300px lane, page overflow 0), code header
  language-left/actions-right with 44px coarse targets, message
  actions 44px coarse and visible on touch, user bubble lane
  held. No white/black box.
- Resting composer, desktop design lanes, phone segmented grid
  and More menu unchanged from FIX48-A measurements.

## Tests

`tests/test_fix49_a.py` (7). Isolated run
(`scripts/run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/s49a`, main-repo venv): fix49_a +
fix48_a_chat + fix47_a + fix46_l_customization + fix46_a_chat
**30 passed**.

## Honest remaining

- Preset rows still differ by ~19px where a description runs to
  a fourth line (Paper at phone widths); reserving four lines
  everywhere would leave most cards visibly empty.
- At 320px attachment chips still stack one per row (two would
  leave ~50px for the name); the lane scrolls instead, so the
  third chip is one swipe down inside the composer.
- Wide tables/code still scroll sideways on phones with no fade
  hint; the cut column itself is the affordance today.
- First-load budget: this block adds CSS; the seam owns the
  merged first-load measurement/trim.
- Owner's laptop/phone retest is the real proof; no zero-defect claim.
