# FIX18-E2E — customer E2E round 18

Round 18 worker E. Phases stopped, no new features, no push/ZIP.
Base `8ba9f8bb`. Branch `fix18-e2e`, worktree
`~/workspace/sangam-fix18-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Assigned journeys: welcome→account→login→chat
streaming/Thinking→agent create+undo→documents/automation/
image/audio/voice/telling/night/mobile states/settings/no-AI,
real mini model if available. Fresh angles vs round 17 (agent
duplicate/export, undo journal states, document bytes, workflow
run, night caps, everyday edges, notes/prompts/project, chat
archive, data-export, and the FIX17 honest-remaining Hindi
instant forms).

Probe: `tests/e2e/probe_fix18_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama in `~/workspace/local-models`, served on
127.0.0.1:11499 for the probe). Runs: first 19/22, final
**22/22 checks passed** (exit 0). Regression pins
`tests/test_fix18_e2e.py` (3) + neighbours `test_fix17_e2e` +
`test_fix16_e2e` + `test_fix15_e2e` + `test_fix14_e2e` +
`test_fix13_e2e`: **19 passed** isolated (`/dev/shm/s18e2e`).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02 welcome→account | Namaste welcome → create account → composer visible | PASS |
| J03 mobile | 390px login → composer, no horizontal overflow, no page errors | PASS |
| J04 login | Wrong password refused plainly 401, no token; right password logs in | PASS |
| J05 agent | Create (bogus tool filtered) → duplicate → export → listed → delete copy | PASS |
| J06 undo | Journal list plain (retention stated); bogus undo 404 plain | PASS |
| J07 documents | Generate PDF + DOCX real bytes; `exe` refused plain 400 | PASS |
| J08 automation | Workflow text-node create → run 202 → succeeded, run recorded | PASS |
| J09 image/audio/voice | No-engine states honest: image 503 plain, TTS 503, status/media-history plain, no fake success | PASS |
| J10 night | No-cap + over-cap agent items refused 422 plain; briefing queued → listed → cancel → report | PASS |
| J11 telling | Collect → list → ack-all → what-needs-me plain | PASS |
| J12 Hindi instant | dedh/dhai sau, ausat, percent vriddhi/kami; look-alikes fall through | PASS after fix |
| J13 Devanagari | Conversion + जमा arithmetic; story falls through | PASS after fix |
| J14 everyday | EMI exact (8884.88), split 100/3 balances sum ~0, password length, reversed dates answered plainly, contrast 21:1 | PASS |
| J15 no-AI office | Quick-note + prompt + project create/list; search answers plainly | PASS |
| J16 chat | Create → append exchange → detail shows it → archive PUT → unarchive → listed | PASS (probe-side fix, see notes) |
| J17 settings/profile | Profile plain; data-export real bytes, password absent | PASS |
| J18 QR states | LAN-off plain 403; bogus claim generic 404, secret not echoed; devices list | PASS (VM state) |
| J19/J22 logs | No Traceback in either leg | PASS |
| J20 restart | Agent/note/project/workflow/chat survive | PASS |
| J21 REAL mini model | qwen2.5:0.5b reply streams in UI, Thinking present/expands, no errors | PASS |

## Defects found and FIXED

All in `mainfiles/backend/instant_commands.py` — the FIX17
honest-remaining Hindi instant forms, confirmed live by J12/J13
(`handled: False` for every one):

1. **Hindi fraction amounts fell through** (J12): `dedh sau`
   (150), `dhai sau` (250), `sadhe teen sau` (350), `sava sau`
   (125), `paune do sau` (175), `dedh hazaar`, and compounds
   like `dedh sau jod pachas`, `dedh sau ka aadha` now answer
   instantly through the exact calculator. Malformed compounds
   and look-alikes (`dedh sau ki kahani sunao`) still fall
   through. Pin: `test_hindi_fraction_amounts_instant`.
2. **Hindi average + percent change fell through** (J12):
   `das aur bees ka ausat`, `10 aur 20 ka ausat kitna hai`,
   `200 par 10 percent vriddhi` (220) / `kami` (180) now
   answer instantly; `ausat aadmi ki kahani` falls through.
   Pin: `test_hindi_ausat_and_percent_change_instant`.
3. **Devanagari conversion + digits + जमा fell through**
   (J13): `५ किलोमीटर कितने मील होते हैं`,
   `5 किलोमीटर को मील में बदलो`, `दो सौ जमा पचास` now answer
   instantly (Devanagari digits normalised for matching only;
   known units only — unknown Devanagari units fall through
   rather than hijacking chat). Pin:
   `test_devanagari_digits_convert_and_jama_instant`.

Instant help text updated to name the new forms.

Probe-side notes (not product defects): chat archive is
`PUT /chats/{id}/archive {"archived": bool}` and messages come
from `GET /chats/{id}` (there is no `GET .../messages` list);
first probe run used POST/`/messages` and got plain 404s —
product behaviour was correct and plain. `/api/search` is web
search (answered plainly with results), not local search.
Undo journal was empty for REST-created work (journal covers
agent/instant actions); list + bogus-undo states verified plain.
QR pairing start refuses plainly 403 with LAN off in this VM;
full approve/deny lifecycle not exercisable here (owner phone
proof stands, 2026-12-16).

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- Hindi instant grammar is still strict whole-message shapes:
  mixed forms (e.g. `dedh sau aur pachas ka ausat` works via
  the ausat parser, but free-form Hindi questions), Hindi
  percent-of with fraction base beyond the ka-form, and
  Devanagari units outside the known list still fall through
  to the model.
- Image/audio generation with a real engine, live providers,
  real mailbox, and the full QR lifecycle were not exercised
  (no-engine honesty verified instead). Warm mini-model reply
  took ~24s of "Writing…" in this VM (0.5b, shared CPU).
- No push made, no merge; his laptop/phone retest after a push
  he instructs is the real proof.
