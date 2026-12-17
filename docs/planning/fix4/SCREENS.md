# FIX4-SCREENS-CLS — remaining layout shift hunt + fix (fix-and-perfect round 4)

Branch `fix4-screens` from `7ac47928` (fix round 3 seam, phases
STOPPED). No new features, counts unchanged **729/4/0**, no new
route/table/tool/step/tab/setting, no migration, language held,
flagged untouched, no merge, no push. RESUME/CODEX heads are the
coordinator's — not edited here.

## Method (black-box, real backend + Chromium, text-only)

All 36 screens (6 destinations + 30 feature sections), fresh page
per screen, desktop 1280×900 + mobile 390×844: CLS with shift
sources, document overflow, whole-document touch targets, running
animations (layout-property / double / infinite), unnamed/unlabelled
controls, duplicate ids, raw wording, page errors. Targeted:
mobile composer height timeline, settled panel heights, tab-switch
timing + long tasks, scroll frame gaps on card walls, chat screen.

Clean before fixes: zero document overflow on all 36 screens both
viewports; no page errors; no layout-property or double animations;
mobile 44px targets clean whole-document (round 3 floors hold);
mobile input font ≥16px (no focus zoom); tab switches show no blank
frame (min frame height = full body height) and no mobile long
tasks; scroll median frame gap 17ms everywhere (desktop card-wall
p95 50–83ms on jump-scroll, recorded below).

## Defects found and fixed

1. **Mobile composer grew on open (P1).** Controls wrap 46→94px
   when the model pill/provider meta populate ~0.5s in; composer
   102→150px, shifting the whole chat (CLS 0.051 alone, mobile chat
   total 0.092; polluted any screen opened before settle). Reserve
   the settled two-row controls height ≤760px. After: composer
   height 150→150 stable.
2. **Knowledge tab row inserted late (P1).** Section tabs assembled
   after first paint pushed the open panel down 79px on phones
   (CLS 0.053 on every Knowledge screen; Knowledge 0.078, Files
   0.082 mobile). Shell renders a same-height reserve assembly
   removes; stats chips reserve raised to settled 65px on phones.
   After: Knowledge mobile 0.066, Files 0.054, desktop 0 / 0.096.
3. **Security catalog (P1).** ~1,543px settled list from a one-line
   loading note pushed New run/Past checks through the viewport
   (desktop CLS 0.135). Loading-state reserve past one viewport.
   After: 0.031 desktop / 0.038 mobile.
4. **Email (P1).** Desktop CLS 0.102: nav rewrapped as the account
   select filled, list loading→empty grew the layout, then the
   layout oscillated 417↔423px shifting Drafts 6px (0.116 from that
   alone). Fixed select width + no-wrap toolbar on desktop,
   loading-state list reserve, status-line reserves, layout
   minimum. After: 0.072 desktop / 0.034 mobile.
5. **Night / Workflows / Activity panels (P2).** Scheduler line
   inserted 37px desktop / 74px mobile above caps (Night 0.114
   mobile); workflow list and activity panels settled at heights
   unlike their loading lines (Workflows 0.100, Activity 0.089
   mobile). Settled/loading-state reserves. After: Night
   0.058/0.077, Workflows 0.041/0.085, Activity 0.055/0.085.
6. **Settings About / Home (P2).** About body loading→266px desktop
   pushed Shortcuts (0.070); Home everyday section settled 486px
   vs 24rem reserve and "Needs attention" showed Loading then hid
   itself when empty, collapsing the page (Home 0.067 desktop).
   About loading reserve; everyday reserve to settled height;
   Needs attention now stays with plain "Nothing needs your
   attention right now." After: Settings 0/0.002, Home 0.044/0.036.
7. **Templates / Automations / Diagrams / Image / Engineering
   (P3).** Async legs bouncing sections (CLS 0.05–0.075):
   My-prompts loading reserve, diagrams editor-row reserve, image
   style-row minimums, engineering list reserve. After: Templates
   0.050/0.013, Diagrams 0.061/0.040, Image 0.002/0.075,
   Automations 0.071/0.059 (no single reserve identified; recorded).

All 13 worst screens now measure CLS < 0.1 on both viewports
(probe threshold), most well under; none claimed zero.

## Verification

- `tests/e2e/probe_fix4_screens.py` (new, standalone): **32/32
  PASS** — CLS < 0.1 on the 13 worst screens both viewports, all
  36 screens open with no overflow and no page errors, mobile 44px
  targets whole-document, mobile composer height stable, Home
  plain empty state.
- `tests/test_fix4_screens.py` (new static pins, 5) + fix2/fix3
  screens + composer/tabs/night/email neighbours via isolated
  runner (`/dev/shm/f4scr` scratch): **54 passed**.
- Design-slop gate 0 FAIL / 1 WARN (pre-existing); frontend modules
  186/186 parse+link. Full tabs 406 + smoke 155 not re-run in this
  batch — coordinator seam should re-run them.

## Remaining / honest leftovers

- CLS reduced, not zero: worst remaining Files desktop 0.096,
  Workflows/Activity mobile 0.085, Night/Image mobile 0.075–0.077,
  Automations desktop 0.071, Email desktop 0.072 (6px list-panel
  oscillation remains). Values vary run to run with backend timing.
- Desktop tab switches still show 50–105ms long tasks (already-open
  tabs re-render); mobile none. Desktop card-wall jump-scroll frame
  p95 50–83ms despite content-visibility. Neither fixed here.
- Mobile composer is still tall (150px settled at 390×844) — now
  stable, not redesigned. Unnamed-control probe hits were label-
  associated fields (accessible name via `<label>`), not defects;
  one empty library button seen once was not reproduced.
- Owner laptop/phone retest still pending for everything; nothing
  here is claimed fixed for Abhishek until he retests.
