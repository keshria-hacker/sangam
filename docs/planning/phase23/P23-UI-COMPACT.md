# P23-UI-COMPACT — smaller chat box, sidebar toggle, bigger logo, no duplicate title bar, slimmer tabs

Branch `phase23/uicompact`, base `39b4a726`. Direct requirements
from Abhishek (2026-12-14, incl. photo clarification). Counts
729/4/0; language held; flagged untouched; no push/packaging/
white-box. Root `DESIGN.md` followed. Screenshots internal only,
none sent. Coordinator merges; RESUME/milestone are coordinator's.

## What landed

1. **Compact composer.** Slimmer shell padding, row min-height
   48→40px, textarea min-height 42→36px with tighter padding,
   empty file-chips row no longer takes height, controls pills
   36→32px with tighter gaps/padding (coarse pointers keep 44px,
   now including model selector and composer selects). Auto-grow
   unchanged (cap `min(140px, 30dvh)` + internal scroll); draft
   preservation untouched. Measured in Chromium: desktop
   **176→131px**, mobile 360px **312→245px** (controls wrap to
   two-plus rows by design — every control stays reachable and
   labelled, nothing hidden).
2. **Sidebar open/close, one system.** One toggle button
   (`#sidebarToggle`, panel icon) lives outside the sidebar so it
   stays reachable when closed: in the header row when open,
   floating below the tab strip when closed. Plain label
   "Close sidebar"/"Open sidebar", `aria-expanded`/`aria-controls`,
   focus stays on the toggle. Desktop choice persists in the
   existing `sangam-sidebar-layout` preference beside the width;
   mobile keeps the drawer (topbar toggle now toggles, drawer
   close, scrim, Escape, focus trap/restore) driven by the same
   `setSidebarOpen`/`applySidebarState` — inert, expanded and
   label always agree; a desktop-closed preference never shrinks
   the mobile drawer; crossing the breakpoint hands focus to the
   toggle instead of stranding it. Sidebar content law stands:
   only New chat + Search + user profile inside (toggle is
   chrome). This supersedes D-SB-15's removal of the collapse
   button, at Abhishek's direct request; the old rail stays gone.
3. **Logo a little bigger everywhere:** sidebar 30→36px, mobile
   topbar 24→28px, welcome 68→76px, auth 48→54px (image
   42→48px, loading 52→58px). Same artwork, no new first-load
   image bytes.
4. **Duplicate title bar removed completely.** The second header
   under the tab strip (page title left, ✕ far right) is gone
   from every tool tab/page. The tab strip stays and its ✕
   closes tabs. The heading remains as a visually hidden `h2`
   (screen-reader structure + focus landing spot when a tool
   opens, still updated per visible tab). The bar's one real
   action, **Close split**, relocated into the page as a
   floating button shown only in split mode. Dead subtitle
   element and dead `.topbar` CSS removed with it. Harnesses
   updated honestly: smoke/tabs close via the active tab's strip
   cross, pinned tabs assert no close cross, the typography
   fixture samples the surviving `.sp-header h2`.
5. **Tab strip a little smaller.** Top padding 8→4px, tab
   padding 10/14→6/12px, names 13→12px, + button 40→36px.
   Measured **51→43px** desktop and mobile. Hit areas stay
   usable: tab 32px min-height (40px coarse), + 36px (40px
   coarse), close cross keeps its enlarged coarse target,
   focus visible as before. A little, not tiny.

First-load budget: **454,957 B gz** (<455,000; base 454,962) —
the toggle was funded by removing the duplicate bar, its JS and
dead `.topbar` CSS. No routes/tables/shape change.

## Evidence

- Failing-first: `tests/test_p23_ui_compact.py` 5 pins, all
  failed before, pass after.
- Isolated runner (`--scratch-dir /dev/shm/s23uic`): compact +
  sidebar-cleanup + UI12–16 + palette + composer-draft +
  first-load budget = **62 passed**. Two neighbour pins updated
  honestly (app-shell anchor, coarse tab targets).
- Frontend modules 155/155 parse+link; design-slop 0 FAIL / 1
  pre-existing WARN; icons clean; ruff clean on touched tests;
  `git diff --check` clean.
- Chromium probe (Playwright, static frontend, real modules,
  internal only): **34/34 PASS, 0 page errors** — composer
  compact/grows to cap/scrolls/shrinks back, typed text intact;
  toggle keyboard close/open, inert, label/expanded flip,
  focus stays, persisted across reload; no duplicate bar on
  Settings/Knowledge/Work/Library/Overview with sr-only heading
  and body directly under the strip; strip cross closes; Close
  split visible in split and works; logo sizes; tab strip 43px;
  mobile 360px no overflow, drawer open/close focus, drawer
  full width despite desktop-closed preference; coarse-pointer
  targets 44/44/44/40/40px.

## Leftovers (honest)

- Composer controls still wrap to multiple rows at chat width —
  compacted, not hidden; hiding labels would break plain
  language. If Abhishek wants one row, that is a product choice
  (fewer visible controls), not a sizing fix.
- Live legs unproven as ever: real phone touch, physical
  screen reader announcing the sr-only heading/toggle.
- Full smoke/tabs harness runs are the coordinator milestone's;
  this batch updated their close locators and verified the
  changed paths in the probe.
