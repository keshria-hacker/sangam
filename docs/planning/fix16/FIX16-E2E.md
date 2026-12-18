# FIX16-E2E — customer E2E round 16

Round 16 worker. Phases stopped, no new features, no push/ZIP.
Base `3f3d8060`. Branch `fix16-e2e`, worktree
`~/workspace/sangam-fix16-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Assigned journeys: welcome→account→login→chat
streaming/Thinking→agent-style create document/automation/image/
audio with undo→voice/telling→mobile QR states→settings→no-AI
office exports.

Probe: `tests/e2e/probe_fix16_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider leg (mini local model not
run this round; mock leg is the streaming/Thinking evidence).
Runs: first 15/19, final **19/19 checks passed** (exit 0).
Failures analysed below: three real defect groups fixed, the rest
probe-side (instant-undo handle is held by the UI session; QR
start plainly refuses 409 on this loopback-only VM).
Regression pins `tests/test_fix16_e2e.py` (3) + neighbours
`test_fix15_e2e` + `test_fix14_e2e` + `test_fix13_e2e`:
**11 passed** isolated (`/dev/shm/sangam-fix16-e2e`).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02 welcome→account | Namaste welcome → create account in UI → composer, no page errors | PASS |
| J03 login | Wrong password plain 401, right password in | PASS |
| J04 doc exports | No-AI docx/pdf/odt/html/md/txt real files, Hindi kept in docx, bad format plain 422, unsaved draft exports | PASS |
| J05 sheet exports | xlsx/ods/csv/pdf; formula `=SUM(A1:A2)` result 5 in CSV | PASS |
| J06 slides exports | pptx/pdf/odp/handout real files | PASS |
| J07 note undo | Create → delete → undo brings it back; double-undo plain 409 | PASS |
| J08 automation undo | Create paused → delete → undo restores it | PASS |
| J09 instant undo | UI chat `note that …` then `undo that` removes it (frontend holds the session handle) | PASS |
| J10 image/audio | No engine → plain 503 refusal, no fake output; status plain | PASS |
| J11 Hindi voice | Time/date/day/briefing Roman + Devanagari instant; story/poem falls through | PASS after fix |
| J12 everyday | Cube root/square/half/double/bare percent/Hindi 21–29 instant; look-alikes fall through | PASS after fix |
| J13 telling | Telling + what-needs-me plain after work created | PASS |
| J14 QR states | LAN-off plain 403; start plain 409 loopback guidance in this VM (full approve/deny lifecycle not exercisable here); bogus secret generic 404; devices + revoke-all | PASS (VM state) |
| J15 settings | Round-trip theme+LAN kept; invalid theme plain 422, stored value unchanged | PASS |
| J17 restart | Document/sheet/deck/automation/note + settings survive | PASS |
| J18 mock chat | Reply streams; Thinking expands; no errors | PASS |
| J16/J19 logs | No Traceback in any leg | PASS |

## Defects found and FIXED

All in `mainfiles/backend/instant_commands.py` (the no-model
voice/chat floor) — each fell through to the model, so a
no-model/voice user got no answer:

1. **Hindi time/date/day/briefing unhandled** (J11, the FIX15
   honest remainder): `samay kya hai` / `समय क्या है` /
   `kitne baje hain`, `aaj ki tareekh kya hai` /
   `आज की तारीख क्या है` / `aaj kaun sa din hai`,
   `mujhe briefing do` / `aaj kya karna hai` (Roman +
   Devanagari) now answer instantly. Story/poem look-alikes
   (`samay ki kahani sunao`) still fall through.
   Pin: `test_hindi_time_date_briefing_instant`.
2. **Cube root / square / half / double / bare percent
   unhandled** (J12): `cube root of 27` (incl. negative),
   `12 squared` / `square of twelve`, `half of fifty`,
   `double of 21`, bare `15% of 200` now answer instantly
   through the exact calculator. Look-alikes (`half of the
   moon is dark`) still fall through.
   Pin: `test_cube_square_half_double_bare_percent_instant`.
3. **Hindi number words 21–99 mostly missing** (J12): the table
   had only `ikkees`/`baais`, so `ikkis jod das` fell through.
   Common Roman spellings + Devanagari forms for 21–99 added.
   Pin: `test_hindi_numbers_21_to_99_instant`.

Instant help text updated to name the new forms.

Probe-side notes (not product defects): the instant-undo handle
is held by the frontend session by design — the API alone
honestly answers there is nothing in its session to undo, and
the UI journey (J09) proves removal; QR pairing start refuses
plainly 409 with guidance on this loopback-only VM, so the
approve/deny/claim lifecycle was not exercisable here (owner
phone proof stands, 2026-12-16).

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- Hindi instant forms are strict whole-message shapes; compound
  Hindi (e.g. `bees panch` = 25, Hindi unit conversion) still
  falls through to the model. PDF export replaces non-Latin
  script with `?` and says so in the export note (Word/HTML keep
  every script) — unchanged, not claimed fixed.
- Image/audio generation with a real engine, live providers,
  real mailbox, full QR lifecycle, and the mini local model leg
  were not exercised this round. No push made, no merge; his
  laptop/phone retest after a push he instructs is the real
  proof.
