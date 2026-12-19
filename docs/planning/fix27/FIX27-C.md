# FIX27-C — non-chat screens measured fixes

Base `e18e511b`, branch `fix27-c`. Phases stopped, no new
features, no push/ZIP. Scope: all non-chat surfaces. Premium,
nothing random, plain content, 44px touch, AA contrast,
keyboard/focus, mobile/speed protected.

Probes (real backend + Chromium, internal shots only):
`tests/e2e/probe_fix27_screens.py` — ALL 30 tab tools at
1440x900 light (targets, unnamed, broken aria refs, placeholder
+ text contrast, truncation, overlap, tiny text, duplicate ids,
headings, jargon, primaries), dark-theme contrast re-audit of
all 30, phone 390 audit of all 30. Second pass: settled states
(+4.5s), Tab-stop counts, More menu, profile/settings subnav,
phone 390/320 proper under-44, 720px (200% zoom equivalent).
After-probe verified every fix below in the live app.

## Defect groups fixed (8)

1. **Diagrams had two type pickers that never agreed.** 25 type
   chips were 25 Tab stops (51 total on the screen); a second
   "Diagram type" select loaded the same templates; neither
   showed the current type, not even the Flowchart starter.
   Now one roving chip stop with arrow/Home/End (51 → 27
   stops), `aria-pressed` marks the current type, and chip and
   select sync both ways (Sequence chip → select reads
   "sequence"; cancelling the replace prompt restores it).
2. **Documents template wall was 20 Tab stops** (25 total).
   Repeated card walls are one stop by design law: roving
   arrows/Home/End, 25 → 6 stops.
3. **Desktop sub-40 outliers outside the tool body.** Poster
   swatches, layer buttons and layer pick 36px; calendar day
   numbers 36, prev/next 36 wide; reference "All" segment 39
   wide; notifications panel small buttons 36 (the panel lives
   outside `.tool-tab-body`, so earlier floors missed it).
   All 40 now (44 coarse). The poster's current colour was a
   visual ring only — now `aria-pressed`, and word/fill
   swatches are one roving stop like page colour. Calendar
   event chips truncated with no title and under 40 tall —
   full title on hover, 40 tall.
4. **Phone 44 floor is width too.** Sidebar search and the
   empty-state link stayed 40 tall on coarse pointers; poster
   zoom/Fit were 41–42 wide; the "All" segment 39 wide.
   Measured after: all 44x44 at 390.
5. **Reference catalogue had no heading** until "Tool catalog"
   ~1,700px down the page, chips showed raw kinds
   (`mcp_server`, `llm_pattern`), and the intro led with
   jargon. Now an h3 "Reference catalogue" first, plain kind
   labels (Tool server / AI pattern / Note), plain intro.
6. **Saved-outputs delete-old row** sat unseparated directly
   under the empty state in a plain button. Destructive work
   now has its own separated "Tidy up old saved outputs"
   group, a danger button (40 tall), and a permanent /
   asks-first hint. The confirm dialog is unchanged.
7. **Plain words / stale homes.** Notifications still pointed
   at "Agents › Automations" (one home is Work since fix26)
   and named Gotify in the hint. Night's intro repeated the
   strip description's first clause. Data had no heading and
   bare "CSV". Calendar said "Times shown in Asia/Calcutta" —
   now "Times are in your local time (Asia/Calcutta)".
   Picker descriptions said lint / playground / UI prototypes
   / registered capabilities / iCal / inspect nodes — all
   plain now, keywords kept for search.
8. **Doctor "Review diagnostics"** had `aria-haspopup="dialog"`
   with no `aria-expanded`. Now false → true → false around
   the dialog, focus restored as before; "Download JSON" is
   "Download report".

## Clean as measured (no change)

All 30 tools light + dark: no unnamed controls, no broken
aria references, no placeholder or text contrast failures
(the one ratio-1.0 hit is paper text on the poster's brown
band, a false positive), no tiny text, no duplicate ids, no
positive tabindex. Phone 390 (all 30) and 320: overflow 0.
720px: overflow 0 on the spread checked. More menu:
aria-expanded toggles, Escape returns focus to the button.
Settings subnav sections audit clean apart from group 8.
Settled states: email/devqa/files/skills/reference loading
lines all settle; no stuck spinners. Tab chrome (36 desktop /
44 phone, close 28 desktop) is the deliberate chrome system,
unchanged. Calendar's 92 settled Tab stops are mostly the
everyday-tools panels below the calendar — a bigger IA call,
recorded, not reshuffled here.

## Tests

`tests/test_fix27_screens.py` (9 pins) + neighbours, isolated
runner, scratch `/dev/shm/sangam-fix27c`: 79 passed
(fix27 + fix26 screens, diagram import/export, poster,
calendar, runs/artifacts). Second neighbour set 82 passed,
1 failed: `test_scheduled_notifications.py::
test_backfill_pre_batch_automation` — verified failing
identically on clean base `e18e511b` (backend automation
validation; this diff touches no backend), pre-existing.
First-load grows by the CSS/JS above; seam re-pins the exact
gz figure.

## Honest remaining

Calendar page still carries lists/money + 15 everyday tools
under the calendar (92 Tab stops settled). Tool views still
start at h3 with no visible h1 (the tab strip names the
screen; changing the whole heading system is a seam call).
Seeded long lists (real mail/files/agents) remain lightly
exercised. The 4 Partials stay Partial; wake word not
shipped. Owner's laptop retest after a push he instructs is
the real proof; nothing here is claimed perfect.
