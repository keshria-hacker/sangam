# FIX17-E2E — customer E2E round 17

Round 17 worker. Phases stopped, no new features, no push/ZIP.
Base `4538e10e`. Branch `fix17-e2e`, worktree
`~/workspace/sangam-fix17-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Assigned journeys: welcome→account→login→chat
streaming/Thinking→agent creates→documents/automation/media→
voice/telling/undo→mobile QR states→settings→no-AI office, real
mini local model if available.

Probe: `tests/e2e/probe_fix17_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama in `~/workspace/local-models`, served on
127.0.0.1:11499 for the probe). Runs: first 13/23, final
**23/23 checks passed** (exit 0). Regression pins
`tests/test_fix17_e2e.py` (5) + neighbours `test_fix16_e2e` +
`test_fix15_e2e` + `test_fix14_e2e` + `test_fix13_e2e`:
**16 passed** isolated (`/dev/shm/sangam-fix17-e2e`).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS |
| J02 welcome→account+draft | Namaste welcome → create account → composer; typed draft survives reload (boot/auth takes seconds in this VM; probe polls) | PASS |
| J03 mobile | 390px login → composer visible, no horizontal overflow, no page errors | PASS |
| J04 chat lifecycle | Create → rename → export JSON → listed | PASS |
| J05 memory | Create → listed | PASS |
| J06 single-owner | Second registration refused plainly 403; unauthenticated chat/memory 401, no leak | PASS |
| J07 forgot/logout | Loopback owner token inline (FIX5-SEC design), nonexistent vague/no token; logout kills token (401 after) | PASS |
| J08/J08b file | No-AI upload → listed → preview/download real bytes → delete | PASS |
| J09 diagram | Mermaid import → SVG + PNG export; junk imports nothing, plain errors | PASS |
| J10 life | Calendar event + ICS contains it; goal + task create/list | PASS |
| J11 automation | Create paused (never auto-activated) → run now → run recorded | PASS |
| J12 backup | Run → listed → verify plain (DB integrity + hashes) | PASS |
| J13 everyday instant | Triple/quarter/average/sum/word-percent/percent-increase; look-alikes fall through | PASS after fix |
| J14 Hindi instant | Compound numbers (do sau pachas=250), aadha/dugna/vargmool, ka-percent; story falls through | PASS after fix |
| J15 tomorrow/convert | Tomorrow date/day EN+Hindi; Hindi unit conversion; story falls through | PASS after fix |
| J16 telling | Instant reminder saved; telling + what-needs-me plain | PASS |
| J17 QR states | LAN-off plain 403; bogus claim generic 404, secret not echoed; devices list | PASS (VM state) |
| J18 settings | Round-trip; invalid theme plain 422, stored value unchanged | PASS |
| J19/J22 logs | No Traceback in either leg | PASS |
| J20 restart | Chat/memory/task/goal/automation + settings survive | PASS |
| J21 REAL mini model | qwen2.5:0.5b reply streams in UI, Thinking present/expands, no errors (warm reply ~9s in this VM) | PASS after fix |

## Defects found and FIXED

1. **Everyday instant forms fell through to the model**
   (`mainfiles/backend/instant_commands.py`, J13): `triple of 21`,
   `quarter of 100`, `average of 10, 20 and 30`, `sum of …`,
   word-number percent (`fifteen percent of 200`,
   `15% of two hundred`) and percent change
   (`10 percent increase on 200`) now answer instantly through the
   exact calculator. Look-alikes still fall through.
   Pin: `test_triple_quarter_average_sum_word_percent_instant`.
2. **Hindi compound numbers + aadha/dugna/vargmool fell through**
   (J14): the Hindi table was single-token, so
   `do sau pachas jod pachas` (250+50), `ek hazaar jod do sau`,
   `50 ka aadha`, `50 ka dugna`, `144 ka vargmool`,
   `200 ka 10 percent`, `das percent of 200` got no answer for a
   no-model Hindi voice user. Compound phrase parser
   ([unit scale]+ remainder, descending scales, malformed refused)
   + ka-forms added. Pin:
   `test_hindi_compound_numbers_aadha_dugna_vargmool_instant`.
3. **Tomorrow + Hindi conversion fell through** (J15):
   `what is the date tomorrow` / `what day is tomorrow` /
   `kal ki tareekh kya hai` / `kal kaun sa din hai` and
   `5 kilometre ko mile mein badlo` /
   `paanch kilometre kitne mile hote hain` now answer instantly.
   Pin: `test_tomorrow_and_hindi_convert_instant`.
4. **Send before history-ready was silent** (J21, real-model leg:
   no chat POST, draft sat in the box, no word to the customer —
   `mainfiles/frontend/js/features/chat/chat.js`): clicking Send
   while chats still load now toasts plainly "Still loading your
   chats — your message is kept in the box". Draft never lost.
   Pin: `test_send_before_history_ready_is_not_silent`.
5. **Draft-restore ordering guard** (J02,
   `draft_recovery.js` + `chat.js`): chat init now also pulls the
   saved-draft snapshot via `readRecoverableDrafts()` after adding
   its listener, so a re-init after the restore dispatch cannot
   miss the typed draft. (In the probe VM the draft did return;
   boot/auth simply takes seconds — the probe polls.)
   Pin: `test_draft_restore_not_lost_to_reload_race`.

Instant help text updated to name the new forms.

Probe-side notes (not product defects): Sangam is single-owner —
second registration is refused plainly by design, so isolation is
proved as unauthenticated-401 + no leak; forgot-password shows the
token only to the trusted-loopback owner (FIX5-SEC), nonexistent
usernames stay vague; QR pairing start refuses plainly 403 with
LAN off in this VM, full approve/deny lifecycle not exercisable
here (owner phone proof stands, 2026-12-16); tasks are created
under a goal (`POST /goals/{id}/tasks`), there is no bare
`POST /tasks`.

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked.
- Hindi instant grammar is still strict whole-message shapes:
  compound Hindi beyond [unit scale]+remainder (e.g. fractions
  like `dedh sau`), Hindi average/percent-change, and Devanagari
  unit-conversion asks still fall through to the model.
- Boot/auth on reload takes seconds in this VM before the draft
  returns to the composer; on the owner's laptop this may differ —
  not claimed fixed/perfect. Warm mini-model reply was ~9s here
  (0.5b on shared CPU); cold load longer.
- Image/audio generation with a real engine, live providers,
  real mailbox, and the full QR lifecycle were not exercised.
  No push made, no merge; his laptop/phone retest after a push he
  instructs is the real proof.
