# DESIGN.md — Sangam's visual language

Read this before writing or changing Sangam UI. It records the *roles
and reasons* behind the design, not only values: when a screen is not
covered here, choose the option that keeps the same feeling. Exact
token values live in `mainfiles/frontend/css/style.css`; the detailed
token/component record is `docs/DESIGN.md`. If this file and the CSS
disagree on a value, the CSS wins and this file should be corrected.

## Visual theme and atmosphere

Sangam feels like a calm paper notebook with hand-drawn chalk
artwork: warm paper ground by default, ink-dark alternative, one
marigold accent, generous whitespace, and quiet surfaces. The welcome
screen carries the chalk Sri Krishna teaching the Bhagavad Gita;
empty chalk scenes are the default backgrounds and devotional artwork
is a secondary choice. The interface itself stays plain so the
artwork can carry the soul.

Minimalistic, clean, comfortable, and user friendly for everyone from
beginner to developer. **Plain language first, developer depth one
click deeper.** No AI slop: no purple/indigo gradients, glassmorphism,
glow, decorative blobs, identical stat-card walls, emoji icons, or
grey-on-white body text.

## Colour roles

- `--bg-base` is the paper/ink page ground. Panels sit on it; they do
  not float above a gradient.
- `--bg-surface`, `--bg-elevated*`, `--surface-raised`, and
  `--surface-sunken` separate resting, raised, hover, and inset areas.
  A panel inside a panel flattens into a group instead of nesting
  another bordered box.
- `--text-primary` carries the message, `--text-secondary` supports
  it, `--text-tertiary` labels it. Body text is never decorative grey.
- `--accent` (marigold) marks the one primary action and small moments
  of warmth. It is not a background wash for whole screens.
- `--success`, `--warning`, `--danger`, and `--info` mean what they
  say. Destructive actions use danger colour and plain words.
- Borders are hairlines that organise, not frames around everything.
  Focus uses the visible `--focus-ring`, never colour alone.

Contrast is WCAG AA in both themes, measured from computed styles.
A custom accent is derived/guarded so text on it stays readable,
and every accent-coloured foreground mark — words (links, toggles,
active tabs), icons, badges, lone state dots/bars, chart/diagram
strokes, the typing caret — takes `--accent-text`, the accent mixed
toward the ink, so a pale or black custom accent never makes its
own marks invisible (P51B122-I words, P51B123-I marks; measured
1.02–3.3:1 before). The accent itself stays the ground under
derived `--on-accent` text (primary actions, count badges).

## Typography

One comfortable reading scale (`--text-micro` to `--text-hero`), real
hierarchy, one hero figure per screen at most. Headings name the job
in plain words; hints are captions beside their control, capped to a
readable measure, not paragraphs narrating the page. Monospace is for
code, keys, and exact values only. Numbers that people compare use
tabular figures where the surface supports them.

## Layout and spacing

- The sidebar is law: brand, **New chat**, **Search chats**, history,
  user profile. Destinations live in the top tabs, command palette,
  and profile menu — never re-added to the sidebar. One toggle outside
  the sidebar opens/closes it (Phase 23: remembered on desktop, drawer
  on phones); the toggle is chrome, not a destination. Search state
  tells the truth (P51B111-C): the archived view is labelled in the
  history and counted on Filters, Clear filters clears archived
  too, Filters never disables while a view is on (no trap), search
  has a visible clear button (Escape is unreachable on phones),
  clearing words re-runs any remaining filter/archived search
  instead of stranding "Searching…", New chat returns the list to
  the full history, results/no-results are announced, the active
  row carries `aria-current` and pinned/archived are in row names,
  ArrowUp from the first row returns to search, and IME composing
  words are not a search yet. Every New chat path returns the list
  (P51B112-C: sidebar button, Ctrl+K — including already-new — and
  the command palette; delete/archive keep the working view), and
  the palette tells the truth: hints name the effective (rebound)
  keys in the palette and on the welcome screen, multi-word search
  matches in any order, Home/End/Page keys move, IME Enter/Escape
  belong to composition, switching mode keeps typed words, a
  command runs once, counts are announced, Export with no chat
  says so before any dialog, Ctrl+P never opens under a modal
  dialog or behind login, and on phones the list fills the sheet.
- One primary action per screen or form. Secondary actions stay
  visibly secondary; destructive actions are separated and named.
- Spacing follows the 2px token grid (`--space-N`). Comfortable hit
  areas beat density; density settings may tighten or relax the whole
  app, but a single screen never invents its own rhythm.
- Repeated card walls are one keyboard Tab stop with arrow/Home/End
  movement and per-item accessible names. Distinct toolbars keep
  their own stops so actions are not hidden.
- Empty states name the job and carry the one action that fills it.
  Error states say what happened in plain words and offer the retry.

## Components and states

Buttons, inputs, selects, textareas, switches, tabs, modals, toasts,
and confirmations come from the shared patterns in `docs/DESIGN.md`
and the surface helpers — a new screen reuses them instead of
inventing a local look. Every icon-only control has `title` and
`aria-label`; toggles expose their state; tabs use roving tabindex;
modals trap and restore focus. Disabled means truly unavailable, with
the reason nearby when it is not obvious. A control must tell the
truth about what will happen, including cost, sending, publishing,
and deletion — those need approval, and email never auto-sends.

Creative tools follow the same restraint: a limited, named colour
palette before an infinite picker, a clear grid before freeform
chaos, and plain buttons ("Brighter", "Pixel art") before jargon.

## Icons

Sangam has one icon family: the vendored Font Awesome subset
(178 named icons on first load, full sheet lazy-loaded for message
HTML and custom CSS). New icons join that family — never a second
set, an emoji, or a one-off drawing that shouts beside its
neighbours. Before adding or changing a glyph, look at the row it
will sit in: weight and size are judged beside sibling icons and
the text they support, at the size people actually see, on light
and dark paper. If a supporting glyph draws the eye away from its
action, quieten it before enlarging anything else.

- **One weight per row.** Solid is the default. Regular is the
  quiet weight, reserved for secondary rows that are regular as a
  whole (the message-action row). Brands only for brand marks. A
  glyph keeps one weight across Sangam unless a recorded exception
  in `scripts/audit_icons.py` explains the sibling row that needs
  the other.
- **One name per concept.** Use the current canonical name
  (`fa-xmark`, `fa-clock-rotate-left`); old aliases split searches
  and duplicate subset rules.
- **Size from text.** An icon is the size of the text beside it
  unless a `--text-*` token rule says otherwise. No Font Awesome
  size utilities, no inline `font-size` or `color` on a glyph:
  colour is inherited from the control, so themes and states stay
  truthful. A data-coloured dot passes its colour through a CSS
  variable, like the knowledge chips.
- **Named or hidden.** Decorative glyphs carry
  `aria-hidden="true"`; the control carries the plain-language
  name (`title` + `aria-label` on icon-only controls). An icon
  never replaces a label a beginner needs.
- Adding an icon means regenerating the subset
  (`scripts/subset_fontawesome.py`) so the manifest pin stays
  honest, and `scripts/audit_icons.py` must stay clean — it is
  the family contract, checked, not remembered.

## Motion and loading

Motion explains change; it never decorates waiting. Transitions are
short and calm, entrances rise a few pixels and settle, and nothing
loops except a loading indicator. Loading prefers **skeleton lines**
shaped like the coming content, the panel marked busy, and one
quiet "Loading…" kept for screen readers only if the wait is
real — fast loads stay silent and many sections loading together
never pile up announcements (UI round 14). Where a mark is needed, it is the hand-drawn chalk arc and
small diya flame — slow, uneven, quiet — not a generic spinner.
Button and chip loading use the same small flame mark in place, so
the layout does not jump. Progress that is known shows real progress;
unknown waits say what is being waited for. All animation respects
reduced motion (`prefers-reduced-motion` and the in-app setting): the
mark becomes still and content appears without travel.

## Responsive behaviour

Desktop and mobile are the same product at different widths, not two
designs. Artwork is auto-sized for both. At phone width the sidebar
becomes a drawer, tab strips scroll with visible cues, panels stack,
and no page scrolls sideways. Touch targets stay comfortable; hover
is never the only way to reach an action. Weak laptops are
first-class: first load stays lean, artwork lazy-loads, and non-AI
creation (documents, diagrams, automation) works fully offline of
any model.

## Do and do not

Do: reuse tokens and shared components; write the plain sentence
first; keep one primary action; name controls for screen readers;
show honest loading, empty, error, and offline states; make canvas
blocks and menus full keyboard journeys (Tab to reach, arrows to
move, Enter to edit, Escape to close) with focus restored after
re-renders (UI round 15); keep dialogs truly modal — Tab stays
inside, focus returns on close (UI round 16); when a form needs
something first, mark and focus the exact field instead of only
showing a message (UI rounds 17–44); a submit that spends or
changes something fires once and always re-enables, including
email/calendar/routing/distribution double-send paths (UI rounds
18–39); unseen states tell the truth — no silent returns, stuck
loaders, or uncapped lists without a showing-note, and a capped
list says how many it is showing (UI rounds 19–44, incl. approvals/
group/podcast/settings-security/life/devices/theme, setup/profile/
personalization/eval-suites/quality-loop and watched folders/everyday/
library/actions-filters; home/doctor/notifications/inspector/
analytics/shortcuts/setup-presets UI24; runs crew/team/needs-you/
approaches, learnings, memory editor, model catalogue, work
loader UI25 — a poll re-render never wipes typed words, Allow/Deny
pairs disable together, unparsed goal lines block instead of
vanishing; Settings P51B110-C — typed-but-unsaved words in any Settings form
survive a category switch and warn before leaving, a row's name is
a real label for its control, and changed-from-default is spoken,
not only a dot; Settings P51B115-C — every row block sits under one
plain heading (no headingless rows above named sections, Default &
pinned models first in All models), search ranks the exact name and
the named category's own places first, ArrowUp from the first result
returns to the search words without editing the setting and Escape
in results clears the search, landing on a result keeps a named way
back to those results, and a row's Reset is a Tab stop only when the
value is changed (unchanged says already at default);
Settings P51B121-C — a category is called by one name everywhere
(Models & providers in the list, the title, and every note pointing
to it), and typing a category's full name in search finds that
category's own places, its sections first;
Settings/Design P51B125-C — typing a one-word category name in full
(Appearance, Writing) finds that category's places too, everyday
words reach their one place (customize/customise → Design your
Sangam, speaker/mic → Voice, never a prefix lookalike first), words
typed while a Save is in flight stay an unsaved draft until their
own Save, and a saved profile shows the trimmed words actually
stored without overwriting newer typing;
workflows describe/templates/graph-server/app-form/runs,
library developer tools, privacy overview UI26 — a reload or live
refresh never wipes typed words, a partial load shows what loaded
and names what did not, a failed toggle returns to its true state;
chat panels + Quality & checks UI27 — a confirmation belongs to the
exact words judged, stale answers cannot be kept under edited
words, a ticked model is never silently dropped; canvas editors
UI28 — edits during a save stay unsaved, downloading is not
saving, a stale preview is never exported as current; Create
tools UI29 — typed words are never silently overwritten, stale
results are labelled, Run blocks on an edited dataset;
Documents/Motion/change-review UI30 — template picks ask before
replacing typed work, renders/creates/deletes/exports fire once,
earlier-words results are labelled, review choices never silently
reset; Automations/Compare/Research UI31 — typed words never
silently discarded, scope-load failure holds the save, winner
buttons re-enable after a run; Email/Calendar UI32 — editor
words are asked about before discard, words typed while saving
stay named unsaved, a stale saved draft is never sent over
newer unsaved edits, failed loads keep the shown list labelled
possibly out of date; Voice/Media/Teams UI33 — clean/tidy keep
newer words, over-limit speech is held before sending, a new
transcript never replaces words in the box, silence is named,
failed voice/job loads keep and label what is shown, one media
job per submit, hidden tabs do not poll; Studio/Polish/
Notifications UI34 — a failed gallery/search refresh keeps and
labels what is shown, never fake-empty, stale diagram/subtitle
outputs are labelled for the earlier words with downloads held
until rebuilt, typed generation/podcast words are kept and named
unsaved, created-but-refresh-failed says created with in-place
retry, cancelled jobs stop polling; Learn/Image/Budgets
UI35 — progress/scope failures are named not fake-empty, typed
milestone/vary words survive re-renders, re-run/vary disable
together, a 0 budget cap is a cap never no-cap, saved-but-
refresh-failed says saved; Analytics/Setup/Workspace
UI36 — a failed refresh keeps and labels what is shown, never
fake-empty, malformed rows never crash the screen, retry fires
once, Apply really disables while applying; Calendar/Email/
Automations UI37 — unseen states stay honest and the calendar
opening view is the user's choice; Library/Files/Code UI38 —
unseen states stay honest, Files stale rows go inert with focus
restored, and the Files opening sort is the user's choice;
Design/Poster/Data UI39 — unseen states stay honest and the
Design preview opening width is the user's choice;
Chat/Models/Inspector/Home UI40 — a length-truncated reply says
so and offers Continue in place, the duration chip counts
thinking not writing, Stop looks stopped at once, and unseen
states stay honest; Chat/Sidebar/Notifications/Home UI41 — the
Thinking auto-collapse never overwrites the user's expand choice
or the Show thinking setting, an empty message edit keeps the
editor and says why, malformed chat/notification rows never
blank the surface, inline rename fires once and Escape really
cancels, and the telling strip's minute poll revalidates
instead of re-shipping its body; Chat UI42 — Copy works on a
phone over plain-HTTP LAN (no secure-context clipboard), a typed
draft is never silently replaced by a suggestion, follow-up,
quick or custom action, dead Regenerate/Continue clicks say why,
malformed message rows never crash the render, empty/over-cap
audio attachments are named, and the jump-to-latest button says
when new reply text arrived below; Chat UI43 — collapsed Thinking
never re-renders unseen reasoning, one More menu open at a time
(outside press closes, arrows move), empty replies never fake-copy
or fake-save, feedback cannot double-toggle, message edit is
IME-safe, auto-scroll-off still marks new text below, and
load-older/routing/custom-action/panel failures say so; Chat UI44 —
Thinking Hide never paints reasoning and Expand never auto-collapses,
version-pager actions use the version on screen (server actions say
use-this-version first), Workflow/Ask-other-models use this reply's
prompt not the latest, empty quote/download and dead branch clicks
say why, save-as-prompt fires once, follow-up chips never go stale
or double-send, quality check/rewrite never race or fake-copy; code blocks P51B119-C — Copy carries its visible word (Copied/Copy failed swap in place), Run names the Python code in plain words (no sandbox jargon) and its result is a labelled status, Analyze is described in plain words everywhere it is offered,
Copy failed names the manual next step, and a silent Run says it
ran but printed nothing (P51B126-C); Design your Sangam P51B120-C — a saved look whose
background is your own image never claims Current (the image link
is never captured, so Apply keeps your link), applying a saved
theme asks before replacing colours set by hand like a ready look
does, and its words are plain (own colours, readable contrast,
refused imports mark and focus the pasted words); cosmetic P51B120-I — a narrow split column never squeezes a document title to a stub or paints the model name over the next composer control (it ellipsizes, full name in the title), document-tool labels never sit under their select, and with only two tabs a phone tab label stays whole; cosmetic P51B121-I — a required mark stays on its label's line (never its own row under the word), a disclosure summary label is never squeezed word-by-word beside its hint, and a heading's hint keeps a visible gap from the name it describes; P51-FIX — the composer More panel is a compact grouped menu floating above the composer (Next reply / This chat, two columns, one column on phones, outside-click/Escape closes), never an inline row growing the composer; usage/token counters live in the quiet meta line under the controls, and the previous failure's link never floats over a live reply); one calm
message at a time when no model is set up, plain activity first with developer depth one click deeper, and
plain-name "Start here" discovery in the "+" picker (Q1/Q2 refinement); no duplicate page-title
bar under the tab strip — the tab names the page (Phase 23); the tab
bar is see-through by default, blending with the page ground (active
tab a clear chip), with Solid / Soft tint + strength as the user's
choice in Appearance (P38-TABBAR) and captured by saved themes
(P39-UI32-CUSTOM); the "+" menu's Start here list and hidden
features are the user's choice in Personalization › Your + menu —
hiding never removes a destination (Pages and Ctrl+P still reach
it); letter spacing, exact chat width and space between messages
(`messageSpacing`, UI34) and wrapping long code lines
(`codeLinesWrap`, UI35) and the usage screen opening range
(`analyticsDefaultRange`, UI36) and the calendar opening view
(`calendarDefaultView`, UI37) and the Files opening sort
(`filesDefaultSort`, UI38) and the Design preview opening
width (`designPreviewWidth`, UI39) and message action rows
(`messageActionsVisibility`, UI40 — latest message only by
default, earlier rows on hover/focus, always on touch, Always
one setting away) and how many recent chats Home lists
(`homeRecentChats`, UI41) and what Copy puts on the clipboard
(`copyMessageFormat`, UI42 — Markdown as written, or plain text
as shown) and message action labels (`messageActionLabels`, UI43
— icon and word by default, icon only for a tighter row) and quote
style (`quoteStyle`, UI44 — quote marks by default, plain words) are
plain Appearance/Chat settings and one-place Design-your-Sangam
groups (P51-D adds composer tint/density, chat width, background
scope, message actions, code wrap, interface size there; a saved
theme now restores that whole look including background artwork —
never the user's background image link) and card text wraps inside
its card and empty states carry their one action (P51-D), and the
details/inspector panel width is the user's
(240–560px, UI33; phones still stack it full-width); dictation shows the words being heard in the composer (not only
in a voice conversation), the mic toggle exposes its pressed
state from rest, cancelling dictation returns focus to the mic,
browser microphone errors name their fix, the composer More
panel floats above the whole composer on phones too (never over
the typed draft), and boot never reopens a draft chat over words
already typed while it loaded (P51B109-C); the More dot counts
only real opt-ins (opening Mode/Tune at defaults never lights it,
one-shot web search clearing clears it), phone recording yields
secondary composer controls so mic/timer/cancel/Send/Stop stay
on-screen at 44px, keyboard Stop hands focus to the message box
before disabling, Speak/mic names and tooltips follow their live
state with `aria-pressed` from rest, and a stale recognition
result never resurrects the dictation caption (P51B113-C); the
artifacts side panel reserves Close split's row so it never covers
the panel's own controls, Escape never closes it while typing (and
returns focus to the tab from panel, Close, or divider), a cancelled
divider drag ends, the phone sheet makes the pane under it inert,
and the divider announces its % share (P51B114-C); panel resize
P51B126-C — a cancelled divider drag reverts to its start share and
never saves, PageUp/PageDown resize by 10, and shrinking to the
phone sheet lands divider focus in the panel, never on `<body>`; welcome/auth
(P51B117-C) — a second reset in one visit is a live form again
(fields enabled, submit shown, no stale success), a wrong
authentication code marks and focuses the code field alone, Copy
code's label always restores, Back to sign-in focuses the next
field needed, the artwork caption is spoken once, and the profile
popup survives resize/scroll repositioning but closes truthfully
(aria-expanded and focus agreeing) across the sidebar breakpoint;
welcome/auth/sidebar (P51B124-C) — "click or tap anywhere, or press
Enter" is true on the empty chalk scene outside the card and with
focus on the page body (the language picker still never advances),
a username corrected on the forgot form carries back to sign-in and
re-forgot instead of the stale wrong name, and keyboard Archive /
Restore-from-archive lands focus beside the removed row (or the
search box when none remain), never on the body, while a plain tap
summons no keyboard;
chat Thinking/streaming (P51B118-C) — collapsed Thinking speaks
its current real step (not only "Thinking…"), Continue/Regenerate
stream in place with the old reply and its Continue button truly
hidden, and phone keyboard focus hands to the message box instead
of dropping to the page; chat keyboard focus (P51B123-C) — code
Run restores focus after disabling itself, and phone keyboard/
switch activation of a follow-up chip or suggestion card hands
focus to the message box (a plain tap summons no keyboard);
chat/composer final pass (P51B127-C, measured clean 54/54 both
widths) — Send names its state (type something first / Send /
Queue beside Stop, queued words auto-send), a draft survives
reload and a failed send with the plain kept-below message, the
newline-key hint is spoken and width-true, and message actions,
More menu, Edit and Regenerate are full keyboard journeys with
44px phone targets;
verify in a real browser at desktop and mobile widths, empty and
data-filled.

Do not: add sidebar destinations; copy another product's look, name,
or branding; use gradients/glow/glass as decoration; hide actions
behind hover or roving toolbars (the one recorded exception is
UI40 message rows: latest always shown, earlier on hover/focus,
always on touch, user-settable to Always); fake progress; auto-send, auto-
publish, or auto-activate anything; or ship a screen that only works
with a model, a key, or a strong laptop.

## Known gaps

Line spacing is a user setting since P38-CUSTOMIZE (Compact–Extra
roomy; Comfortable is the shipped 1.55/1.7); letter spacing and
exact chat width joined it in P39-UI32-CUSTOM. Some editor toolbars keep many
distinct Tab stops by decision. Live legs (real phone, real provider,
physical screen reader) remain unproven until exercised on real
devices — say so rather than claiming perfection from local probes.

## Thinking and Settings feedback

Hide applies to provider text immediately, including finished replies. Real
activity remains available inside Thinking. Show restores the same text when
the panel is open. Settings search with no usable words should never surface
unrelated actions such as Reset. At 390 × 844 the mic measured 44 × 44 CSS
pixels with touch input and 36 × 36 with a fine pointer.

When a split view becomes a sheet, keep the focused divider available until
the layout handler can transfer keyboard focus into the panel. Hiding it in
CSS first lost focus in 4 of 25 Chromium resizes. All 25 retests kept focus.

## Local answers and version feedback

Show Sangam as the author of an instant answer and omit the provider tag.
The setup banner gives two runnable examples. Keep the workflow version
visible after a successful save and leave it unchanged when a save fails.
