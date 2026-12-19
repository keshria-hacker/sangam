# FIX50-A — chat/output/composer/customization premium UI (fix round 50)

Base `03470c59`, branch `fix50-a`, worktree `~/workspace/sangam-fix50-a`.
No redesign, no new features/settings, no push/ZIP. Paper+chalk identity,
transparent assistant output, resting composer geometry held
(788x100 desktop, 374x102 phone, 304x102 at 320, before and after).
Probe: `tests/e2e/probe_fix50_a.py` (real backend + Chromium;
1440x900, 1024x768, 768x1024, 390x844, 320x640; rich injected reply
with thinking/quote/task-list/kbd/wide image/long code language,
length-limit Continue notice, follow-up chips, model menu, More
panel + Mode/Tools/Tune popovers, message More menu, long draft,
keyboard tab walk, dark/oled, Design your Sangam dark, forced
colors + reduced motion). CSS-only batch: one appended FIX50-A block
in `mainfiles/frontend/css/style.css`. Overflow 0 and no page errors
at every size, before and after. Escape closes message/model menus
and returns focus to the opener (verified, not a defect). Code block
stays cream when `data-theme` is flipped directly in the probe —
that bypasses appearance.js, whose auto code theme follows the
effective theme in real use; not a defect.

## Defects fixed (7 groups, measured before → after)

1. **Phone More sub-popovers were cut inside the capped panel.**
   Mode/Tools/Tune expand in flow in the 360px-max More panel:
   Mode list bottom 939 in an 844 viewport (390) and 738/640 (320),
   Tune 965/784, options sliced mid-row at the panel edge with no
   scroll cue; the Tune select was clipped at the popover's right
   edge by its nowrap label at 320; Tune and Activity floated as
   half-width orphan rows. With a sub-popover open the panel now
   grows upward (cap min(84dvh,640px); measured 600px at the
   previous 78dvh cap, Mode list fully visible ending 699 at 390,
   Tune ending 725; 320 panel 499px, lists ending 572/618), Tune
   rows wrap so label and control fit, and Tune/Activity span the
   menu (171→344px at 390, 136→274px at 320).
2. **Coarse-pointer floors the menus missed.** Message More rows
   38px, model provider filter chips 32px, Tune selects 36px and
   its Auto label 24px, search-depth radio labels 17px tall — all
   now 44px on coarse pointers (Auto label re-verified 58x44).
3. **Task lists showed bullet AND checkbox**, and wrapped lines
   fell back under the bullet. One marker (the checkbox) with a
   hanging indent; wrapped text aligns with the first line.
4. **Thinking was the last box in the transparent reply**: a
   purple-filled bordered panel, 17px uppercase summary (owner:
   thinking confuses). Now quiet plain-case text on the background
   ("Thinking · 3 steps"), 32px summary target (44 coarse), open
   steps behind a hairline rail. Details 63→60px desktop,
   108→90px at 390.
5. **Keyboard keys read as plain words** (`kbd` border 0, fill
   transparent). Quiet key cap on Sangam tokens, dark/oled safe.
6. **Long code language name pushed actions to a second row**:
   header 77px at 390/320 with Copy/Run/More below the language.
   The language ellipsises in its lane (200px at 390, 130px at
   320); one slim strip, actions unmoved.
7. **Forced colors: Continue/Send lost their boundary** (border 0,
   white on white). System `ButtonText` border (re-verified
   1px solid); chips/segments were already bordered.

## Verified held / not defects

- Assistant output `rgba(0,0,0,0)` in light/dark/oled/forced;
  blockquote/nested quote transparent with hairline rail; wide
  image fits the column; length notice transparent with Continue
  44px coarse; follow-up chips peek/stretch (fix49) held.
- Design your Sangam dark at 1440/768/390: lanes, segments (44px
  coarse), ranges and preset/accent grids held from fix48/49.
- Keyboard tab walk: composer controls, skip link, sidebar, tabs
  all show a visible focus ring; search input focus shows via its
  accent border. Long draft caps and scrolls (composer 264px
  desktop, 198px phone) with controls reachable.

## Tests

`tests/test_fix50_a.py` (8). Isolated run
(`scripts/run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/s50a`, main-repo venv): fix50_a + fix49_a +
fix48_a_chat + fix47_a + fix46_l_customization + fix46_a_chat +
fix42_a_chat **45 passed**.

## Honest remaining

- At 320px the composer icon controls are 40px (not 44): raising
  them grows the held 304x102 composer or squeezes the model name
  further; left as the deliberate trade.
- Phone Mode list still scrolls inside the grown panel for its
  last options on short screens; the panel edge now shows whole
  rows, but there is no explicit scroll hint.
- Desktop fine-pointer targets stay 32–38px by design (menus,
  message/code actions); coarse pointers get 44px.
- First-load budget: this block adds CSS; the seam owns the
  merged first-load measurement/trim.
- Owner's laptop/phone retest is the real proof; no zero-defect claim.
