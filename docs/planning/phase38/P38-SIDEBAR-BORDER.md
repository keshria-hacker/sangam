# P38-SIDEBAR-BORDER — compact sidebar/main-panel edge (2026-12-16)

Abhishek (19:02 IST): "sidebar and main panel border when the mouse
cursor get touch it will showing ugly line make it compact".

## Root cause (reproduced, Chromium probe on real style.css)

`.sidebar-resize` is a 10px grab strip on the sidebar's right edge.
Its hover/focus rule painted the whole strip solid accent:

```css
.sidebar-resize:hover,.sidebar-resize:focus-visible{background:var(--accent);}
```

Measured before: hover background `rgb(138,75,18)` (paper) /
`rgb(223,166,107)` (ink), 10px wide, full window height — the ugly
line. Keyboard focus additionally drew the global 3px outline.

## Fix

- The strip never paints itself (`background:transparent`); the 10px
  grab area and `col-resize` cursor on the handle alone are unchanged,
  so resizing feels the same.
- A compact 2px indicator sits on the border itself
  (`.sidebar-resize::after`, right edge): transparent at rest, faint
  pencil `var(--border)` on hover, calm marigold
  `rgba(var(--accent-rgb),.55)` only while dragging
  (`.sidebar.is-resizing`, set by the existing pointer handlers) or
  keyboard-focused (`:focus-visible`, global outline suppressed for
  this control — the 2px line is its visible focus indicator).
- Customizable, small scope: new Appearance setting **"Sidebar edge
  line"** (`sidebarBorder`: Soft (faint) / Hidden / Clear, default
  Soft) in `settings_schema.js`, mirrored in backend
  `schema_migration.SETTINGS_TABLE` (drift-pinned), applied via the
  existing `body[data-pref-sidebar-border]` mechanism
  (`appearance.js applyPreferences` runs on every settings change, so
  it is live, persisted server-side, and resettable from Settings).
  Colour-only rules: closed sidebar (`border-right:none`) and the
  mobile drawer (handle `display:none`, shadow separates) untouched.
- Sidebar content law and the one toggle system (Phase 23) untouched;
  no JS behaviour change. Harmonizes with the transparent tab bar:
  hairlines organise, accent only on intentional action (DESIGN.md).

## Evidence

Chromium (Playwright) hover-state probe, real `style.css` + real
sidebar markup, 1280×800 and 390×844, 0 page errors:

| state | before | after |
|---|---|---|
| rest (paper) | 1px `rgb(234,224,204)` hairline | same |
| hover (paper) | 10px solid `rgb(138,75,18)` | strip transparent; 2px `rgb(223,211,188)` |
| hover (ink) | 10px solid `rgb(223,166,107)` | strip transparent; 2px `rgb(61,56,46)` |
| dragging | — | 2px `rgba(138,75,18,.55)` |
| keyboard focus | solid accent + 3px outline | 2px `rgba(138,75,18,.55)`, outline none |
| pref hidden / clear / soft (ink) | n/a | border `transparent` / `rgb(61,56,46)` / `rgb(46,42,34)` |
| mobile 390px | handle `display:none` | unchanged |

Tests (isolated runner, `--cached-embeddings`):
`test_p38_sidebar_border.py` (new, 3 pins; fail pre-fix) +
`test_sidebar_cleanup.py` + `test_settings_api.py` +
`test_p12_perf.py` — 26 passed. Settings drift subset of
`test_export_import_cluster.py` — 9 passed. First-load static graph
449,384 B gz (< 455,000 B budget).

Counts stay 729/4/0; local only, no push, no packaging, language held.
