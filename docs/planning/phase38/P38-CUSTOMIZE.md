# P38-CUSTOMIZE — "everything must 100% customizable" (2026-12-16)

Branch `p38-custom`, base `b960da7f` (Phase 37 COMPLETE). Counts
729/4/0 unchanged; language held; no push/packaging; tab-strip CSS
untouched (sibling `p38-tabbar` owns it); Phase 23 UI laws kept.
Shape change for the coordinator: **settings 135 → 143, Theme Studio
tokens 41 → 49**; no new route/table/tool/step type, no Alembic
migration (settings ride the existing per-user blob, server-validated
in `backend/schema_migration.py` mirroring `settings_schema.js`).

Honest headline: **literal 100% is not claimed.** The audit below
separates already-customizable, newly added, and remaining fixed
surfaces with reasons.

## Audit — already customizable before this batch

- **Theme:** Paper/Ink/System/High-contrast/OLED; accent Amber/Blue/
  Teal presets plus a free colour picker with derived soft/on-accent
  and AA guard; Theme Studio grouped token editor (41 tokens) with
  live preview strip, preset gallery, named saved themes (≤50),
  import/export JSON, reset ladder (token/group/theme/everything),
  live contrast warnings.
- **Settings system:** 135 schema settings, searchable, per-row
  Reset + changed dot, export/import with review dialog, settings
  presets, server-persisted per user with local cache, live apply.
- **Type/layout:** density (compact/comfortable/roomy), font family
  (Sangam/system/serif) + any installed body/mono font, font size
  11–20, UI scale 0.9–1.5×, code theme, chat width (4 steps), chat
  bubbles, landing mode, announcement banner, accessibility mode,
  reduce motion.
- **Artwork/welcome:** chat background (scenes first, devotional
  second, None/gradient/dots/grid/own image + opacity + blur),
  welcome artwork (chalk/oil/motif) and greeting on/off.
- **Chat/composer:** send key, default mode, temperature/max
  tokens/top-p/frequency penalty, thinking display, markdown render
  toggles, message direction, follow-up behaviour, large-paste,
  custom quick actions, composer tool-picker visibility.
- **Words/CSS:** rename 9 core labels, prompt variables, folder
  defaults, opt-in sanitized custom CSS (developer depth).
- **Shortcuts:** 35 actions remappable with reserved-binding and
  duplicate guards. **Features:** server feature toggles; tabs can
  be pinned/reordered/closed; models pinnable.

## Gaps closed in this batch (plain controls first, live, resettable)

1. **Line spacing** (`lineHeight`: Compact/Comfortable/Roomy/Extra
   roomy) — the recorded DESIGN.md known gap. Comfortable is exactly
   the shipped 1.55 body / 1.7 prose; body, message and markdown
   prose move together via `--line-height` / `--line-height-prose`.
2. **Corner style** (`cornerStyle`: Sharp/Soft/Round) — plain preset
   over the radius tokens; a radius set by hand in Theme Studio
   always wins over the preset; Soft writes nothing, so reset is
   exact.
3. **Heading font** (`displayFontFamily`) — any installed font for
   headings, beside the existing body/code font controls.
4. **Sidebar width + starts-open are per-user settings**
   (`sidebarWidth` 220–420, `sidebarStartsOpen`) — before, they were
   device-only `localStorage`, invisible in Settings and lost on a
   new device. Drag/keyboard resize and the Settings controls stay
   in sync both ways; the old device value is adopted once (only
   while settings are at defaults) and then removed so a reset is
   never undone by the stale copy.
5. **Message times / message pictures** (`showMessageTimes`,
   `showMessageAvatars`) — were always shown.
6. **Daily shloka switch** (`welcomeShloka`) — separate from the
   Namaste greeting/artwork switch, mirrored to the device for the
   pre-sign-in screen like the existing welcome choices.
7. **8 more Theme Studio colours** (41 → 49): typing-box
   background, your-message background, message-box background,
   floating-panel background, keyboard focus outline, scrollbar,
   delete-button background, text on delete button. Same grouped
   editor, saved themes and import/export carry them automatically;
   server validation mirrors JS. **AA guard extended:** live
   warnings for text on typing-box/your-message/message-box
   backgrounds and on the delete button (4.5:1), and for the focus
   outline on the page ground (3:1 non-text floor) — warn, never
   reject an explicit choice (D-FIN-1-3 stands).

All new settings: sensible defaults (= previous behaviour),
per-row Reset, searchable, export/import, server-validated
(out-of-range values reset to default on migration, 422 on PUT via
the existing pipeline), applied live as their own preview.

## Remaining fixed surfaces, with reasons (not literal 100%)

- **"+" feature-picker order/visibility per user:** registry order
  is fixed; feature on/off toggles exist and open tabs pin/reorder.
  Deferred here because the tab strip is the sibling batch's file —
  recorded for a follow-up, not silently dropped.
- **Syntax-highlight palette (`--hljs-*`):** preset-linked to the
  code theme by the standing D-FIN-2 decision (3 code themes).
- **Raw type-scale steps, spacing scale, z-index, shadows, motion
  durations:** internal tokens; font size, UI scale, density, line
  spacing and corner style cover the user-visible effect without
  breaking hierarchy/layout invariants. Sanitized custom CSS is the
  developer-depth escape hatch (incl. letter/word spacing).
- **Sidebar destinations:** law — New chat, Search, profile only;
  their words are renamable. **Logo/icon family:** one brand, one
  icon set (DESIGN.md). **Welcome artwork set:** curated; choice of
  art/greeting/shloka/language is the user's. **Chat column exact
  pixels:** 4 width presets. **Composer height:** auto-grows within
  fixed bounds; send key/mode/tools are customizable. **Accent
  presets:** 3 one-click, any colour via the picker. **Per-tab
  themes:** global only (D-FIN-5). **Language expansion:** held by
  Abhishek's standing instruction.

## Evidence

- Failing-first `tests/test_p38_customize.py` (8 tests, 8 failed on
  base): schema/defaults/bounds, backend mirror + migration reset,
  49 tokens JS=backend + saved-theme carry, AA pairs (bad pairs fail,
  house pairs pass, via real Node import), live-apply wiring,
  sidebar per-user + legacy fallback, welcome shloka.
- Neighbours: new suite + extensibility/theme-derivation/saved
  themes/settings API/sidebar cleanup **192 passed**; export-import
  drift + design tokens + frontend perf **49 passed** (isolated
  runner, `--cached-embeddings --scratch-dir /dev/shm/s38cus`).
  Existing 41-token pins updated to 49 in the three suites that
  pinned the count. All 155 frontend modules parse + link.
- Chromium probe (Playwright, scratch backend + fresh account,
  desktop 1440×900 + mobile 390×844): **20/20 PASS, 0 page errors**
  both widths — line spacing computed ratio, sharp corners,
  explicit radius token beating the preset, new `--input-bg` token,
  sidebar width from setting, times/avatars hidden, Settings
  Appearance row present and its select applying live, no
  horizontal overflow.
- First load: conservative gzip delta of every changed frontend
  file +2,647 B on the 448,751 B baseline = **≈451,398 B gz
  (< 455,000)** — conservative because the Theme Studio/settings
  modules are lazy, not first-load.
