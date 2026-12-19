# FIX19-UI — premium placement, nothing random (round 19 worker)

Base `e8478332` (2,207 commits, 729/4/0), branch `fix19-ui`, worktree
`~/workspace/sangam-fix19-ui`. Phases stopped, no new
features/tools/settings, no push/ZIP, packaging off, language held,
flagged untouched. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus anchored to their button and scrolling inside
themselves, quiet states, one primary action) + `DESIGN.md`
(paper/chalk, plain language first).

Probe: `tests/e2e/probe_fix19_ui.py` — real backend + Chromium,
welcome→login→empty chat→tab picker→model/More/sources menus→
palette→slash→messages→settings at 1440/1024/390 (before 1440/390,
after 1440/1024/390, plus a 1440 re-run); internal screenshots
only, no page errors at any width. Owner guards: phone 390
composer **374x134 before and after**, overflow 0; desktop
composer 788x100 at 1440. All CSS rules are `>=641px` only.

## Defect groups fixed (8, measured before → after at 1440px)

1. **Tab picker detached from its button.** Right-aligning put the
   320px picker at x89, over the sidebar/New chat, while the "+"
   trigger sat at x373 — the one menu not anchored to its trigger
   (fix16 fixed the same defect for More). Left edge now anchors
   to the trigger, clamped only near the right edge: picker
   **x373**, search row radius 0 → 8px inside the menu padding.
2. **Model menu square corners + second dot.** The full-bleed
   search row (378x46, radius 0) squared off the menu's 14px top
   corners, and every row carried a 6px green status dot at its
   right edge repeating the group header's status ("Auto — Sangam
   picks for you"), beside the provider dot and selected check.
   Menu clips to its radius, search takes the top radius, status
   dot hidden on desktop (aria-label/title stay in the DOM; group
   header still names the status).
3. **Slash rows two heights.** Right-hand mode labels (up to
   185px, repeating the /command) squeezed descriptions into
   two-line 64px rows (`/council`, `/figure`) beside 48px rows.
   Label hidden on desktop in the slash menu only (trigger menus
   keep their kind label): every row **48px**, description on one
   line.
4. **Sources panel small chrome, equal buttons.** Select, search
   and Clear/Done were 12px, the note search 29px tall beside
   36px controls, and Clear/Done identical secondary weight.
   Now 13px (`--text-sm`, the composer control size), search
   **36px**, Done is the one accent primary, Clear stays quiet.
   (Panel copy/hint wall unchanged — content call, as in fix18.)
5. **Chat-tools row floating.** Find/Instructions/Branches/Compare
   floated right under the tab bar with no edge of their own. The
   row now carries a hairline bottom border on the composer grid
   (461–1249), reading as the chat header strip it is; buttons
   unchanged (36px, right edge on the grid).
6. **Tab-close glyph 11px** in its 28px target, the smallest glyph
   in the chrome (toast close was fixed to 12px in fix18). Now
   `--text-meta` 12px.
7. **Sidebar chat rows 52px for one line.** 10px block padding
   around the 32px row-menu button made history rows taller than
   New chat/search (40px) and every menu row. Desktop block
   padding to `--space-2`: rows **40px**, one sidebar rhythm.
   Phone drawer rows untouched.
8. **Follow-up chips inside the chat box.** Suggestions arriving
   grew the composer 100px → 142px and made the box three rows
   tall — the busiest part of the owner's chat-box complaint.
   Chips now sit in one row **above** the composer (absolute,
   same 483px text axis, same right-edge fade), composer stays
   **100px** whether chips show or not; hidden still means gone.

First-load **446,938 B gz** (baseline 446,367; +571, under the
450,000 target and 455,000 budget — seam re-pins the exact figure
in `test_fix18_speed.py`).

## Tests

- `tests/test_fix19_ui.py` (8 pins) + neighbours fix18/17/16/15/14
  UI, fix13 chatbox: **56 passed** isolated
  (`--cached-embeddings --scratch-dir /dev/shm/sangam-fix19-ui`).
- Probe after-runs: picker x373 at 1440 and 1024, model search
  radius `14px 14px 0 0` with no right-edge dots, slash rows all
  48px, sources 13px/36px with accent Done, tools bar 788x45 with
  hairline, tab-close 12px, sidebar row 40px, chips y747 above a
  100px composer, phone composer 374x134; no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest after
  a push he instructs is the real proof.
- Follow-up chips overlay the scroll area above the composer;
  with a long reply scrolled to the very bottom they can cover
  the last line until scrolled — same trade as the scroll-to-
  latest button, and the composer no longer jumps height.
- Sources panel is still a wall of hint text inside the composer
  (three paragraphs before any control); tightening its copy is a
  content decision, left for that worker/coordinator.
- Assistant author + "Done — Ns" still two chrome lines, user
  "You" + avatar above the bubble (owner settings, kept); slash
  labels hidden on desktop means the mode name shows only as the
  /command + description there (phone keeps the label).
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
