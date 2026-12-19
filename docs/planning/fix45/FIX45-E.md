# FIX45-E — customer E2E every-feature audit

Phases stopped, no new features, no push/ZIP. Base `00b29692`.
Branch `fix45-e`, worktree `~/workspace/sangam-fix45-e`.
Owner round-40 retest: chat + research working, replies stop
at length limit, suggestions/thinking confuse, analyze and
other features not working, code not proper; output must be
transparent — no white box, no black box.

Probe: `tests/e2e/probe_fix45_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499, started from
`~/workspace/local-models/`). K01–K21: welcome -> create
account -> draft survives reload -> analyze comma-list in
composer (no model) + **transparent output measured**
(assistant `.msg.assistant` and `.msg-body` computed
background both `rgba(0, 0, 0, 0)`) -> wrong-password plain
-> instant floor FIX45 forms -> document office exports ->
automation draft-first OFF (AI draft saves/activates
nothing, honest 409) -> email draft never sends (send needs
confirm, 422) -> agent create/delete/undo restore ->
telling -> settings persist + invalid plain -> single-owner
isolation (2nd register 403 plain, bogus token 401, no list
leak) + wrong-shape inputs plain 422 + sheet csv/xlsx
export -> mobile 390 (percentage-of + analyze, overflow 0)
-> restart/old data -> real mini model streaming + Thinking
+ follow-up + history -> every chat mode
(chat/fast/think/heavy/analyze/research) -> code run
valid/class-Snake/syntax/runtime/js -> suggestion chip
click -> length-limit truncated (Continue can offer) ->
no-model analyze honest + instant answers.

Run 1 (shared box, load ~13): **17/17 recorded PASS**, then
the 1500 s probe timeout hit inside K18 — K18–K20/K15 not
reached. Run 2 (quiet, load <1): **20/21** — everything
PASS except K18 again (below). K14 Thinking toggle clicked
run 1, not found run 2 (check does not gate on it); the
0.5b follow-up answered "Kolkata" for "Pune" run 1 — tiny-
model quality, journey completed and history survived.

## Defects fixed (6 groups, all instant no-model floor)

Customer phrasings that fell through to a tiny/no model
although deterministic:

1. **Percentage forms.** "percentage of 450 out of 600",
   "450 marks out of 600 percentage", "my percentage
   450/600", "how many percent is 450 of 600" (75%).
2. **Profit/loss bought-sold.** "profit on 1000 sold for
   1200", "loss on 1000 sold for 800", "bought for 1000
   sold for 1200", "…and sold for 800 loss".
3. **Bare EMI + attendance fraction.** "emi 500000 8.5%
   5 years" (no at/for), "attendance 80/100".
4. **Age/letters.** "age calculator 2000-01-01" (frontend
   candidate existed, backend declined — fell to model),
   "count letters hello".
5. **BMI/salary calculators.** "bmi calculator 70 175"
   (bare second number >3 reads as cm; "70 1.75" as m),
   "monthly salary from 600000 yearly", "yearly salary
   from 50000 monthly".
6. **Dice/into.** "dice roll" / "roll the dice",
   "10 into 3" (Indian school multiplication).

Frontend candidate mirror updated for all. Look-alikes
("percentage in my story", "profit in business essay",
"dice roll game story", "attendance 80/100 essay",
"10 into the wild", …) still fall through to the model.

## Verified working (no fix needed)

Welcome/account/login, draft survival, **transparent
output (computed rgba(0,0,0,0) on message + body)**,
document docx/pdf/md + sheet csv/xlsx real bytes,
automation draft-first OFF, email draft never auto-sends,
agent create/delete/undo, telling, settings persist,
isolation + wrong shapes 422 plain, mobile 390 no
overflow/errors, restart/old data, real 0.5b streaming +
follow-up + history, all six chat modes stream, code Run
valid + class-based Snake + plain syntax/runtime errors +
js honest 422, length-limit reply marked truncated,
no-model analyze honest plain.

## Tests

Regression pins `tests/test_fix45_e2e.py` (6). Isolated
scratch `/dev/shm/sangam-fix45e`: fix45 + fix44-e2e +
fix43-e2e **17 passed**. JS `node --check` clean.

## Honest remaining

- **Suggestion chip click (K18) still unproven — now
  failed on a quiet box too**, so contention is not the
  whole story. The long ask itself drops: "No reply —
  qwen2.5:0.5b could not get an answer / Sangam could not
  reach a model", draft kept in the box + Retry offered
  (behaviour correct), chip never reached. Ollama's log
  shows **no `/api/chat` call at all during the ~10 min
  K18 window** (3 attempts + chip wait) while short asks
  before/after answer in seconds — the drop happens
  before the provider (frontend stream / backend
  pre-provider path, network_error category; 401 console
  errors seen). This is a real defect for the seam/chat
  owner to trace; not fixed here.
- Length Continue verified at stream level (truncated
  flag, K19); the Continue button click in UI not
  exercised here (needs a UI truncation, not forced).
- Thinking toggle found+clicked run 1, not found run 2;
  owner retest is the proof. 0.5b follow-up quality is
  0.5b-class ("Kolkata" for "Pune" run 1).
- Media engines, live providers, LAN QR pairing with a
  real phone unexercised here. No zero-defect claim;
  owner's laptop/phone retest is the real proof.
