# DESIGN.md — Sangam's visual language

Read this before writing or changing Sangam UI.

**Two-file contract.** This root file carries the design
*principles* — roles, reasons, and do/do-not rules. The token and
component record is [`docs/DESIGN.md`](docs/DESIGN.md). Exact values
live in `mainfiles/frontend/css/style.css`. If either document and
the CSS disagree on a value, **the CSS wins** and the document is
corrected. History belongs in `CHANGELOG.md`, not in either design
file: state the principle here, not the round that produced it.

## Visual theme and atmosphere

Sangam feels like a calm paper notebook with hand-drawn chalk
artwork: warm paper ground by default, ink-dark alternative, one
marigold accent, generous whitespace, quiet surfaces. The welcome
screen carries the chalk Sri Krishna teaching the Bhagavad Gita;
empty chalk scenes are the default backgrounds and devotional
artwork is a secondary choice. The interface stays plain so the
artwork can carry the soul. Assistant output is transparent — text
directly on the background, no white or black box around a reply.

Minimal, clean, comfortable, for everyone from beginner to
developer. **Plain language first, developer depth one click
deeper.** Headings name the job in plain words; a hint is a caption
beside its control, not a paragraph narrating the page. One primary
action per screen or form; secondary actions stay visibly
secondary; destructive actions are separated and named in plain
words.

### Banned patterns (no AI slop)

- Purple/indigo gradients, gradient text, glassmorphism, glow,
  decorative blobs, identical stat-card walls.
- Emoji as icons, grey-on-white body text, white native controls
  that escaped the theme.
- Duplicate labels (the same name/description twice on one screen),
  unlabelled icon-only controls, dead-end empty states.
- Copying another product's look, name, or branding.
- Fake progress, fake reasoning, or a state that claims more than
  the app knows.

## Welcome and login

The welcome comes first and stays pure: artwork and a greeting,
then one clear step into sign-in. Click/tap anywhere on the empty
scene, or Enter with focus on the page, advances — but a control
on the scene (such as the language picker) does its own job and
never advances by accident. Artwork is auto-sized for desktop and
phone; its caption is spoken once, not repeated to screen readers.

Login forms tell the truth field by field: a wrong code marks and
focuses the code field alone; a corrected username carries back to
sign-in and to a repeated reset instead of reviving the stale name;
a second reset in one visit is a live form again, with no stale
success message; copy-code labels always restore after use; "Back
to sign-in" focuses the next field actually needed.

## Colour roles

- `--bg-base` is the paper/ink page ground. Panels sit on it; they
  do not float above a gradient.
- `--bg-surface`, `--bg-elevated*`, `--surface-raised`, and
  `--surface-sunken` separate resting, raised, hover, and inset
  areas. A panel inside a panel flattens into a group instead of
  nesting another bordered box.
- `--text-primary` carries the message, `--text-secondary`
  supports it, `--text-tertiary` labels it. Body text is never
  decorative grey.
- `--accent` (marigold) marks the one primary action and small
  moments of warmth — never a background wash for whole screens.
  Accent-coloured foreground marks (links, toggles, active tabs,
  icons, badges, state dots/bars, chart strokes, the typing caret)
  take `--accent-text`, the accent mixed toward the ink, so a pale
  or black custom accent never makes its own marks invisible. The
  accent itself is the ground under derived `--on-accent` text.
- `--success`, `--warning`, `--danger`, and `--info` mean what
  they say. Borders are hairlines that organise, not frames around
  everything. Focus uses the visible `--focus-ring`, never colour
  alone.

**Colour vision** (Design your Sangam → Motion & comfort) offers
red-green (deuteranopia), red-green (protanopia) and blue-yellow
(tritanopia) palettes. Only the meaning colours move — success,
warning, danger, info, reasoning and code colours — as CSS-variable
overrides that follow every theme (Paper, Ink, System, high
contrast, OLED); grounds, text and the chosen accent stay, except a
leaf accent under red-green modes and a blue/teal accent under
blue-yellow, which would collide. Status is never red-versus-green
alone: the palettes separate by hue and lightness, toast edges gain
a style cue (solid/double/dotted), invalid fields a dashed outline,
and icons/words remain. It is an accessibility need, not a look:
saved themes, ready looks and Reset design never switch it off, and
the palette wins over a hand-set custom colour while the mode is on
(an accessibility need must not be silently defeated; turning the
mode off restores the custom colour), and the focus ring follows
the palette.

Contrast is WCAG AA in both themes, measured from computed styles.
A custom accent is derived/guarded so text on it stays readable
(see `docs/DESIGN.md`). Measured 2026-12-25 from the token pairs:
light accent `#8A4B12` on paper `#F3EDE0` is 5.81:1; dark accent
`#DFA66B` on ink `#1C1A17` is 8.11:1.

## Themes and density

Five theme modes, one setting: **Paper** (light, the default),
**Ink** (dark), **System** (follows `prefers-color-scheme`),
**High contrast** (dark tokens plus the high-contrast set, black
page ground), and **OLED black** (true-black ground). The header
toggle cycles all five and names the new theme in a toast. A theme
change restyles every surface, including artwork backgrounds and
the tab bar — no screen keeps the old theme's colours.

Density is compact / comfortable / roomy, applied app-wide through
`body[data-density]`; it re-scales the spacing grid, it does not
invent a per-screen rhythm. Spacing follows the 2px token grid
(`--space-N` = N×2px at comfortable density). Comfortable hit
areas beat density: tightening spacing never shrinks a phone touch
target below 44px (see Accessibility).

Customisation is the user's choice, recorded as plain settings,
never as hidden state: line/letter spacing, chat width, message
spacing and action-row style, code-line wrapping, tab-bar look
(see-through by default, Solid / Soft tint + strength), the "+"
menu's Start-here list and hidden features (hiding never removes a
destination — Pages and the command palette still reach it),
opening views/sorts/ranges for calendar, Files, usage, and Design
preview, panel widths, and saved themes that restore the whole
look including background artwork — but never the user's own
background-image link, which a saved look therefore never claims
to be "Current". Applying a saved look asks before replacing
colours set by hand. Import words that are refused are marked and
focused, with the reason in plain words.

## Typography

One comfortable reading scale (`--text-micro` to `--text-hero`),
real hierarchy, one hero figure per screen at most. Monospace is
for code, keys, and exact values only. Numbers people compare use
tabular figures where the surface supports them. Font family, size,
line spacing, and letter spacing are user settings with plain
names; the shipped defaults must already read well.

## Layout and spacing

Sidebar law, tabs, and the artifacts panel:

- **The sidebar is law:** brand, **New chat**, **Search chats**,
  history, user profile — nothing else. Destinations live in the
  top tabs, the command palette, and the profile menu; never
  re-add one to the sidebar. One toggle outside the sidebar
  opens/closes it (remembered on desktop, a drawer on phones);
  the toggle is chrome, not a destination. No duplicate page-title
  bar under the tab strip — the tab names the page.
- **Tabs** are the workspace: main chat stays pinned, tools open
  as tabs beside it, and the strip scrolls with visible cues when
  it overflows. Tabs use roving tabindex with arrow/Home/End
  movement. Every feature entry routes through the one tab opener;
  a destination's internal sections are not new tabs.
- **The artifacts/details panel** sits beside the chat (side and
  width are the user's choice) and becomes a sheet on phones. Its
  own controls are never covered by the Close row; Escape closes
  it only when not typing, and focus returns to the tab from the
  panel, Close, or divider. The divider announces its percentage
  share, PageUp/PageDown resize by 10, a cancelled drag reverts
  and never saves, and shrinking to the phone sheet lands focus
  inside the panel — never on `<body>`. While the sheet is open,
  the pane under it is inert.
- Repeated card walls are one keyboard Tab stop with
  arrow/Home/End movement and per-item accessible names. Distinct
  toolbars keep their own stops so actions are not hidden. Some
  editor toolbars keep many Tab stops by decision.
- Canvas blocks and menus are full keyboard journeys: Tab to
  reach, arrows to move, Enter to edit, Escape to close, focus
  restored after re-renders.

## Search, palette, and Settings truth

- Search state tells the truth: the archived view is labelled and
  counted, Clear filters clears archived too, Filters never
  disables while a view is on (no trap), a visible clear button
  exists (Escape is unreachable on phones), clearing words re-runs
  any remaining filter instead of stranding "Searching…", and
  New chat — by button, shortcut, or palette, even when already
  new — returns the list to the full history. Results and
  no-results are announced; the active row carries `aria-current`;
  pinned/archived are in row names; ArrowUp from the first row
  returns to the search box; IME composing words are not a search
  yet. Archive/restore by keyboard lands focus beside the removed
  row, or on the search box when none remain.
- The command palette tells the truth: hints name the effective
  (rebound) keys, multi-word search matches in any order,
  Home/End/Page keys move, IME Enter/Escape belong to
  composition, switching mode keeps typed words, a command runs
  once, counts are announced, an action with nothing to act on
  (such as Export with no chat) says so before any dialog, and
  the palette never opens under a modal or behind login.
  Search beside the new-tab button opens the same dialog on touch
  and desktop. Filters narrow the current results without another
  request. Keyboard selection keeps the list and input in place.
- Settings: typed-but-unsaved words survive a category switch and
  warn before leaving, including words typed while a Save is in
  flight; a row's name is a real label for its control;
  changed-from-default is spoken, not only a dot; every row sits
  under one plain heading; a category has one name everywhere,
  and typing its full name (or an everyday word for it — speaker,
  mic, customize) finds its own places first, never a prefix
  lookalike; search with no usable words never surfaces unrelated
  actions; a row's Reset is a Tab stop only when the value is
  changed; a saved profile shows the trimmed words actually
  stored without overwriting newer typing.

## Components and states

Buttons, inputs, selects, textareas, switches, tabs, modals,
toasts, and confirmations come from the shared patterns in
`docs/DESIGN.md` — a new screen reuses them instead of inventing a
local look. Every icon-only control has `title` and `aria-label`;
toggles expose their state from rest (`aria-pressed`); modals trap
focus, stay truly modal, and restore focus on close. Disabled
means truly unavailable, with the reason nearby when it is not
obvious; a dead click says why instead of doing nothing silently.

Creative tools follow the same restraint: a limited, named colour
palette before an infinite picker, a clear grid before freeform
chaos, plain buttons ("Brighter", "Pixel art") before jargon.

## Honest states (the core rule)

Every state the user can reach must tell the truth. In practice:

- **Typed words are never lost or silently replaced** — not by a
  re-render, poll, reload, failed send, suggestion, template pick,
  transcript, or live refresh. Words typed during a save stay
  named unsaved; a stale saved draft is never sent over newer
  edits; discarding typed work asks first. The composer draft
  survives reload and failure, clears on success, and
  boot never reopens a draft chat over words already typed.
- **A submit that spends or changes something fires once** and
  always re-enables — including email/calendar/routing paths.
  Paired Allow/Deny buttons disable together.
- **Stale is labelled stale.** A failed refresh keeps and labels
  what is shown, never fake-empty; a partial load shows what
  loaded and names what did not; a result built from earlier
  words says so, with downloads held until rebuilt; a failed
  toggle returns to its true state; malformed rows never crash or
  blank the screen; a capped list says how many it is showing.
- **Validation focuses the exact field**, not only a message.
  Unparsed or over-limit input blocks with a plain reason instead
  of vanishing or being sent.
- **Empty states** name the job and carry the one action that
  fills it. **Error states** say what happened in plain words and
  offer the retry. Loading, offline, and no-model states are
  equally plain: one calm message when no model is set up, plain
  activity first, developer depth one click deeper.
- **Chat truth:** a length-truncated reply says so and offers
  Continue in place; the duration chip counts thinking, not
  writing; Stop looks stopped at once; Send names its state
  (type something first / Send / Queue beside Stop, queued words
  auto-send); Copy works on a phone over plain-HTTP LAN and its
  label swaps in place (Copied / Copy failed, with the manual
  next step); empty replies never fake-copy or fake-save; version
  actions use the version on screen; new reply text below is
  marked when auto-scroll is off; a silent code Run says it ran
  but printed nothing, and Run names the code in plain words, not
  sandbox jargon.
- **Composer truth:** the More panel is a compact grouped menu
  floating above the whole composer (never an inline row growing
  it, never over the typed draft, on phones too); the
  More dot counts only real opt-ins; usage counters live in the quiet meta line;
  dictation shows the words being heard in the composer, the mic
  toggle exposes its pressed state, cancelling returns focus to
  the mic, microphone errors name their fix, and a stale
  recognition result never resurrects the caption. The mic and
  Speak controls stay visible beside Send. Measured at
  390 × 844 (recorded 2026-12-25): the mic is 44 × 44 CSS px with
  touch input, 36 × 36 with a fine pointer.
- **Narrow layouts never squeeze meaning away:** titles and model
  names ellipsize with the full name in the title, labels never
  sit under their select or split word-by-word, a required mark
  stays on its label's line, and a short tab label stays whole.

## Thinking display

Thinking shows what the model is actually doing — real steps only,
never fake reasoning. Collapsed, it speaks its current real step,
not only "Thinking…"; collapsed Thinking never re-renders unseen
reasoning. The user's expand/collapse choice and the Show
thinking setting are never overwritten by auto-collapse. Hide
applies to provider text immediately, including finished replies,
while real activity stays available inside Thinking; Show restores
the same text when the panel is open. Continue/Regenerate stream
in place with the old reply truly hidden. An instant local answer
is shown as Sangam's own, with no provider tag.

## Approval cards

A control must tell the truth about what will happen, including
cost, sending, publishing, and deletion. Approval cards therefore:

- Name the exact action in plain words ("Allow Sangam to …?"),
  with what will happen and what Deny does: "Nothing runs until
  you allow it. Deny stops this step."
- Offer **Allow** and **Deny** as one decision — deciding disables
  the pair together, once. **Always** appears only where it is
  genuinely offered, says it can be revoked, and is never offered
  for delete/publish/spend/send (the never-Always floor).
- Never auto-decide: email never auto-sends, AI-drafted
  automations never auto-activate, and voice alone cannot decide
  a card that needs a tap — the card says so.
- Stay attached to the exact words judged: a confirmation belongs
  to the text it was asked about, and stale answers cannot be
  kept under edited words.

## Icons

One icon family: the vendored Font Awesome subset (178 named icons
on first load, measured 2026-12-25 from the subset manifest; the
full sheet lazy-loads for message HTML and custom CSS). Never a
second set, an emoji, or a one-off drawing that shouts beside its
neighbours. Judge weight and size beside sibling icons and their
text, at the size people actually see, on light and dark paper.

- **One weight per row** (one weight, judged beside siblings). Solid is the default; regular is the
  quiet weight for secondary rows that are regular as a whole
  (the message-action row); brands only for brand marks. A glyph
  keeps one weight unless a recorded exception in
  `scripts/audit_icons.py` explains the sibling row.
- **One name per concept** — the current canonical name
  (`fa-xmark`, `fa-clock-rotate-left`); old aliases split searches.
- **Size from text.** No Font Awesome size utilities, no inline
  `font-size`/`color` on a glyph; colour is inherited from the
  control so themes and states stay truthful. A data-coloured dot
  passes its colour through a CSS variable.
- **Named or hidden.** Decorative glyphs carry
  `aria-hidden="true"`; the control carries the plain name.
- Adding an icon means regenerating the subset
  (`scripts/subset_fontawesome.py`) and keeping
  `scripts/audit_icons.py` clean — the family contract is checked,
  not remembered.

## Motion and loading

Motion explains change; it never decorates waiting. Transitions
are short and calm, entrances rise a few pixels and settle, and
nothing loops except a loading indicator. Loading prefers
**skeleton lines** shaped like the coming content, the panel
marked busy, and one quiet "Loading…" for screen readers only if
the wait is real — fast loads stay silent and many sections
loading together never pile up announcements. Where a mark is
needed it is the hand-drawn chalk arc and small diya flame — slow,
uneven, quiet — not a generic spinner; button/chip loading uses
the same small flame in place so layout does not jump. Known
progress shows real progress; unknown waits say what is being
waited for. Hidden tabs do not poll.

## Accessibility

- WCAG AA contrast (4.5:1 normal text, 3:1 large text/UI) in every
  theme, measured from computed styles.
- Touch targets at least **44px** on phones, including composer
  controls while recording (secondary controls yield so mic,
  timer, cancel, Send, and Stop stay on-screen at 44px). Hover is
  never the only way to reach an action; a plain tap summons no
  keyboard, while keyboard/switch activation hands focus to the
  message box instead of dropping it to the page.
- Visible focus everywhere (`:focus-visible`, `--focus-ring`),
  skip-to-content link, modals trap and restore focus, and focus
  is never lost to `<body>` by a re-render, resize, or removal —
  it lands beside the removed row or in the panel that took over.
- **Reduced motion** is respected from both
  `prefers-reduced-motion` and the in-app setting: the loading
  mark becomes still and content appears without travel.
- State is spoken, not only shown: toggles, counts, results,
  changed-from-default, and divider share are announced.

## Responsive behaviour and weak laptops

Desktop and mobile are the same product at different widths, not
two designs. At phone width the sidebar becomes a **drawer** (New
chat visible while open, one toggle outside it, profile popup
closing truthfully across the breakpoint), tab strips scroll with
visible cues, panels stack or sheet, the palette list fills the
sheet, and no page scrolls sideways. Artwork auto-sizes for both.

Weak laptops are first-class: first load stays lean, artwork and
the full icon sheet lazy-load, hidden tabs do not poll, and non-AI
creation (documents, diagrams, automation) works fully with no
model at all. No screen may require a model, a key, or a strong
laptop to be useful.

## Do and do not

Do: reuse tokens and shared components; write the plain sentence
first; keep one primary action; name controls for screen readers;
show honest loading, empty, error, and offline states; verify in a
real browser at desktop and phone widths, empty and data-filled.

Do not: add sidebar destinations; use gradients/glow/glass as
decoration; hide actions behind hover (the one recorded exception
is message action rows — latest always shown, earlier on
hover/focus, always on touch, user-settable to Always); fake
progress or reasoning; auto-send, auto-publish, or auto-activate
anything; claim perfection from local probes.

## Known gaps

Live legs (real phone, real provider, physical screen reader,
Windows desktop shell) remain unproven until exercised on real
devices — say so plainly. This document states the design
principles Sangam is held to; it is not a claim that every screen
already meets them perfectly.
