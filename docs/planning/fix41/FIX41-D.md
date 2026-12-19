# FIX41-D — screens/content/buttons/a11y (FIX round 41, no push)

Probes: `tests/e2e/probe_fix41_screens.py` (all tools 1440+390),
`probe_fix41b_screens.py` (Tab walk, Writing measure, sidebar),
`probe_fix41c_screens.py` (Settings sections, poster, files),
`probe_fix41d_screens.py` (slide editor via template confirm,
busy settle), `probe_fix41e_screens.py` (verify fixes). Real
backend + Chromium. New angles vs fix40: aria-label on generic,
invalid aria values, details/summary, choice grouping, select
sanity, special-input semantics, pointer-only copy, copy tone,
user-select, icon alignment, media semantics, aria-busy settle,
real Tab-walk focus. Owner order 18:36 IST folded in: output
transparent, no white/black box — non-chat surfaces here; chat
reply/bubble/code is batch A's (findings noted only, no chat CSS).

## Fixed (6 groups)
1. Transparent output (non-chat): Writing output was a mono box
   (bg rgb(248,243,232), 1px border, radius 8, mono 13px) inside
   the panel card of the same fill. Now transparent, border 0,
   Inter, pad 0 (390 height 58→43px); code/BibTeX keep mono.
   Same flattening: skill-result pre, agent/run-log/code-agent
   result details (hairline top, danger top on error), inspector
   message preview.
2. Slide thumbs: focusable `<li>` + aria-label/aria-current
   (name ignored on generic), aria-current="false" everywhere,
   move buttons nested in the stop. Real button inside the li,
   aria-current only when current, geometry unchanged
   (168×162 / 128×148). List label + hub line name keyboard twins.
3. Sidebar rename was double-click/menu only (F2 measured dead).
   F2 renames, label says "Press F2 to rename."
4. aria-busy stuck true after settling (Files main region,
   Settings Privacy/Security ≥6.5s): region fell back outside
   the observed container, reconcile skipped the root, closed-
   disclosure skeletons held busy. All three fixed in surface.js;
   re-probe busy [] / clears.
5. Artwork twins: chalk/oil Krishna identical options/buttons in
   slide + poster pickers — medium named ("— dry chalk"/"— oil").
6. Tab title right-click only → "Right-click or Shift+F10";
   reference prose "..." → "…".

## Verified not defects
Tab walk focus indicator everywhere (search/composer/resize are
wrapper/pseudo rings; programmatic-focus audit false-positive,
noted in probe). Settings sections clean otherwise; empty
role=status = live regions; poster hint names arrow keys behind
Show details; slide canvas user-select:none is drag-editing;
remaining reference "..." are literal examples. Chat notes for
batch A: model button "Click to switch" copy, .chat-panel-answer
boxed. Mobile geometry unchanged except writing output height
shrinks (box removed); speed untouched (CSS/copy/small JS).

Tests: `tests/test_fix41_screens.py` (6) + neighbouring screens
suites isolated. First-load delta small; seam measures the pin.
