# DESIGN.md — Sangam Design Systems

**Date:** 2026-12-07 (rewritten from `mainfiles/frontend/css/style.css` — stabilisation batch 13, D-STAB13-10; the 2026-10-09 version predated the SG-0031 token migration and the batch-10 radius work)
**Status:** Living document — tokens below are read from `style.css`; if a token value here disagrees with `style.css`, the CSS wins.

## Design Tokens

All tokens live in `mainfiles/frontend/css/style.css` (`:root` for the light Paper theme, `[data-theme="dark"]` for the dark Ink theme). Theme names are Paper (light) / Ink (dark).

### Colors
- `--bg-base`: page ground — light `#F4F1EA` (`style.css:120`), dark `#1E1D1B` (`style.css:190`). The old `--bg` dark `#121315` / light `#ffffff` values from the Oct version no longer exist.
- `--surface-page: var(--bg-base)` — page ground alias (`style.css:100`).
- `--surface`: Card/panel background; `--bg-elevated`: hover/focus states.
- `--text-primary` / `--text-secondary` / `--text-tertiary`: text steps (the Oct `--text` / `--text-secondary` / `--text-tertiary` names are the same family; `--text-tertiary` was re-tuned in batch 10 for contrast).
- `--border` / `--border-soft`: borders.
- `--accent`: Primary action accent (amber, theme-aware). Light default `#96501A` — 5.38:1 on paper; the earlier `#B8651B` was 3.79:1 and failed WCAG AA. Small accent text on low-alpha accent tints (agent badge, reasoning-effort chip, active toggle pill) uses the darker `--accent-soft` step instead of the accent itself.
- `--danger`: Error states (uses `--danger-rgb` for alpha; the dark `--danger` family was re-tuned in batch 10).
- `--focus-ring`: Focus outline (2px, consistent).

### Typography
- Font scale: 9px to 24px (whole numbers only)
- `--font-mono`: Monospace for code
- System font stack for UI

### Spacing & Radii
- **2px grid, not 8px:** `--space-N` = N×2px (`--space-1:2px`, `style.css:75`; `--space-16:32px`). The Oct "Consistent 8px grid" line was wrong after the token migration.
- Radii: `--radius-xs:6px`, `--radius-sm:8px`, `--radius-md:14px`, `--radius-lg:20px`, `--radius-xl:26px` (`style.css:20-24`), plus the batch-10 additions `--radius-4` (inline code/chip elements), `--radius-10` / `--radius-12` (card/panel surfaces), and `--radius-pill` (semantic pill/badge token). The 10px vs 12px card-radius split is deliberate (a WARN in the design-slop checker, not a bug to unify).
- Visibility toggles use the `.hidden` class, never inline `display` styles (the one exception is the `utils.js` show/hide helper, which must restore `table-row`/`table-cell`).

### Gates
- Deterministic design-slop checker `scripts/design-slop-check.py` (rules SLOP-01…SLOP-07; exit 0 clean / 2 findings / 1 unscannable or stale waiver; waivers in `scripts/design-slop-waivers.json`, max 15 with a reason).
- Rendered multi-viewport checker `tests/e2e/verify_responsive.py` (29 surfaces + project-delete dialog at 1280/768/390, dark + fresh-light render).
- Seven-item UI finish gate `docs/planning/UI_FINISH_GATE.md` (stabilisation batch 10).

## Components

### Buttons
- `.btn-primary`: Primary action (theme-aware text)
- `.btn-secondary`: Secondary action
- `.btn-sm`: Small variant
- `.icon-btn`: Icon-only button (must have `aria-label`)

### Cards
- `.hub-card`: Standard card with hover
- `.hub-card-head`: Card header with icon + title

### Forms
- `.switch`: Toggle switch (checkbox + track + thumb)
- `.provider-key-input`: API key input with show/hide
- `.popover-check`: Checkbox in popover

### Modals
- `.modal`: Standard modal system
- Focus trap required (see `js/shared/focus_trap.js`)
- `aria-modal="true"`, Escape to close

### Navigation
- `.sidebar`: Chat-focused sidebar with history, search, and New Chat
- `.chat-item`: Chat history item; collapsed mode renders compact rounded tiles
- `.rail-nav` / `.rail-item`: the live tool rail (`.rail-nav` is a flex column in `style.css:3110`; `.rail-item` is a real nav item with hover/active states) — the Oct "currently empty by design" line is stale; the rail is unhidden and in use.
- `data-nav`: Navigation identifier for future tool entries

### Tabs
- `role="tablist"`, `role="tab"`, `aria-selected`
- Arrow keys: navigate, Home/End: jump, Enter/Space: activate
- Roving tabindex pattern
- Library tablist uses automatic activation (`library.js:123`, `activation: 'automatic'`)

## Accessibility
- All icon buttons have `aria-label`
- `:focus-visible` shows 2px outline
- Skip-to-content link at top
- Contrast: WCAG AA (4.5:1 normal, 3:1 large/UI) in both themes, measured from computed styles
- Modals trap focus, restore on close
- Reduced motion: one `@media (prefers-reduced-motion)` block with `.001ms` values, plus the `body[data-reduce-motion]` attribute rule harmonised to the same value (batch 9)

## Studios

### Image Studio
- Entry: Create Hub → "Image studio" template
- Features: Style presets, prompt enhancement, gallery
- Backend: `/api/image/*` (FEATURE_IMAGE_GEN)

### Voice Studio
- Entry: Create Hub → "Voice studio" template
- Features: TTS, STT, mic dictation
- Backend: `/api/voice/*` (FEATURE_VOICE)
- The Dec-6 voice endpoints (`POST /voice/vad`, `/voice/summarize`, `/voice/detect-language`, `/voice/ask`) have no Voice Studio UI yet — API-only; see README.

## Layout
- Chat-focused sidebar with searchable history and compact collapsed state
- Main chat is pinned (never closes)
- Tool tabs for side-by-side work
- Settings is opened from the profile menu or command palette
- Right Inspector panel (Ctrl+Shift+I)
- Activity Tray for background jobs
