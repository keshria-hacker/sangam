# FIX11-UI — screens / UI / UX / visual / usability / accessibility

Branch `fix11-ui` from `a5f4c3d7` (FIX10 seam, phases STOPPED, no new
features, no push). Counts unchanged **729/4/0**.
RESUME/CODEX heads are the coordinator's — not edited here.

## Method (real backend + Chromium, text-only, no screenshots)

New angles vs fix2–10 (contrast/overflow/targets/CLS/ARIA/themes/
big-font/filled/RTL/print/forced-colors): **structure** on all 36
screens (heading outline incl. sr-only title, landmarks, lang/title,
positive tabindex, focusable-in-aria-hidden, placeholder-only labels,
vague links, radio groups, canvas alternatives, orphan li, table
captions); **WCAG 1.4.12 text-spacing** override at 360; **pseudo-
localisation +40%** longer words at 360/1280; **prefers-reduced-
motion** + in-app reduce-motion; **focus-visible indicator** on real
Tab walks (home/settings/calendar/skills/documents); **iOS input
zoom** (touch field font <16px); **placeholder + non-text contrast**
(field borders, focus-ring token vs grounds) light/dark/oled;
**interactive-target overlap** (clip-aware) at 360; **custom-accent
extremes** through the real derivation; **plain-language jargon +
empty-state action** sweep; **keyboard journeys** (tab strip arrows/
Home/End, palette, model menu, slash menu). Probe:
`tests/e2e/probe_fix11_ui.py`.

Clean before and after: structure totals all zero (no positive
tabindex, no aria-hidden focusable, every field labelled, no vague
links, radio groups named, canvas alternatives present; sr-only h2
tool title + h3 sections is a correct outline, chat/welcome/login
have their h1); text-spacing zero overflow/clipped on 36 screens;
pseudo +40% zero overflow/clipped at 360 and 1280; reduced motion
zero live animation/transition (OS and in-app); focus-visible on
every Tab stop (sidebar resize is a pseudo-element line, group 6);
touch fields all ≥16px; placeholder contrast zero bad in 3 themes;
focus ring 5.13–9.8:1 vs grounds; custom-accent extremes derive
black/white on-accent correctly; jargon only on developer surfaces
(workflows/automations webhook+JSON, MCP, Reference) — developer
depth, plain screens clean; empty states all carry their action.
False positives chased out: scrolled-out tabs "overlapping" chrome
(clip-aware rects), pseudo-expansion compounding across hidden tabs
(first run OOM'd the page; expansion now visible-only, once),
`applyThemeTokens` takes the stored JSON string not an object,
welcome artwork frame reserves aspect-ratio (no CLS).

## Defects found and fixed (7 groups)

1. **Field borders below non-text AA (P2, every screen).** Input/
   select/textarea borders measured **1.09–1.75:1** in light/dark/
   oled (71/88/88 fields) — the panel hairline was also the only
   sign of where to type (WCAG 1.4.11 needs 3:1). New
   `--border-control` pencil line (light `#7D6E52`, dark/oled
   `#978A72`, high-contrast `#a0a0a0`; ≥3.26:1 light / ≥3.43:1 dark
   on every ground incl. elevated-3 and OLED black) on fields, the
   composer, and switch track/thumb; panel hairlines stay soft.
   Focus (accent) and error (danger) borders still win. Exposed in
   the custom-theme editor as "Field border". Re-sweep:
   **borderBad 0/0/0**, switch-track border 1.41→4.73:1.
2. **Selected rows were a tint only (P2).** Segmented, settings
   categories, palette/slash/model/popover highlighted rows and
   pressed segments sat on a ~1.1:1 background tint — a sighted
   keyboard user could lose the current row. Calm inset
   `--border-control` line now names it in every theme (measured
   palette selected shadow `rgb(125,110,82) 0 0 0 1px inset`).
3. **Toasts sat on the chrome (P2, phone).** Toast at y=14 covered
   the mobile topbar (0–55px) and tab strip (to 106px); its dismiss
   overlapped the notifications bell 33×19px and stole taps from
   tabs. Toasts now land below the chrome (desktop top 60px; phone
   `112px + safe-area`, measured y=112). Toast-over-content remains
   transient by design; overlap sweep now **0**.
4. **Palette options were 61 Tab stops (P2, keyboard).** Options
   are `role=option` under aria-activedescendant, yet every one was
   tabbable. Now `tabindex=-1` (click still runs), and the palette
   focus trap no longer wraps onto an option. Measured tabbable
   61→0, activedescendant correct.
5. **Slash/trigger menus silent to screen readers (P2).** Slash menu
   measured 24 tabbable options, no aria-activedescendant/controls
   — arrowing announced nothing. Both composer menus now give
   options ids + `tabindex=-1`, point the textarea's
   aria-controls/activedescendant at the highlight while open, and
   hand the plain name back on close. Measured tabbable 24→0,
   activedescendant `slashMenu-1-option-1`.
6. **Tab-strip arrows threw focus out of the strip (P3).** Home
   arrowed to the Chat tab; activation restored the saved composer
   caret, so the keyboard journey landed in the composer. Arrow/
   Home/End navigation now keeps focus on the tab (measured Home →
   Chat); mouse click / Enter still restores the caret place.
7. **Sidebar-resize focus line too faint (P3).** 2px at 55% accent
   (~2.2:1 on paper) → 3px full accent, like the panel divider.
   Range sliders also take `accent-color:var(--accent)` everywhere
   (only poster/studio had it; the rest rendered browser-default).

## Verification

- `tests/e2e/probe_fix11_ui.py`: structure/text-spacing/pseudo/
  motion/focus/inputs/contrast/overlap/accent/words/keys/extra
  sections run against the real backend; post-fix contrast
  borderBad **0** in light/dark/oled, overlap **0**, toast y=112,
  palette/slash tabbable **0**, Home → Chat. (Probe scratch via
  `F11_SCRATCH` — /dev/shm was full from parallel round-11 workers.)
- `tests/test_fix11_ui.py` (7 pins incl. border-control contrast
  maths on every ground) + fix10/fix9/fix8/fix7 uiux + saved-themes
  + theme-token derivation (count pin 49→50, backend mirror in
  `schema_migration.py`) + palette + tabs + surface: **114 passed**
  isolated (`/dev/shm/sangam-fix11ui`; /dev/shm ENOSPC from parallel
  workers interrupted two attempts, then clean).
- Pre-existing on clean `a5f4c3d7` (verified in the main worktree,
  not this batch): `test_design_tokens` ×3 and
  `test_p38_tabbar::test_tab_text_contrast_aa_on_transparent_and_tint`
  fail identically without these changes — coordinator seam.
- JS syntax checked on every edited file. Changed-file gzip delta
  **+1,447 B** total (CSS +812; slash/triggers/palette/tabs/theme
  tokens +635, mostly lazy) — coordinator seam re-bases first-load.
- Full tabs/smoke not re-run in this batch — coordinator seam.

## Remaining / honest leftovers

- Desktop (mouse) density unchanged (32–40px controls, above the
  WCAG AA 24px floor, below the 44px touch floor) — owner's design
  call, carried from fix9/10.
- Chat rows are still `role=button` containing a menu button
  (nested interactive, carried; keyboard model deliberate).
- No show-password toggle on auth (carried, owner's call).
- Custom accent extremes (pure yellow/white) keep readable text
  *on* the accent, but accent-as-text/focus-ring can vanish on
  paper — accent freedom is the owner's recorded choice (FIN-3);
  guarding it would undo that. No warning in the editor yet.
- Model menu options remain individual Tab stops (menu pattern;
  arrows + Escape + focus return verified) — roving tabindex there
  is a bigger behaviour change, left for a deliberate pass.
- Owner laptop/phone retest still pending; nothing here is claimed
  fixed on his devices until he retests after a push he instructs.
