# DESIGN.md — Sangam design tokens and components

**Two-file contract.** The root [`DESIGN.md`](../DESIGN.md) carries
the design *principles* — roles, reasons, and do/do-not rules. This
file is the *token and component record*. Exact values live in
`mainfiles/frontend/css/style.css`; if either document and the CSS
disagree on a value, **the CSS wins** and the document is
corrected. No CSS line numbers are pinned here — they rot on every
edit; search the token name in the stylesheet instead. History
belongs in `CHANGELOG.md`, not in this file.

## Themes

All tokens live in `mainfiles/frontend/css/style.css`: `:root` for
the shared scale, `[data-theme="light"]` for Paper,
`[data-theme="dark"]` for Ink, `[data-theme="oled"]` for OLED
black, and the `[data-high-contrast]` set layered on dark. Mono
uses `[data-mono]` with `[data-theme="light"]` so native controls
and syntax highlighting follow light mode. The HTML pre-paint
script and `js/features/settings/appearance.js` resolve the same
six modes.

| Mode | Meaning |
|---|---|
| Mono (`mono`) | Default warm white ground, grey panels and black controls |
| Paper (`light`) | Warm chalk-paper ground |
| Ink (`dark`) | Deep ink-paper ground |
| System (`system`) | Resolves via `prefers-color-scheme` |
| High contrast (`contrast`) | Dark tokens + high-contrast set, black page ground; ignores accent overrides |
| OLED black (`oled`) | True-black ground (`--bg-base: #000`) |

The header toggle cycles all six and names the new theme in a
toast. Density is a separate app-wide setting — compact /
comfortable / roomy via `body[data-density]`, re-scaling the
spacing grid without shrinking phone touch targets below 44px.

## Overridable tokens (50)

Verified 2026-12-25: the overridable set is **50 tokens** —
counted in `mainfiles/frontend/js/shared/theme_tokens.js`, each
one present in `style.css`, mirrored key-for-key by the server
validator (`backend/schema_migration.py::validate_custom_theme_tokens`,
which refuses invalid maps with 422; a drift test pins JS ↔ Python).
An advanced user overrides them in Settings → Appearance → Theme
Studio: a colour picker + hex field per colour token, a px input +
slider per radius token, grouped sections with plain-language
labels (no raw `--variable` names), a live preview strip, named
saved themes (create/rename/delete/apply/duplicate, up to 50 per
account), JSON import/export, and a labelled reset ladder (one
token, one group, whole theme, everything — saved themes kept).
Overrides apply as inline custom properties on the document root,
so they survive theme switches. Every other custom property is
internal and may change without notice — including the
syntax-highlight palette (`--hljs-*`), the type/spacing/layout
scales, shadows, and the derived `--accent-rgb` / `--accent-text`.
Full contract: [`extensions/CONTRACT.md`](extensions/CONTRACT.md).

| Group | Tokens |
|---|---|
| Accent (3) | `--accent`, `--accent-soft`, `--on-accent` |
| Surfaces (11) | `--bg-base`, `--bg-surface`, `--bg-elevated`, `--bg-elevated-2`, `--bg-elevated-3`, `--bg-hover`, `--bg-active`, `--input-bg`, `--user-bubble`, `--composer-bg`, `--glass-bg` |
| Text (4) | `--text-primary`, `--text-secondary`, `--text-tertiary`, `--text-disabled` |
| Borders (6) | `--border`, `--border-strong`, `--border-control`, `--border-soft`, `--focus-ring`, `--scrollbar` |
| Semantic (12) | `--success`, `--success-soft`, `--warning`, `--warning-soft`, `--danger`, `--danger-soft`, `--danger-strong`, `--on-danger`, `--info`, `--info-soft`, `--reasoning`, `--reasoning-soft` |
| Code chrome (5) | `--code-block-bg`, `--code-block-border-hover`, `--code-block-header-bg`, `--code-block-header-border`, `--code-block-btn-hover-bg` |
| Corner radius (9) | `--radius-xs`, `--radius-sm`, `--radius-md`, `--radius-lg`, `--radius-xl`, `--radius-4`, `--radius-10`, `--radius-12`, `--radius-pill` |

Validation: colours `#rgb` / `#rrggbb` / `#rrggbbaa` / `rgb()` /
`rgba()` / `hsl()` / `hsla()` (named colours and unknown tokens
refused); lengths (radius only) `px`/`rem`, 0–999px (the cap is
999 because `--radius-pill`'s own theme value is 999px); a token
given the wrong kind of value is refused.

### Accent derivation and contrast guard

The default accent (`auto`) follows the theme. Accent swatches
and the custom colour picker in Theme Studio both
write `--accent`, so derivation and the AA guard apply unchanged;
the section shows the derived soft/on-accent values with their
measured contrast ratio live. When `--accent` is overridden and
`--accent-soft` / `--on-accent` are not explicitly overridden,
they are derived: `--accent-soft` shifts HSL lightness 10 points
away from the theme background, clamped to [5%, 95%]; `--on-accent`
is `#FFFFFF` or `#000000`, whichever contrasts higher — the better
of the two always clears WCAG AA 4.5:1 (worst case 4.58:1 over a
17-step RGB grid, recorded with the derivation). An explicit
`--accent-soft` / `--on-accent` always wins; derivation applies
only to fully-opaque accents; a parseable `--accent` also derives
`--accent-rgb` so the focus ring follows. Accent-coloured
foreground marks take the internal `--accent-text` (accent mixed
toward the ink) so a pale or black custom accent stays visible.
A saved theme captures the accent preset, tab-bar look, and
whole-look choices active at save time; applying one asks before
replacing colours set by hand, and never captures the user's
background-image link.

## Colour, type, spacing, radii

- Mono uses `#FAFAF8` for the page, `#F2F2EF` for panels,
  `#FFFFFF` for raised surfaces and `#191919` for primary text.
  Paper uses `#F3EDE0`, Ink uses `#1C1A17` and OLED uses `#000`
  for the page.
- `--text-primary` / `--text-secondary` / `--text-tertiary` are
  the text steps; `--border` / `--border-soft` the hairlines;
  `--focus-ring` the 2px focus outline.
- `--accent` is `#101010` in Mono, `#8A4B12` on Paper and
  `#DFA66B` on Ink. Small accent text on
  low-alpha accent tints uses `--accent-soft` / `--accent-text`,
  not the accent itself. `--danger` uses `--danger-rgb` for alpha.
- Font scale `--text-micro` (9px) to `--text-hero` (32px), whole
  numbers, scaled by `--font-scale`; `--font-mono` for code;
  system font stack for UI. Settings: font family Sangam
  (default) / system / serif, size 11–20 (default 14), line
  spacing Compact–Extra roomy (Comfortable is the shipped
  1.55/1.7), letter spacing, code theme auto / github /
  github-dark (auto follows the effective theme).
- **2px grid, not 8px:** `--space-N` = N×2px at comfortable
  density; density steps re-scale it via `body[data-density]`.
- Radii: `--radius-xs:6px`, `--radius-sm:8px`, `--radius-md:14px`,
  `--radius-lg:20px`, `--radius-xl:26px`, plus `--radius-4`
  (inline code/chips), `--radius-10` / `--radius-12` (card/panel
  surfaces — the 10 vs 12 split is deliberate, not a bug to
  unify), and `--radius-pill` (999px).
- Visibility toggles use the `.hidden` class, never inline
  `display` styles (the one exception is the `utils.js` show/hide
  helper, which must restore `table-row`/`table-cell`).

## Components

Reuse these; do not invent a local look. Class names below were
checked against the CSS on 2026-12-25.

### Buttons and forms
- `.btn` base (the secondary look — plain `.btn` is themed, never
  a white native control), `.btn-primary` (the one primary
  action), `.btn-secondary`, `.btn-danger`, `.btn-sm`,
  `.icon-btn` (icon-only; must carry `title` + `aria-label`).
- `.field-stack`: one field per row, label above its field — the
  shared layout for multi-field forms. `.switch`: toggle switch
  (checkbox + track + thumb) exposing its state.
  `.provider-key-input`: API-key input with show/hide.
  `.popover-check`: checkbox in a popover.
- `.hub-card` / `.hub-card-head`: standard card and its header.
- Validation marks and focuses the exact field; a submit that
  spends or changes something fires once and always re-enables;
  typed-but-unsaved words survive re-renders and are named
  unsaved until their own Save.

### Welcome and login
- The welcome panel shows the diya motif by default. The Paper
  preset pairs the chalk painting with the lotus background.
  Users can select their own artwork. Enter or a tap on the empty
  scene advances to sign-in. Controls keep their own actions.
- Login/reset forms: wrong code marks and focuses the code field
  alone; corrected usernames carry between forms; a repeated
  reset is a live form with no stale success; copy-code labels
  restore; focus lands on the next field actually needed.

### Navigation: sidebar, tabs, phone drawer
- On desktop the tab row reserves both buttons. The chat and artifact
  panels start below its measured height. Pause within six pixels of the
  appropriate edge for 150 ms to open. Allow 220 ms on exit so crossing
  an edge briefly does not interrupt work. Mirror the edges for RTL.
  Hover and the buttons use the same expanded state. Keep hidden panels
  out of the keyboard order.
- `.sidebar`: brand, **New chat**, **Search chats**, history
  (`.chat-item` rows), profile — the sidebar law; no other
  destinations. Width via the resize separator; no collapsed
  rail. Destinations open from the workspace tabs, the command
  palette (`Ctrl+P`), and the profile menu (Settings, Usage,
  shortcuts); notifications from the palette.
- Tabs: `role="tablist"` / `role="tab"` / `aria-selected`, roving
  tabindex, arrows move, Home/End jump. Main chat is pinned and
  never closes. Work and Create list searchable tools. Enter opens
  the first match, Arrow Down focuses it and Escape clears the filter.
  Each tool opens in its own tab. Selecting the tool again restores
  that tab. At phone widths only the active tab has a close button.
  The tab bar is see-through by default (active tab a clear chip);
  Solid / Soft tint + strength is the user's Appearance choice.
  Scrollable strips get a fade cue at the cut edge, a thin
  scrollbar, and ‹ › buttons when the workspace strip overflows.
- Phone: the sidebar becomes a **drawer** (New chat visible while
  open, one toggle outside it, fresh accounts get one compact
  getting-started hint in the history area until the first chat
  exists); panels stack or sheet; no sideways page scroll.

### Artifacts / details panel
Side panel beside the chat (side and width are user settings;
phones sheet it full-width with the pane under it inert). Close
never covers the panel's own controls; Escape closes only when
not typing and returns focus to the tab; the divider announces
its percentage, PageUp/PageDown resize by 10, a cancelled drag
reverts without saving, and focus is never dropped to `<body>`
when the layout changes. Recorded measurement: hiding the divider
in CSS before the layout handler ran lost focus in 4 of 25
Chromium resizes; keeping it available until focus transfers kept
focus in all 25 retests.

### Thinking display
`.msg-thinking`: real activity steps only, never fake reasoning.
Collapsed, it speaks the current real step; the user's
expand/collapse choice and the Show thinking setting are never
overwritten by auto-collapse; Hide applies to provider text
immediately (including finished replies) while real activity
stays inside Thinking; Show restores the same text. The duration
chip counts thinking, not writing.

### Approval cards
`.rl-approval` and the approvals strip: the card names the exact
action in plain words, states that nothing runs until allowed and
that Deny stops the step, and offers Allow/Deny as one decision
(the pair disables together, once). Always appears only where
genuinely offered, names its revoke path, and is never offered
for delete/publish/spend/send. Voice alone cannot decide a card
that needs a tap, and the card says so. Email never auto-sends;
AI-drafted automations never auto-activate.

### Modals and honest states
- `.modal`: standard modal system — `aria-modal="true"`, focus
  trapped (`mainfiles/frontend/js/shared/focus_trap.js`), Escape
  closes, focus restored on close.
- Loading: skeleton lines shaped like the coming content, panel
  marked busy, one quiet screen-reader "Loading…" only for real
  waits; the chalk arc + diya flame mark where a mark is needed,
  never a generic spinner. Empty states name the job and carry
  the one action that fills it; errors say what happened in plain
  words with the retry; failed refreshes keep and label what is
  shown, never fake-empty; stale results are labelled with
  downloads held until rebuilt; capped lists say how many they
  show. See the root `DESIGN.md` honest-states rules.

## Banned patterns

Enforced by the design-slop checker and the finish gate (below):

- Gradient text and purple-blue gradients as scroll fades — fades
  use a `var(--bg-base)` scrim; no purple/indigo gradients,
  glassmorphism, glow, or decorative blobs anywhere.
- Shadows, gradients, glow, or blur in diagram styles.
- Duplicate labels; unlabelled icon-only controls; dead-end empty
  states; white native controls; emoji icons; grey-on-white body
  text; identical stat-card walls.

## Icons

One family: the vendored Font Awesome subset (178 named icons on
first load, measured 2026-12-25 from the subset manifest; full
sheet lazy-loaded). One weight per row (solid default, regular
only for rows that are regular as a whole, brands only for brand
marks), one canonical name per concept, size from the text beside
it, no size utilities or inline `font-size`/`color` on a glyph,
decorative glyphs `aria-hidden="true"`. Adding an icon regenerates
the subset (`scripts/subset_fontawesome.py`) and keeps
`scripts/audit_icons.py` clean.

## Accessibility

- WCAG AA contrast (4.5:1 normal, 3:1 large/UI) in every theme,
  measured from computed styles; the accent guard above keeps
  custom accents readable, and high contrast ignores accent
  overrides.
- `:focus-visible` shows the 2px `--focus-ring` outline;
  skip-to-content link at top; modals trap and restore focus;
  focus never falls to `<body>` after re-render, resize, or row
  removal.
- Touch targets at least **44px** on phones. Measured at
  390 × 844 (recorded 2026-12-25): the composer mic is 44 × 44
  CSS px with touch input, 36 × 36 with a fine pointer.
- Reduced motion: `prefers-reduced-motion` and the in-app setting
  both still the loading mark and remove travel from entrances.
- State is spoken, not only shown (`aria-pressed`, `aria-current`,
  announced counts/results).

## Responsive behaviour and weak laptops

Same product at every width: phone drawer sidebar, scrolling tab
strips with cues, stacked/sheeted panels, artwork auto-sized, no
sideways scroll, hover never the only path to an action. First
load stays lean (subset icons, lazy artwork and full icon sheet,
hidden tabs do not poll) and non-AI features work fully with no
model — a weak laptop is a first-class target.

## Studios and layout notes

- Image Studio: Create Hub → "Image studio"; style presets,
  prompt enhancement, gallery; backend `/api/image/*`.
- Voice: Create → Voice; TTS, STT, mic dictation with the words
  shown in the composer; backend `/api/voice/*`. Some voice
  endpoints are API-only with no Voice UI yet — labelled as such,
  not presented as shipped UI.
- Right Inspector panel (`Ctrl+Shift+I`), Runs tab for background
  jobs, tool tabs for side-by-side work.

## Gates

- `scripts/design-slop-check.py` — deterministic banned-pattern
  checker (rules SLOP-01…SLOP-09; exit 0 clean / 2 findings / 1
  unscannable or stale waiver; waivers in
  `scripts/design-slop-waivers.json`, capped, each with a reason).
- `tests/e2e/verify_responsive.py` — rendered multi-viewport
  checker (30 surfaces, counted 2026-12-25, at 1280/768/390,
  dark + fresh-light).
- [`planning/UI_FINISH_GATE.md`](planning/UI_FINISH_GATE.md) — the
  UI finish gate, including Theme Studio contrast and
  tinted-surface contrast checks.

These gates check the design; passing them is not a claim that
every screen is perfect. Live legs (real phone, real provider,
physical screen reader, Windows shell) stay unproven until
exercised on real devices.
