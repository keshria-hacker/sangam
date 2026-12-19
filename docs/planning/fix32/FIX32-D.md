# FIX32-D — non-chat screens UI/UX/a11y/content measured fixes

Base `5058bc63`, branch `fix32-d`. Phases stopped, no new
features, no push/ZIP, mobile protected, composer untouched.
Scope: welcome/login, all 30 tab tools, settings (19 categories),
Agents inner tabs, calendar views, tab picker / command palette /
profile chrome.

Probes (real backend + Chromium, internal only):
`tests/e2e/probe_fix32_screens.py` — new angles vs fix31:
welcome/login pre-auth (320/390/768/1440, wrong-password state),
disabled-without-reason census, vague bare-verb buttons, target
sizes (40px desktop / 44px touch), settings categories + Agents
inner tabs + calendar Month/Week/Agenda, picker/palette chrome,
WCAG 1.4.12 text-spacing injection. Scratch `/dev/shm/s32d`.
After-probe re-ran detail + chrome modes.

## Defect groups fixed (4)

1. **Agents inner views spilled on phones.** Teams monitor table
   reached R699 in a 390px viewport (model select L299 R577,
   Actions to R699); Compare and Prompt-studio model pickers
   reached R467 at 390px and 320px (select 372px wide, sized by
   its longest option "Mock (smoke test) (Mock) Auto (Auto
   routing)" — the flex picker could not shrink and the generic
   select cap overrode its 220px cap). Now pickers shrink/wrap
   with the cap restored; the monitor table is fixed-layout, its
   model select caps at the cell, Switch wraps, and the
   secondary Tokens/Context columns drop below 761px instead of
   pushing Model/Actions off-screen. Verified: no spill in
   detail mode at 320/390/1440.
2. **Disabled without a linked reason.** Tab bar strength slider
   (disabled on See-through), Import roster (before preview),
   Prompt-studio Run/Add model (catalogue state), Add task (no
   project yet), Create widget (no chat key) — the reason was
   visible nearby or in a status line but never associated.
   Each now points `aria-describedby` at that reason; Create
   widget gained the visible hint line. Verified: detail-mode
   census clean at 320/390/1440.
3. **Search inputs below target size.** Tab-picker search 32px
   tall at every width, palette search 36px desktop / 32px
   phone, palette mode buttons 36px desktop. Now 40px desktop /
   44px coarse pointers; picker input also gained the palette's
   `enterkeyhint`/`autocapitalize`/`spellcheck`. Verified in
   chrome mode: picker/palette inputs absent from the small-
   target census at 320/390/1440.
4. **Plain words / vague buttons.** Focus timer said bare
   Start/Pause/Resume beside a fully named Reset timer — now
   "Start/Pause/Resume timer" in every state. Motion step
   Remove now names its step; "t (s)" placeholder → "Seconds".
   30 lazy "(s)" counts in Activity, DevQA and eval suites →
   `plural()` ("1 finding" / "3 findings"); eval suite raw
   "mode ultra" → "improvement ultra (strictest)"; widget setup
   "chat-scoped API token / origins / msgs" → "chat-only key /
   websites allowed / messages"; photo shrinker "Max width px"
   → "Widest (pixels)".

## Clean as measured (no change)

Welcome + login at 320/390/768/1440: no spill, no small targets,
no low contrast; labels + autocomplete (username/current-
password), 48px fields, focus lands on username; wrong password
gives a plain alert, `aria-invalid` + describedby on the
password, focus moves there, typed password kept. All 30 tools
at 1440/390: no sub-40/44px targets inside tool bodies, no
spill, no low contrast (poster canvas "YOU ARE INVITED" is
artwork text on the poster ground, not UI). Settings categories
40px desktop / 44px phone, search 40/44px. Tab-close 28px box
carries a `::after` hit area to 40px (44px coarse). Required
fields already announce "(required)" via surface.js; the Agents
delegate select already says "Create an agent first (above)".
Text-spacing injection on 6 tools: no overflow; the one clipped
"Extensions" heading is the visually-hidden heading by design.
Shell/composer small targets (36px tab/composer controls, model
search) are worker A's surface, untouched. Dark scheme: the app
theme is a user setting (stays light under OS dark), so no
dark-contrast claim is made from the OS-scheme probe.

## Tests

`tests/test_fix32_screens.py` (4 pins) + neighbours, isolated
under `/dev/shm/sangam-fix32d`: fix32+fix31+fix30+fix29+fix28
screens = 27 passed; teams + compare arena + distribution +
calendar + prompt-ide annotations = 36 passed. First-load grows
by the CSS/JS above; seam re-pins the exact gz figure (budget
455,000, base 442,939).

## Honest remaining

Teams monitor at 320px did not reproduce the spill in the first
pass (table loads after team selection; 390px measurement is
the evidence, fix covers both). Seeded/populated list rows
beyond the mock account, and dark-theme contrast via the app
setting, were not re-measured this round. The 4 Partials stay
Partial; wake word not shipped. Owner's laptop retest after a
push he instructs is the real proof; nothing claimed perfect.
