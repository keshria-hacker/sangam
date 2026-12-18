# FIX14-E2E — customer E2E round 14

Round 14 worker. Phases stopped, no new features, no push/ZIP.
Base `0fc7bf11` (fix round 13 final). Branch `fix14-e2e`,
worktree `~/workspace/sangam-fix14-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points, welcome → account → login → chat → everything inside) +
`docs/planning/requirements/REQ-A…REQ-L`; 733 traceability rows
(729 Implemented / 4 Partial / 0 Not — SG-0095, SG-0184, SG-0189,
SG-0676 stay Partial honestly). This round re-walks the full
customer chain end to end: welcome → create account in UI →
login wrong/right/logout/relogin → no-model chat honesty →
office no-AI (slides pptx, doc pdf, CSV sheet import) → settings
→ voice instant spoken sums + telling → mobile QR states →
mobile 390 → restart + old-DB upgrade → mock streaming/Thinking
→ agent creates document/automation from prompt, image/audio
with no engine, undo → real mini model.

Probe: `tests/e2e/probe_fix14_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider Jarvis leg, real local mini
model `qwen2.5:0.5b` (Ollama `~/workspace/local-models`, port
11499, started for this round). Final run **23/23 checks passed**
(exit 0; first run 21/23, second 22/23 — failures analysed
below, three real defects). Regression pins
`tests/test_fix14_e2e.py` (4) + neighbours `test_fix13_e2e` +
`test_fix12_e2e` + `test_fix11_e2e`: **11 passed** isolated
(`/dev/shm/sangam-fix14-e2e`); instant/spoken/language subset
across fix10/11/13 chat: **11 passed**, 24 deselected.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| I01 cold start | Healthy, no Traceback | PASS |
| I02 welcome→account | Namaste welcome → create account in UI → composer, no page errors | PASS |
| I03 login | Wrong password plain 401; right password in; me answers | PASS |
| I04 no-model chat | Plain-words answer, no raw error; ₹ prompt kept in history | PASS |
| I05 office no-AI | Slides export real pptx (marker inside), doc exports real pdf, CSV sheet imports with content | PASS |
| I06 settings | Language hi saves + reads back (unknown keys dropped plainly by migration) | PASS |
| I07 spoken sums | `a thousand plus a hundred`, `a lakh plus a thousand`, `five point five plus one` (= 6.5, not 13/2), `zero point five times twenty`, `minus five plus three`, point-percent answered instantly; ordinary speech falls through | PASS after fix |
| I08 telling/voice | Collect/list plain; `what needs me today` answered instantly | PASS after fix |
| I09 mobile QR states | LAN-off start plain 403; list/devices answer; bogus approve/deny/request/claim plain 404, never 500 | PASS |
| I10 mobile 390 | Login → composer visible, no overflow/page errors | PASS |
| I11 logout/relogin | Logout ends session (me 401), relogin restores | PASS |
| I13 restart + old-DB | Dropped `undo_journal` + `telling_events` + `chats.locked` heal on restart; account, saved language hi, doc, chat intact; undo answers | PASS after fix |
| I14 streaming/Thinking | Mock reply streams; Thinking expands with real steps | PASS |
| I15/I16 agent creates | Document + automation (PAUSED) from prompt; image/audio with no engine made no fake artifact | PASS |
| I17 undo/telling | Undo removes agent doc; telling answers after agent work | PASS |
| I19 mini model | Real `qwen2.5:0.5b` reply through Sangam stream (43–73 s here, VM contention — not a laptop number) | PASS |
| I12/I18/I20 logs | No Traceback in any leg | PASS |

## Defects found and FIXED

1. **Saved account language reset on every fresh-device login**
   (I13): `submitAuthForm` unconditionally carried the welcome
   language into the account — and the welcome default (navigator
   language) is persisted to localStorage on first paint, so a
   returning user who saved Hindi in Settings got `hi → en` on
   sign-in from a new browser/device, surviving restart. Repro
   isolated it: API relogin kept hi, mobile UI login kept hi in
   that run, desktop UI login reset it (the pre-load settings
   edit wins the server merge and flushes). Fix (`auth.js`): only
   a NEW account inherits the welcome language choice (E1-S3);
   the saved account language is the source of truth for
   returning users, changed in Settings. Pin:
   `test_welcome_language_carried_only_on_register`. (FIX13 H04
   passed this shape once — the flush is timing-dependent, which
   is why it survived; the unconditional carry was the defect.)
2. **Spoken sums with a-scale / point-decimal / leading minus
   fell through to the model** (I07): `calculate a thousand plus
   a hundred` has no ones/tens word so the word-number guard
   rejected it whole; `five point five plus one` and `minus five
   plus three` were equally unhandled — a no-model/voice user
   got no answer. Fix (`instant_commands.py`
   `_normalise_word_numbers`): a/an+scale counts as a number,
   `point` + single-digit words forms a decimal, a leading
   `minus` negates the first number. Malformed phrases (`five
   point ten`, `five point the budget`, `a thousand rupees…`)
   and ordinary chat still fall through. Pin:
   `test_spoken_a_scale_point_decimal_leading_minus_instant`.
3. **Instant answer read as a fraction** (I07): `5.5 + 1 = 13/2`
   is exact but wrong read aloud. Fix (`_spoken_result`):
   terminating decimals speak as decimals (6.5); repeating ones
   keep the exact fraction beside a plain approximation
   (`3.3333 (exactly 10/3)`). The calculator tool's exact result
   is unchanged. Pin:
   `test_spoken_result_reads_as_decimal_not_fraction`.
4. **`what needs me today` fell through to the model** (I08):
   time-word and briefing forms (`what needs me today/now`,
   `morning briefing`, `what is due today`) now answer instantly
   like `what needs me`; unrelated questions still fall through.
   Pin: `test_what_needs_me_today_instant`.

Probe-side notes (not product defects): settings PUT drops
unknown keys via migration and says so (`dropped_keys`); the
mock provider does not offer `generate_image` with no engine
configured, so I15's image leg proves no fake artifact rather
than a refusal message — generation honesty with a real model
still rests on the plain-refusal paths verified in earlier
rounds. `speak_text` ran with no TTS engine and answered in the
UI without errors.

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked. Hindi word-number sums
  still not parsed — English word numbers only.
- Full QR claim-cookie lifecycle still not exercisable in this
  VM (virtual adapters only; owner phone proof 2026-12-16
  stands). I09 proves the states/refusals around it.
- Mini-model timing here is VM contention, not evidence about
  the owner's laptop; his retest after a push he instructs is
  the real proof. No push made, no merge.
