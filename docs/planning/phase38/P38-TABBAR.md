# P38-TABBAR — transparent tab bar by default, fully customizable

Abhishek (2026-12-16 19:00 IST): "transparent the tab bar by default
and fix and everything must 100% customizable". Base `b960da7f`
(Phase 37 complete), branch `p38-tabbar`, counts stay 729/4/0.
Local only — no push, no packaging, language held.

## What changed

- **See-through by default.** `.tab-strip` base rule is now
  `background:transparent` (was solid `--bg-elevated`), so first
  paint already blends with the paper/ink page ground and the chalk
  artwork — no solid bar, no flash of bar before settings load. The
  mobile topbar follows the same look, so phones get no solid bar
  either. The hairline under the strip stays in every look (it
  organises; the active tab merges into the page below). The active
  tab is now a clearer chip than before (raised surface + border +
  bold + accent icon — previously chip and strip were the same
  colour). Phase 23 laws kept: 43px strip, compact composer, no
  duplicate title bar, sidebar toggle, bigger logo.
- **Customizable, plain language.** Settings → Appearance (Theme
  Studio) gains a **Tab bar** section: **See-through** (default) /
  **Solid bar** / **Soft colour tint** buttons with pressed states,
  a **Strength** slider (0–100%, disabled while see-through, with a
  plain hint), a live preview that reuses the real strip classes on
  the page ground, and **Reset tab bar** back to see-through. The
  real strip above changes live as you pick. The same two settings
  also appear as schema rows in Appearance ("Tab bar look",
  "Tab bar strength"), and the studio's "Reset everything" covers
  them too.
- **Persisted per user.** New schema keys `tabBarStyle`
  (select, default `transparent`) + `tabBarOpacity` (number 0–1,
  default 1) in `settings_schema.js`, mirrored in the backend
  `SETTINGS_TABLE` (drift test pins both sides); invalid stored
  values reset to see-through. Applied via the existing
  `body[data-pref-tab-bar-style]` preference plumbing plus a clamped
  `--tab-bar-opacity` variable — no new machinery.
- **Tint is AA-capped.** Soft tint = accent at 18% × strength
  (`color-mix`); Solid = `--bg-elevated` at strength. The 18% cap
  keeps inactive tab text ≥5.0:1 in light/dark/high-contrast ×
  amber/blue/teal (token math in the unit test). Browsers without
  `color-mix` fall back to the transparent base (still AA).
  `DESIGN.md` records the new default.

## Evidence

- Chromium probe `tests/e2e/probe_p38_tabbar.py` — **25/25 checks**,
  0 page errors, screenshots internal
  (`test-results/p38-tabbar-probe/`):
  - Welcome first, artwork/Namaste/shloka unaffected.
  - Default computed strip background `rgba(0,0,0,0)`, strip height
    exactly 43px, active chip alpha 1.
  - Contrast from computed styles: light inactive 6.48:1 on page
    ground, 5.01:1 on full-strength tint; dark inactive 7.55:1,
    active 14.13:1; high-contrast inactive 18.43:1, active 21:1.
  - Studio: See-through pressed by default, slider disabled;
    Solid → alpha 1, strength 50% → alpha 0.5; Tint → alpha 0.18;
    preview strip matches the real strip.
  - Persisted server-side per user (`GET /user/settings` shows
    `tabBarStyle:"tint", tabBarOpacity:1`), survives reload;
    Reset → transparent.
  - Mobile 390×844: topbar + strip transparent, no horizontal
    overflow; Solid covers both.
- Unit pins `tests/test_p38_tabbar.py` (5 tests: CSS default,
  opt-in looks, schema + backend mirror + migration reset, studio
  section/reset, measured token contrast).
- Related suites: 79 passed (tabbar + P23 compact + first-load
  budget + settings API + saved themes + preferences + BB tabs +
  design tokens); schema drift test green earlier (29 with export/
  import cluster).
- First-load budget: **449,870 B gz < 455,000** (same method as
  `test_p14_perf`).

## Leftovers / honest notes

- Saved themes do not capture the tab-bar look (they capture mode,
  accent, tokens — as before); the look is a per-user setting.
  Capturing it in saved themes is a possible later refinement.
- Custom theme-token overrides can still lower contrast (same as
  the rest of the app; Theme Studio's live contrast warning covers
  the main pairs).
- Real laptop/phone retest pending with the next push Abhishek
  instructs; verified here in Chromium desktop + mobile widths.
