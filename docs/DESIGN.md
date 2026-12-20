# DESIGN.md — Sangam Design Systems

**Date:** 2026-12-07 (rewritten from `mainfiles/frontend/css/style.css` — stabilisation batch 13, D-STAB13-10; the 2026-10-09 version predated the SG-0031 token migration and the batch-10 radius work)
**Updated:** 2026-12-08 (Phase 2D batch FIN-9, final pass — the Theme Studio (FIN-2) and free accent picker (FIN-3) are live and documented as shipped below; finish gate 7 → 8 items; Roomy density + line-height choice recorded as carried open items, not implemented; density setting noted as stored-but-unconsumed. Pass 1 (same day) rewrote the token section from the FIN-1 41-token set + accent derivation and AA guard; responsive checker 29 → 30 surfaces; font scale 9–24px → 9–32px.)
**Updated:** 2026-12-11 (Phase 6 P6-B/P6-E — focus-ring alpha raised for ≥3:1 non-text contrast in both themes, high-contrast token set completed with a black page ground, Theme Studio also warns on accent-vs-ground contrast; token values themselves still live in `style.css`).
**Updated:** 2026-12-12 (Phase 9 P9-DOCS) — density now has three wired steps (compact / comfortable / roomy, `body[data-density]` in `style.css`); the FIN-9 "density stored-but-unconsumed / Roomy carried" note above is superseded. Line-height choice still not implemented.
**Updated:** 2026-12-14 (Phase 15 design-reference batch) — root `DESIGN.md` now carries the semantic visual language agents read before UI work (roles, reasons, do/do-not, calm loading); this file remains the exact token/component record. Loading marks are the hand-drawn chalk arc + diya flame and staggered skeleton lines; generic spinners are gone from the UI.
**Updated:** 2026-12-14 (Phase 17 P17-DOCS-REFS) — five theme modes (OLED black added), current Paper/Ink token values and `style.css` line references re-read from the tree; accent defaults are now light `#8A4B12` / dark `#DFA66B`.
**Updated:** 2026-12-14 (Phase 18 P18-DOCS) — OLED `--bg-base` line reference re-read (`style.css:5197`); token values unchanged.
**Updated:** 2026-12-14 (Phase 19 P19-DOCS) — OLED `--bg-base` line reference re-read after UI round 11 (`style.css:5211`); token values unchanged.
**Updated:** 2026-12-14 (Phase 20 P20-DOCS) — OLED `--bg-base` line reference re-read after UI round 12 + milestone fix (`style.css:5213`); token values unchanged.
**Updated:** 2026-12-14 (Phase 22 P22-DOCS) — token line references re-read against the Phase 21 tree (`style.css:149/219/5213`, `:81-92`, `:104`, `:129` all still exact; UI round 14 touched no token values); loading is now one calm announcement per surface (skeleton lines, panel busy, delayed screen-reader status), recorded in root `DESIGN.md`.
**Updated:** 2026-12-14 (Phase 23 P23-DOCS) — token line references re-read against the Phase 22 tree (`style.css:23-27/81-92/104/129/149/219/5213` all still exact; UI round 15 touched no token values); slide-canvas blocks and Create menus are now full keyboard journeys with focus restored, recorded in root `DESIGN.md`.
**Updated:** 2026-12-15 (Phase 24 P24-DOCS) — token line references re-read against the Phase 23 tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` moved `5213` → `5202` (UI-compact CSS); token values unchanged. UI round 16 dialog focus truth and the Phase 23 compact composer / sidebar toggle / no-duplicate-title-bar are recorded in root `DESIGN.md`.
**Updated:** 2026-12-15 (Phase 25 P25-DOCS) — token line references re-read against the Phase 24 tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` moved `5202` → `5206` (UI round 17 CSS); token values unchanged. UI round 17 validation focus is recorded in root `DESIGN.md`.
**Updated:** 2026-12-15 (Phase 27 P27-DOCS) — token line references re-read against the Phase 26 tree: `style.css:23-27/81-92/104/129/149/219/5206` all still exact (UI rounds 18–19 touched no token values); UI rounds 18–19 submit-once / unseen-states honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-15 (Phase 28 P28-DOCS) — token line references re-read against the Phase 27 tree: `style.css:23-27/81-92/104/129/149/219/5206` all still exact (UI round 20 touched no token values); UI round 20 duplicate-submit / honest-cap honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-15 (Phase 29 P29-DOCS) — token line references re-read against the Phase 28 tree: `style.css:23-27/81-92/104/129/149/219/5206` all still exact (UI round 21 touched no token values); UI round 21 unseen-state honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-15 (Phase 30 P30-DOCS) — token line references re-read against the Phase 29 tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` moved `5206` → `5213` (appearance-gallery CSS); token values unchanged. UI round 22 honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-16 (Phase 31 P31-DOCS) — token line references re-read against the verification-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` now `style.css:5237` (the Colours line below said `5206`, stale since the P30-DOCS note recorded `5213`); token values unchanged. UI round 23 + Q1/Q2 calm/discovery honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-16 (Phase 32 P32-DOCS) — token line references re-read against the Phase 31-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` still `style.css:5237`; token values unchanged. UI round 24 unseen-state honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-16 (Phase 33 P33-DOCS) — token line references re-read against the Phase 32-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` moved `5237` → `5238`; token values unchanged. UI round 25 unseen-state honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-16 (Phase 34 P34-DOCS) — token line references re-read against the Phase 33-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` still `style.css:5238`; token values unchanged. UI round 26 unseen-state honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-16 (Phase 35 P35-DOCS) — token line references re-read against the Phase 34-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` moved `5238` → `5242` (UI round 27 added 4 CSS lines); token values unchanged. UI round 27 unseen-state honesty is recorded in root `DESIGN.md`.
**Updated:** 2026-12-16 (Phase 36 P36-DOCS) — token line references re-read against the Phase 35-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` still `style.css:5242` (UI round 28 touched no CSS; first-load re-measured unchanged 448,751 B gz); token values unchanged. UI round 28 canvas-editor unseen-state honesty is recorded in root `DESIGN.md` (rounds 17–28 / 18–28 / 19–28).
**Updated:** 2026-12-16 (Phase 37 P37-DOCS) — token line references re-read against the Phase 36-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` still `style.css:5242` (UI round 29 touched no CSS; first-load re-measured unchanged 448,751 B gz); token values unchanged. UI round 29 Create-tools unseen-state honesty is recorded in root `DESIGN.md` (rounds 17–29 / 18–29 / 19–29).
**Updated:** 2026-12-16 (Phase 38 P38-DOCS) — token line references re-read against the Phase 37-close tree: `style.css:23-27/81-92/104/129/149/219` still exact, OLED `--bg-base` still `style.css:5242`; token values unchanged. UI round 30 Documents/Motion/change-review unseen-state honesty is recorded in root `DESIGN.md` (rounds 17–30 / 18–30 / 19–30).
**Updated:** 2026-12-16 (Phase 38 close) — token line references re-read against the Phase 38-close tree: OLED `--bg-base` moved `5242` → `5340` (tab-bar/customize/composer/sidebar-edge/artifact-panel CSS); Theme Studio tokens 41 → 49; first-load re-measured 448,665 B gz. UI round 31 Automations/Compare/Research unseen-state honesty is recorded in root `DESIGN.md` (rounds 17–31 / 18–31 / 19–31).
**Updated:** 2026-12-16 (Phase 39 P39-DOCS) — re-read against the Phase 38-close tree incl. post-milestone local-model fix: OLED `--bg-base` still `style.css:5340`, Theme Studio 49 tokens, 164 schema settings, see-through tab bar/customize/composer/sidebar-edge/artifact-panel as recorded at Phase 38 close; first-load 448,665 B gz unchanged (no CSS/JS in the local-model fix).
**Updated:** 2026-12-16 (Phase 39 close) — re-read against the Phase 39-close tree: OLED `--bg-base` still `style.css:5340`, Theme Studio 49 tokens, 168 schema settings, UI round 32 Email/Calendar honesty + picker Start-here/hidden + saved-theme tab bar + letter spacing + exact chat width recorded in root `DESIGN.md` (rounds 17–32 / 18–32 / 19–32); first-load 449,895 B gz.
**Updated:** 2026-12-16 (Phase 40 P40-DOCS) — re-read against the Phase 39 late-fix tree: OLED `--bg-base` at `style.css:5339` (the 5340 above was off by one; light/dark `--bg-base` 150/220, `--surface-page` 130), Theme Studio 49 tokens (table below corrected from the stale 41), 169 schema settings, calm composer/plain model box/background-everywhere + phone floors from the late defect fixes; first-load 453,796 B gz.
**Updated:** 2026-12-16 (Phase 40 seam) — office/extract/auto/UI33/creative/perf/docs branches merged: OLED `--bg-base` still `style.css:5339`, Theme Studio 49 tokens, 170 schema settings (`inspectorWidth`, UI33), Voice/Media/Teams honesty + hidden-tab/conditional polls; first-load 452,364 B gz.
**Updated:** 2026-12-17 (Phase 41 P41-DOCS) — re-read against the Phase 40-close tree: OLED `--bg-base` still `style.css:5339` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured), Theme Studio 49 tokens, 170 schema settings; night + tiny-local-model merges touched no CSS; first-load 452,364 B gz (pinned; static-graph replication 452,365 B, 1 B variance — see `docs/planning/phase41/P41-DOCS.md`).
**Updated:** 2026-12-17 (Phase 41 close) — UI34 Studio/Polish/Notifications honesty + `messageSpacing` (171 schema settings), Theme Studio 49 tokens, OLED `--bg-base` still `style.css:5339`; first-load 452,594 B gz.
**Updated:** 2026-12-17 (Phase 42 P42-DOCS) — re-read against the Phase 41-close tree: OLED `--bg-base` still `style.css:5339` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured), Theme Studio 49 tokens, 171 schema settings; UI round 34 Studio/Polish/Notifications honesty is recorded in root `DESIGN.md` (rounds 17–34 / 18–34 / 19–34); first-load 452,594 B gz.
**Updated:** 2026-12-17 (Phase 42 close) — UI35 Learn/Image/Budgets honesty + `codeLinesWrap` (172 schema settings), Theme Studio 49 tokens, OLED `--bg-base` still `style.css:5339`; first-load 452,886 B gz.
**Updated:** 2026-12-17 (Phase 43 P43-DOCS) — re-read against the Phase 42-close tree: OLED `--bg-base` still `style.css:5339` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured), Theme Studio 49 tokens, 172 schema settings; UI round 35 Learn/Image/Budgets honesty is recorded in root `DESIGN.md` (rounds 17–35 / 18–35 / 19–35, UI34 clause before UI35); first-load 452,886 B gz.
**Updated:** 2026-12-17 (Phase 43 close) — UI36 Analytics/Setup/Workspace honesty + `analyticsDefaultRange` (173 schema settings), Theme Studio 49 tokens, OLED `--bg-base` still `style.css:5339`; first-load 440,908 B gz.
**Updated:** 2026-12-17 (Phase 44 P44-DOCS) — re-read against the Phase 43-close tree: OLED `--bg-base` still `style.css:5339` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured), Theme Studio 49 tokens, 173 schema settings; UI round 36 Analytics/Setup/Workspace honesty is recorded in root `DESIGN.md` (rounds 17–36); first-load 440,908 B gz.
**Updated:** 2026-12-17 (Phase 45 P45-DOCS) — re-read against the Phase 44-close tree: OLED `--bg-base` still `style.css:5339` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured), Theme Studio 49 tokens, 174 schema settings; UI round 37 Calendar/Email/Automations honesty is recorded in root `DESIGN.md` (rounds 17–37); first-load 441,144 B gz.
**Updated:** 2026-12-17 (Phase 45 close) — UI38 Library/Files/Code honesty + `filesDefaultSort` (175 schema settings) recorded in root `DESIGN.md` (rounds 17–38 / 18–38 / 19–38), Theme Studio 49 tokens, OLED `--bg-base` now `style.css:5343` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured); first-load 441,473 B gz.
**Updated:** 2026-12-17 (Phase 46 P46-DOCS) — re-read against the Phase 45-close tree: OLED `--bg-base` still `style.css:5343` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured; body table below corrected 5339 → 5343), Theme Studio 49 tokens, 175 schema settings; UI round 38 Library/Files/Code honesty is recorded in root `DESIGN.md` (rounds 17–38 / 18–38 / 19–38); first-load re-measured 441,473 B gz (the 441,347 B figure predated the Phase 45 seam CSS).
**Updated:** 2026-12-17 (Phase 46 close) — chat streaming/Thinking/composer + UI39 Design/Poster/Data honesty + `designPreviewWidth` (176 schema settings) recorded in root `DESIGN.md` (rounds 17–39 / 18–39 / 19–39), Theme Studio 49 tokens, OLED `--bg-base` now `style.css:5344` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured); first-load 444,427 B gz.
**Updated:** 2026-12-17 (Phase 47 close) — Jarvis workflow/surface/telling/voice + UI40 chat parity/mobile + `messageActionsVisibility` (177 schema settings) recorded in root `DESIGN.md` (rounds 17–40 / 19–40), Theme Studio 49 tokens, OLED `--bg-base` now `style.css:5384` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured); first-load 448,426 B gz.
**Updated:** 2026-12-17 (Phase 48 close) — undo/delegation/night/instant-commands + UI41 chat parity + `homeRecentChats` (178 schema settings) recorded in root `DESIGN.md` (rounds 17–41 / 19–41), Theme Studio 49 tokens, OLED `--bg-base` now `style.css:5388` (re-measured); first-load 450,075 B gz. Wake word honestly not shipped.
**Updated:** 2026-12-17 (Phase 49 P49-DOCS-EXTRACT) — re-read against the Phase 48-close tree: OLED `--bg-base` still `style.css:5388` (light/dark `--bg-base` 150/220, `--surface-page` 130, all re-measured; body line below corrected 5384 → 5388 and the Phase 47/48 Updated lines re-ordered), Theme Studio 49 tokens, 178 schema settings; UI round 41 chat parity is recorded in root `DESIGN.md` (rounds 17–41 / 19–41); first-load 450,075 B gz.
**Updated:** 2026-12-17 (Phase 49 close) — undo coverage/night mining+Night work/wake-detector-lab + UI42 chat parity + `copyMessageFormat` (179 schema settings) recorded in root `DESIGN.md` (rounds 17–42 / 19–42), Theme Studio 49 tokens, OLED `--bg-base` now `style.css:5392` (re-measured); first-load 452,642 B gz.
**Updated:** 2026-12-17 (Phase 50 close) — Jarvis night/telling tools + UI43 chat parity + `messageActionLabels` (180 schema settings) recorded in root `DESIGN.md` (rounds 17–43 / 19–43), Theme Studio 49 tokens, OLED `--bg-base` still `style.css:5392` (re-measured); first-load 454,510 B gz. Wake word honestly not shipped.
**Updated:** 2026-12-17 (Phase 51 close) — Jarvis automation/extensions tools + UI44 chat parity + `quoteStyle` (181 schema settings) + compact grouped composer More menu recorded in root `DESIGN.md` (rounds 17–44 / 19–44), Theme Studio 49 tokens, first-load 426,415 B gz; owner retest pending.
**Status:** Living document — tokens below are read from `style.css`; if a token value here disagrees with `style.css`, the CSS wins.

## Design Tokens

All tokens live in `mainfiles/frontend/css/style.css` (`:root` for the shared scale, `[data-theme="light"]` for the light Paper theme, `[data-theme="dark"]` for the dark Ink theme). Theme names are Paper (light) / Ink (dark). Five modes: Light (Paper), Dark (Ink), System (resolves via `prefers-color-scheme`), High contrast (`data-theme="dark"` + `data-high-contrast`), OLED black (`data-theme="oled"`, true-black ground) — `mainfiles/frontend/js/features/settings/appearance.js`, setting `theme`, default Paper (light, Phase 9 P9-WELCOME). The header toggle cycles all five with a toast naming the new theme.

### Overridable tokens (50, Phase 2D FIN-1 set of 41 expanded in Phase 38 P38-CUSTOMIZE and FIX11-UI `--border-control`)

An advanced user overrides these in Settings → Appearance → Theme Studio (Phase 2D FIN-2): a visual editor with a colour picker + hex field per colour token, a px number input + range slider per radius token, grouped sections with plain-language labels (no raw `--variable` names), a live preview strip (button, card, chat bubble, code block, badge), named saved themes (create/rename/delete/apply/duplicate, up to 50 per account), JSON import/export, and a labelled reset ladder (one token, one group, whole theme to preset, everything to defaults — saved themes are kept). Overrides apply as inline custom properties on the document root, so they survive theme switches; the server validates the same rules and 422s invalid maps (`backend/schema_migration.py::validate_custom_theme_tokens`; the drift test pins JS ↔ Python key-for-key). Every other custom property in `style.css` is internal — including the syntax-highlight palette (`--hljs-*`, linked to the code theme), the type/spacing/layout scales, shadows, and the derived `--accent-rgb` variant (`--danger-strong` / `--on-danger` joined the overridable set in Phase 38). Full contract: `docs/extensions/CONTRACT.md`.

| Group | Tokens |
|---|---|
| Accent (3) | `--accent`, `--accent-soft`, `--on-accent` |
| Surfaces (11) | `--bg-base`, `--bg-surface`, `--bg-elevated`, `--bg-elevated-2`, `--bg-elevated-3`, `--bg-hover`, `--bg-active`, `--input-bg`, `--user-bubble`, `--composer-bg`, `--glass-bg` |
| Text (4) | `--text-primary`, `--text-secondary`, `--text-tertiary`, `--text-disabled` |
| Borders (6) | `--border`, `--border-strong`, `--border-control`, `--border-soft`, `--focus-ring`, `--scrollbar` |
| Semantic (12) | `--success`, `--success-soft`, `--warning`, `--warning-soft`, `--danger`, `--danger-soft`, `--danger-strong`, `--on-danger`, `--info`, `--info-soft`, `--reasoning`, `--reasoning-soft` |
| Code chrome (5) | `--code-block-bg`, `--code-block-border-hover`, `--code-block-header-bg`, `--code-block-header-border`, `--code-block-btn-hover-bg` |
| Corner radius (9) | `--radius-xs`, `--radius-sm`, `--radius-md`, `--radius-lg`, `--radius-xl`, `--radius-4`, `--radius-10`, `--radius-12`, `--radius-pill` |

Validation: colours `#rgb` / `#rrggbb` / `#rrggbbaa` / `rgb()` / `rgba()` / `hsl()` / `hsla()` (named colours refused, unknown tokens refused); lengths (radius only) `px`/`rem`, 0–999px (the cap moved from 64px in FIN-1 because `--radius-pill`'s own theme value is 999px); a token given the wrong kind of value is refused.

### Accent derivation + contrast guard (FIN-1)

The accent setting offers 3 fixed choices (amber / blue / teal, default amber — `accentColor`), now as one-click swatches in the Theme Studio's dedicated Accent section (Phase 2D FIN-3), plus a free accent colour picker (native colour input + hex/rgb text input) that writes the `--accent` token — so the FIN-1 auto-derivation and AA guard apply unchanged, and the section shows the derived soft/on-accent values with their measured contrast ratio live. The `--accent` row no longer appears in the token-group list (the Accent group keeps `--accent-soft` / `--on-accent`); the token set was unchanged at 41 then (49 since Phase 38 P38-CUSTOMIZE). A saved theme captures the optional `accent` preset name active at save time (FIN-3, D-FIN-3-4); a theme without it (every FIN-2 theme) leaves the current preset untouched on apply, and a custom accent already lives in `tokens['--accent']` and wins over the preset. When `--accent` is overridden and `--accent-soft` / `--on-accent` are not explicitly overridden, they are derived: `--accent-soft` shifts HSL lightness 10 points away from the theme background (darker in light, lighter in dark), same hue/saturation, clamped to [5%, 95%]; `--on-accent` is `#FFFFFF` or `#000000`, whichever contrasts higher — the better of the two always clears WCAG AA (4.5:1; worst case 4.58:1 over a 17-step RGB grid). An explicit `--accent-soft` / `--on-accent` always wins, and derivation applies only to fully-opaque accents. A parseable `--accent` also derives `--accent-rgb` (focus ring). Measured in real Chromium: light `#96501A` → soft `#6B3912`, on-accent `#FFFFFF` (house pair 5.80:1); dark `#D99A62` → soft `#E3B48B`, on-accent `#000000` (house pair 7.10:1). Explicit `--on-accent` overrides are accepted as-is — the guard guarantees derived pairs, it does not second-guess an explicit user choice. High-contrast mode ignores accent overrides (existing rule, kept).

### Colours
- `--bg-base`: page ground — light `#F3EDE0` chalk paper (`style.css:150`), dark `#1C1A17` deep ink paper (`style.css:220`), OLED `#000` (`style.css:5392`). The old `--bg` dark `#121315` / light `#ffffff` values from the Oct version no longer exist.
- `--surface-page: var(--bg-base)` — page ground alias (`style.css:130`).
- `--surface`: Card/panel background; `--bg-elevated`: hover/focus states.
- `--text-primary` / `--text-secondary` / `--text-tertiary`: text steps (the Oct `--text` / `--text-secondary` / `--text-tertiary` names are the same family; `--text-tertiary` was re-tuned in batch 10 for contrast).
- `--border` / `--border-soft`: borders.
- `--accent`: Primary action accent (marigold, theme-aware). Light default `#8A4B12` — 5.81:1 on chalk paper (computed from the token pair); dark default `#DFA66B` — 8.11:1 on ink paper. Earlier light values `#96501A` (5.38:1) and `#B8651B` (3.79:1, failed WCAG AA) are superseded. Small accent text on low-alpha accent tints (agent badge, reasoning-effort chip, active toggle pill) uses the darker `--accent-soft` step instead of the accent itself.
- `--danger`: Error states (uses `--danger-rgb` for alpha; the dark `--danger` family was re-tuned in batch 10).
- `--focus-ring`: Focus outline (2px, consistent).

### Typography
- Font scale: 9px to 32px (whole numbers only) — `--text-micro:9px` … `--text-display:24px`, `--text-hero:32px` (`style.css:81-92`)
- `--font-mono`: Monospace for code
- System font stack for UI
- Font family setting: Sangam (default) / system / serif; font size 11–20 (default 14), applied as `--font-scale = size/15`; density compact / comfortable / roomy — three wired steps applied app-wide via `body[data-density]` (Phase 8/9; the Phase 2D stored-but-unconsumed note is superseded). Line spacing is a user setting since P38-CUSTOMIZE (`lineHeight`, Compact–Extra roomy; Comfortable is the shipped 1.55/1.7 — the carried D-FIN-2-7 note is superseded); code theme auto / github / github-dark (auto follows the effective theme)

### Spacing & Radii
- **2px grid, not 8px:** `--space-N` = N×2px (`--space-1:2px`, `style.css:104`; `--space-16:32px`). Density steps re-scale the grid via `body[data-density]`. The Oct "Consistent 8px grid" line was wrong after the token migration.
- Radii: `--radius-xs:6px`, `--radius-sm:8px`, `--radius-md:14px`, `--radius-lg:20px`, `--radius-xl:26px` (`style.css:23-27`), plus the batch-10 additions `--radius-4` (inline code/chip elements), `--radius-10` / `--radius-12` (card/panel surfaces), and `--radius-pill` (semantic pill/badge token). The 10px vs 12px card-radius split is deliberate (a WARN in the design-slop checker, not a bug to unify).
- Visibility toggles use the `.hidden` class, never inline `display` styles (the one exception is the `utils.js` show/hide helper, which must restore `table-row`/`table-cell`).

### Gates
- Deterministic design-slop checker `scripts/design-slop-check.py` (rules SLOP-01…SLOP-09 — SLOP-08 gradient text and SLOP-09 diagram style added by the 2026-12-09 self-review polish round; exit 0 clean / 2 findings / 1 unscannable or stale waiver; waivers in `scripts/design-slop-waivers.json`, max 15 with a reason).
- Rendered multi-viewport checker `tests/e2e/verify_responsive.py` (30 surfaces + project-delete dialog at 1280/768/390, dark + fresh-light render).
- Thirteen-item UI finish gate `docs/planning/UI_FINISH_GATE.md` (stabilisation batch 10; item 8, the Theme Studio contrast check, added by Phase 2D batch FIN-2; items 9–10, rendered polish check + tinted-surface contrast, added by the polish round; items 11–13 added by Phase 3 P3-44; max 3 rounds, waivers carry reasons).

## Components

### Buttons
- `.btn`: Base button — the secondary-button look (polish round D-POL-1: plain `.btn` had no rule, so 19 buttons rendered as white native controls; the base rule themes it like `.btn-secondary`)
- `.btn-primary`: Primary action (theme-aware text)
- `.btn-secondary`: Secondary action
- `.btn-sm`: Small variant
- `.icon-btn`: Icon-only button (must have `aria-label`)

### Cards
- `.hub-card`: Standard card with hover
- `.hub-card-head`: Card header with icon + title

### Forms
- `.field-stack`: Stacked-field layout — one field per row, label above its field (polish round D-POL-2: the shared layout for multi-field forms)
- `.switch`: Toggle switch (checkbox + track + thumb)
- `.provider-key-input`: API key input with show/hide
- `.popover-check`: Checkbox in popover

### Modals
- `.modal`: Standard modal system
- Focus trap required (see `js/shared/focus_trap.js`)
- `aria-modal="true"`, Escape to close

### Navigation
- `.sidebar`: Minimal sidebar — New chat, Search chats, history, profile row (D-SB-12..15); width via the `#sidebarResize` separator, no collapsed rail. On mobile the drawer shows the New chat button while open (polish round D-POL-11); a fresh account gets one compact getting-started hint in the history area (D-POL-19), gone once the first chat exists.
- `.chat-item`: Chat history item

### Tabs
- `role="tablist"`, `role="tab"`, `aria-selected`
- Arrow keys: navigate, Home/End: jump, Enter/Space: activate
- Roving tabindex pattern
- Library tablist uses automatic activation (`library.js:129`, `activation: 'automatic'`)
- One-router tab model (polish round D-POL-6): every *feature* entry routes through `openToolTab` (palette, slash commands, home/inspector/palette "Open Runs"); `showToolSection` is only for destination-*internal* sections (Settings categories, Knowledge Learn `study`, Usage). In-hub cross-links stay `showToolSection` — destination-internal navigation.
- Scroll cues (D-POL-7): scrollable strips/lists get a fade mask at the cut edge + a visible thin scrollbar; the workspace tab strip additionally gets ‹ › buttons when overflowed

## Banned patterns (polish round, P-24 — enforced by SLOP-08/09 + finish-gate items 9–10)
- Gradient text (`background-clip:text`) and purple-blue gradients as scroll fades — fades use a `var(--bg-base)` scrim
- Shadows, gradients, glow or blur in diagram styles (SLOP-09: `diagram_ir.py` style pass + static rule)
- Duplicate labels: the model name twice (composer + reply header), the same description under a section H2 and in the tab strip, two stacked near-identical empty states
- Unlabelled icon-only controls: every icon button carries `title` + `aria-label`; per-row reset icons appear only where a reset is meaningful (row changed, or on row hover/focus)
- A dead-end empty state with no action: every empty state names the job and carries the one action that fills it, in the empty state itself
- White native controls: every `input`/`select`/`textarea` and plain `.btn` goes through the themed base rule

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

### Voice
- Entry: Create → Voice tab
- Features: TTS, STT, mic dictation
- Backend: `/api/voice/*` (FEATURE_VOICE)
- The Dec-6 voice endpoints (`POST /voice/vad`, `/voice/summarize`, `/voice/detect-language`, `/voice/ask`) have no Voice UI yet — API-only; see README.

## Layout
- Chat-focused minimal sidebar (D-SB-12..15): New chat, searchable history, profile row; width via the resize separator
- Main chat is pinned (never closes)
- Tool tabs for side-by-side work
- Destinations (Overview, Work, Create, Knowledge, Library) open from the command palette (`Ctrl+P`) and the workspace tabs; Settings from the palette (`Ctrl+,`) or the profile popup (Preferences, Account Settings, Usage, Keyboard shortcuts); notifications from the palette ("Open notifications")
- Right Inspector panel (Ctrl+Shift+I)
- Runs tab for background jobs
