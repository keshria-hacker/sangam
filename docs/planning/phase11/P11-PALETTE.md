# P11-PALETTE — workflow/automation palette redesign

Branch `p11/palette`, base `b4aeebdd` (Phase 10 COMPLETE). Counts stay
729 / 4 / 0 — this is a UI refinement batch, no requirement rows change.

## Problem

The canvas step palette was a wall of 45 pill buttons (44 builder steps
+ Subgraph) across six always-open groups, labels only, descriptions
hidden in tooltips, single-word substring search over label/description/
type, and a full-canvas re-render on every search keystroke.

## What landed

- **Grouped, collapsible, counted** (`workflows.js`, `style.css`):
  Start / Do / Think (AI) / Decide / Data / Send, each with a plain
  one-line purpose ("How it begins", "Tell someone", …), a count badge,
  `aria-expanded`/`aria-controls` heads. Start + Do open by default;
  the rest are one tap away, so the canvas opens calm. A catalogue
  entry with an unknown future category lands in "More" — no step can
  silently disappear.
- **Rows, not pills**: each step is a full row — plain label, one-line
  description always visible, step type in small mono at the edge
  (developer depth one glance deeper). 44px minimum hit areas, paper
  theme tokens only, no gradients/glass/emoji. Two columns on desktop,
  one column under 640px.
- **Search that speaks plainly** (`graph_canvas.py`): every catalogue
  entry now carries `keywords` — beginner synonyms ("sleep" → Wait,
  "picture" → Make an image, "mail" → email steps). Search matches
  label + description + type + category + keywords, all terms (AND),
  opens every group with a match, and announces "N steps match" via a
  live status line. Typing re-renders only the palette groups, so
  focus/caret are never lost.
- **Honest empty state**: "No step matches … Try a plainer word — like
  email, file, wait or picture" with a Clear search button. Esc in the
  search box also clears.
- **Recently used**: last 6 added step types (localStorage
  `sangam.wfPaletteRecent`, failure-tolerant) shown as their own group
  when not searching.
- **Keyboard**: ArrowDown from search enters the list; ArrowUp/Down,
  Home/End move between visible steps; Esc returns to search; Enter/
  Space adds (native button). After adding, focus returns to the same
  palette step so several can be added in a row.
- **Drag preserved + completed**: click-to-add unchanged everywhere
  (touch, list view); steps are now also draggable onto the canvas and
  land where dropped (zoom-aware), which the old palette did not do.

## Evidence

- `tests/test_p11_palette.py` (new, 5 tests): all 45 step types present
  with label/description/known group/keywords; group counts
  Start 1 · Do 10 · Think (AI) 5 · Decide 9 · Data 16 · Send 4;
  keyword/multi-term/empty search; frontend behaviour pins (collapse,
  keyboard, drag, empty state, More group); CSS pins (44px, tokens,
  no gradient/glass, mobile block, old pill class gone).
- Targeted suite: `test_p11_palette + test_p9_auto_builder +
  test_p10_auto + test_p7_15_graph_canvas` → **48 passed**.
  `test_design_tokens + test_p11_palette` → **14 passed** (one spacing-
  literal violation found and fixed during the batch).
- Browser probe `tests/e2e/probe_p11_palette.py` (new, real Chromium,
  fresh scratch DB, internal screenshots only): **5/5 checks, 0 page
  errors** — 6 groups/counts/collapse + all 45 in DOM; keyword search,
  empty state, clear, Esc; ArrowDown+Enter adds + Recently used;
  click-add and drag-to-canvas add; 390px mobile search, no overflow.
- Ruff on changed Python: clean except 1 pre-existing error in
  `graph_canvas.py` (present on base `b4aeebdd`, untouched).

## Leftovers / notes

- Catalogue has 45 entries, not 44: the 44 builder steps plus
  Subgraph. All 45 remain reachable; nothing removed.
- Drag uses HTML5 drag-and-drop (mouse/trackpad); touch keeps
  click-to-add, which is the calmer path on phones anyway.
- Recents are per-browser localStorage, not synced per account —
  deliberate, cheap, and private.
