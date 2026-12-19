# FIX30-D — non-chat screens UI/UX/a11y/content measured fixes

Base `cdb3ad0f`, branch `fix30-d`. Phases stopped, no new
features, no push/ZIP, mobile protected. Scope: welcome/login/
sidebar/tabs/documents/automation/media/settings and the other
non-chat surfaces, premium nothing-random.

Probes (real backend + Chromium, internal only):
`tests/e2e/probe_fix30_screens.py` — new angles vs fix29:
dark/oled/high-contrast and blue/teal/amber accent contrast
(incl. placeholder and input-border non-text contrast) on all
30 tab tools, welcome/login in light/dark/oled, every settings
category in dark, 44px target census at 1440 + 390 touch, WCAG
1.4.12 text-spacing on all tools, jargon census, keyboard
journeys (welcome/login/sidebar/tabs/profile/search/tab-context/
settings/documents/automations/media), seeded sidebar chats,
agent form/builder and automation builder states. Scratch
`/dev/shm/s30d`. After-probe (`F30_MODE=verify30`) verified
every fix in the live app at 1440 and 390 touch.

## Defect groups fixed (4)

1. **Sidebar search keyboard dead end.** ArrowDown in Search
   chats did nothing; Escape left the filter in place. Now
   ArrowDown steps into the first result row (the roving
   history list takes over) and Escape clears the search,
   restoring the full list with focus kept. Verified seeded:
   "Spring" -> 1 row, ArrowDown focuses "Open chat: Spring
   fair plan", Escape -> value '', 2 rows, focus in search.
2. **Touch targets.** Checkbox/radio label rows measured 32px
   and sliders 32px on coarse pointers; the settings-search
   clear button was 28x28 desktop, 28 wide on phones. Coarse
   rows/sliders now 44px; clear button 36x36 desktop, 40x44
   touch, search padding widened so text never slides under
   it. Verified check rows 40 desktop -> 44 touch, clear
   36x36 / 40x44. Desktop geometry otherwise unchanged.
3. **Plain words in Agents.** Tool pickers, agent/builtin/
   template cards and the route preview showed raw snake_case
   (`web_search`, `run_bash`...); the 4-step builder review
   showed the raw policy enum (`always_ask`); "tool call",
   "tool calling", "system prompt", "bound procedures",
   "Prompt IDE", "dry-run", "bound/binds", "UPDATE AVAILABLE"
   faced the user. Now plain labels everywhere (Search the
   web, Run commands, Ask before every action, Instructions
   for this agent, Skills, Prompt studio, update available);
   stored values unchanged. Verified: no snake_case or
   "system prompt" in the live Agents surface.
4. **Plain words in Automations/Settings.** "Custom (cron)"
   and "Schedule code (cron)" -> schedule code; backup hints
   on three surfaces no longer say "Snapshots the database
   and vector index, then proves the restore"; briefing hint
   no longer says "digest of monitored updates".

## Clean as measured (no change)

Contrast in dark/oled/high-contrast and blue/teal/amber
accents on all 30 tools, welcome/login in every theme, every
settings category in dark, profile menu, documents editor,
automation builder and media (only poster document-content
text over its sibling band — probe false positive, the band
is a sibling shape; poster colours are document content).
Placeholder and input-border contrast pass everywhere.
Text-spacing: only the Show-more rest-state clamps and
visually-hidden headings. Welcome/login keyboard: focus to
username after Begin, wrong-password alert wired
(aria-invalid + describedby, focus to password), empty
submit native validation. Profile menu and tab context menu:
arrows walk, Escape returns focus to the trigger; tab picker
Escape returns to the + button; settings search Escape
clears. Target census: tool controls rest at 40px desktop /
44px touch (tab-close hit area 32px desktop mouse, 52px
phone overlay — deliberate slim strip, WCAG AA pass).
Jargon left only in developer-depth surfaces (Reference/
Extensions/calendar tools) with a plain label first.

## Tests

`tests/test_fix30_screens.py` (4 pins) + neighbours,
TMPDIR-isolated under `/dev/shm/s30d`: fix30 + fix29 + fix28
+ fix27 + fix26 + fix25 screens and content suites pass.
`test_design_tokens.py` (3) and `test_fin4_hardcoded_values.py`
(5) fail identically on base `cdb3ad0f` — pre-existing, not
from this worker. First-load grows by the JS/CSS above; seam
re-pins the exact gz figure.

## Honest remaining

Activity/Documents open CLS (0.03-0.058, fix28) still needs
shift-source attribution. Calendar's everyday tools under the
calendar (92 Tab stops, fix27) and the h3-first heading
system remain seam/IA calls. The 4 Partials stay Partial;
wake word not shipped. Owner's laptop retest after a push he
instructs is the real proof; nothing claimed perfect.
