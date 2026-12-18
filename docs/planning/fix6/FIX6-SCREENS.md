# FIX6-SCREENS — filled-account CLS + deeper UI hunt (fix-and-perfect round 6)

Branch `fix6-screens` from `1b8391d9` (FIX5 seam, phases STOPPED).
No new features/tools/functions/settings, counts unchanged
**729/4/0**, no new route/table/tool/step/tab/setting, no
migration, language held, flagged untouched, no merge, no push.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (black-box, real backend + Chromium, text-only)

All 36 screens (30 tabs + sections) desktop 1280×900 + mobile
390×844: fresh normal, filled normal, filled slow-API (700 ms
delay), and filled warm (each screen opened once before
measuring — the owner's daily second-open case, when remembered
shapes are in place). Filled account is real, seeded through the
API: 14 chats, 10 projects, 12 notes, 10 workflows, 8
automations, long names throughout. CLS with shift sources,
overflow, page errors, mobile 44px targets whole-document,
double/layout/infinite animations, unnamed/unlabeled controls,
duplicate ids, raw undefined/NaN/null text, small field text.
Plus the fix5 place-keeping checks (scroll/title/caret, plain
empty/error, malformed rows).

Baseline before: fresh worst Activity mobile 0.017, Templates
desktop 0.015, Automations mobile 0.015, Home 0.009/0.012,
Files desktop 0.006 this run (0.023 in fix5). **Filled slow was
the real story: Home 0.333 desktop / 0.123 mobile, Workflows
mobile 0.307, Automations desktop 0.163, Diagrams 0.031/0.015.**
Filled warm all-36 also exposed Files desktop 0.166 and
Projects 0.105 desktop / 0.263 mobile, which the empty-account
reserves never showed.

## Root cause

Reserves and skeletons were shaped for the empty account. A
filled list settles many times taller than its one-line loading
note, so everything below it is pushed through (and off) the
viewport. Fixed-shape reserves cannot match both accounts.

## Defects found and fixed

1. **Remembered settled shape (P1).** Loaders remember how many
   rows/cards settled last time (`rememberedCount` in
   surface.js) and render that many skeleton rows/cards shaped
   like the settled content on the next open: Home notes/
   activity/recent/needs, My prompts, automations/triggers/
   integrations, workflows/templates, My agents, Projects.
   Home everyday also remembers its settled height per viewport
   bucket. First-ever filled open still shifts (nothing
   remembered yet); every open after that reserves its own shape.
2. **Home first page capped (P1, clutter).** Quick notes showed
   up to 50 full cards, activity 15 lines, needs-attention 10
   rows — Home was a wall. Now 5 notes (Show more +10), 6
   activity lines, 5 needs rows with the rest counted in words.
   Suggested starts render 6 skeleton cards (the count is known)
   instead of a loading line. Home filled slow warm
   0.333/0.123 → **0.002/0.012**.
3. **Workflows/Automations filled growth (P1).** Remembered
   skeleton rows/cards (fallback 3). Workflows mobile filled
   slow warm 0.307 → **0.002**; Automations desktop 0.163 →
   **0.017**.
4. **Files/Projects select widening (P1).** Project selects
   widened to the longest project name when options landed,
   wrapping toolbars and pushing sections down; the Projects
   list inserted 10 rows above the form. Select widths fixed,
   project list capped at 6 with "and N more" in words +
   skeleton rows. Files desktop filled 0.166 → **0.015**,
   Projects 0.105/0.263 → **0.012/0.003**.
5. **My-prompts heading deleted by its loader (P2).** The loader
   replaced the section heading, losing the name and shrinking
   the section 29px. Heading kept; skeleton cards remembered.
   Templates desktop fresh 0.015 → 0.003.
6. **Font/icon swap shifts (P2).** Icon glyphs had auto width
   (fallback width ≠ glyph width, tab labels shifted ~14px);
   one fixed icon box. Inter/Sora/FA-solid preloaded; logo
   intrinsic size. Active-tab bolding grew the tab 14px —
   background/border/accent already mark it. Diagrams desktop
   filled slow 0.031 → 0.002.
7. **Knowledge Export pinned (P2).** Stats chips arriving pushed
   Export 312px right; stats take the free space.
8. **Welcome/artwork (P2).** Caption and shloka filled by JS
   after paint pushed Begin down; their lines are reserved
   (frame already had aspect-ratio; background artwork is CSS,
   no layout shift). Auth loading dots reserve their width.
9. **Telling strip insertion (P2).** A strip showing last time
   reserves its remembered height from first paint until the
   collect settles, instead of inserting above the conversation.
10. **Composer model name (P2).** The selector grew 26px when
    the model name landed, pushing attach/mic/More/send;
    width reserved on desktop.
11. **Activity/Image/Security/Agents/Skills reserves (P2).**
    Crew-list and ops-strip settled heights, image availability
    four-line reserve, security allowlist plain status line +
    scope reserve, My-agents empty reserve, skills toolbar
    reserve. Activity mobile fresh 0.017 → 0.008–0.010,
    Image mobile filled slow 0.015 → 0.002, Security desktop
    0.013 → 0.002, Agents desktop 0.016 → 0.005, Skills desktop
    fresh 0.024 → 0.003.
12. **Touch targets + field text (P2).** Filled sidebar chat
    rows were 37px and knowledge rows 18px on phones; 44px on
    coarse pointers. Field text 16px (`--text-input-mobile`) on
    coarse pointers — readable, no phone zoom-on-focus.
13. **Plain words (P3).** Worktree/inpaint/Pillow/dry-route/
    frontier/fix-loop-bound labels renamed to plain words;
    icon-only delete buttons gained titles.

Clean: zero document overflow all 36 screens both viewports
fresh and filled, no page errors, no double/layout animations
flagged, composer height stable 134→134 mobile, scroll/title/
caret/plain-empty/error/malformed checks pass.

## Verification

- `tests/e2e/probe_fix6_screens.py` (new, standalone):
  - Fresh all-36 normal: **114/116** — the 2 fails were the
    deep-flag sweep (12px desktop field text + label-wrapped
    controls counted unnamed); probe made label-aware and
    touch field text fixed after. CLS worst desktop Projects/
    Skills 0.024 (reserves added after, verified 0.012/0.003
    filled), Files 0.015; mobile worst Automations 0.015,
    Templates 0.013, Home 0.011. All 72 CLS < 0.05.
  - Filled all-36 warm normal: 73/77 before the Files/Projects
    fix (Files 0.166, Projects 0.105/0.263, sidebar 37px rows);
    targeted re-verify after: Files 0.015/0.003, Projects
    0.012/0.003, Skills 0.003/0.007, Home 0.002/0.012.
  - Filled slow-API warm, 13 worst screens: **31/31 PASS**,
    worst Automations desktop 0.017, Home mobile 0.012, every
    other screen ≤0.007.
- `tests/test_fix6_screens.py` (new static pins, 13) + fix2–fix5
  screens, surface, first-load budget: **55 passed** (isolated,
  `/dev/shm/f6scr` scratch). Ruff clean on new tests.
- Design-slop gate 0 FAIL / 1 WARN (pre-existing); icons clean.
- Full tabs 406 + smoke 155 not re-run in this batch —
  coordinator seam should re-run them.

## Remaining / honest leftovers

- CLS is not zero: worst remaining filled slow warm 0.017
  (Automations desktop), fresh mobile 0.015 (Automations —
  the 3-card fallback skeleton overshoots the empty state;
  the trade-off chosen for filled accounts). Tab strip still
  shifts ~12–14px when a destination tab opens/shrinks
  (programmatic open; a user tap is excluded from CLS, an
  assistant-opened surface is not).
- First-ever filled open (or first open after this update, with
  nothing remembered) still shifts on Home/Workflows/
  Automations/Projects — remembered shapes need one settled
  open. Caps bound the damage; they do not erase it.
- One unnamed icon button remains on Library/Skills mobile in
  the deep sweep; label-wrapped fields are named by their
  labels. Desktop field text stays 12px by design tokens.
- Owner laptop/phone retest still pending for everything;
  nothing here is claimed fixed for Abhishek until he retests.
