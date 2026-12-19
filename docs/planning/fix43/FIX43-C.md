# FIX43-C — screens/content/buttons/a11y (FIX round 43, no push)

Probes: `tests/e2e/probe_fix43_screens.py` (all 30 tools 1440+390
touch, 320 reflow, Settings categories, dark mode option),
`probe_fix43b_screens.py` (expanded details/Show-details states,
welcome/login, tab picker/profile/palette open, models subnav).
Real backend + Chromium. New angles vs fix42: label-in-name, nested
interactives, aria-hidden focusable, invalid ARIA values, input
type/spellcheck semantics, non-text field-border contrast,
scroll-region keyboard access, table semantics, link hygiene,
ragged left edges / card-row height variance, text measure, 320px
reflow. Chat/composer is batch A's — findings noted only.

## Fixed (6 groups)
1. Code/data fields spellchecked like prose (Diagram JSON, subtitle
   segments, Agent bundle, MCP client config, Workflow definition /
   prompt graph / test input / pinned data / node config, security
   code review, CSV data, diagram source, tidy-data + result):
   spellcheck=false + autocapitalize=off; workflow test input also
   gained its missing accessible name ("Test input (JSON)").
2. Disabled without a reason: subtitle Download .srt/.vtt/.ass
   ("Build subtitles first", updated on edit/build), Files refresh
   pair before first load ("Checking your files first…"), Code
   "Ask" ("Type a symbol name or path first"), Workflows "Submit
   to my server" ("Connect your graph server first"), delegate
   Agent select, Files "Refresh files" while loading. Titles clear
   when the control enables.
3. Quality & checks starter JSON `<pre>` scrolled sideways at 390px
   (733/342) with no keyboard way in: tabindex=0, role=region,
   named label; hint plain ("Copy a starter, then paste…").
4. Plain words: reply speed (latency) in routing + privacy,
   local model servers (inference servers), voice service address
   (was "voice endpoint", backend detail), Brave key glossed as a
   secret code, subtitle formats glossed, Diagram check marked
   Advanced, custom-quick-actions / speech / graph-server setting
   descriptions plain-first.
5. Transparent output: `.lib-skill-md` / `.ca-file-preview` /
   `.ca-map-out` were filled boxes around file/markdown/program
   output — now transparent ground, no radius, text on the panel
   edge (mono + scroll cap kept; they are files). Terminal log
   keeps its sunken terminal identity. Welcome suggestion rows
   41px on coarse pointers → 44px floor (390/320 measured).
6. Settings string fields: web-address settings render type=url +
   inputmode=url + autocomplete off; JSON-shaped settings get
   spellcheck/autocapitalise off. Before, all were plain text.

## Verified not defects
Label-in-name hits are shortcut kbd pills and the new-tab link
(visible words contained); duplicate ids, broken refs, nested
interactives, bad ARIA, table semantics, link hygiene, card-row
variance clean at 1440+390+320, overflow 0 on every tool at 320;
field borders ≥3:1 (FIX11 border-control holds); phone targets
44px with touch emulation (40px without is the fine-pointer rule);
password-maker output is text on purpose (shown to copy);
wake-word reason is the hint directly below; poster "YOU ARE
INVITED" is artwork copy; OAuth/API-key in Settings Keys is the
developer-depth section. Chat notes for batch A: Format pill
55×28 phone, composer/tab 36px desktop rows, palette mode
buttons 36px desktop.

Tests: `tests/test_fix43_screens.py` (6) + neighbouring suites.
Mobile geometry unchanged except suggestion rows +3px and preview
padding-inline removed. No push/ZIP.
