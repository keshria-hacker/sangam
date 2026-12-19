# FIX43-E — customer E2E every-feature audit

Phases stopped, no new features, no push/ZIP. Base `9b60a6e9`.
Branch `fix43-e`, worktree `~/workspace/sangam-fix43-e`.
Owner: chat + research working, analyze/other features not
working, code not proper, length limit stops, suggestions
confusing.

Probe: `tests/e2e/probe_fix43_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499, started from
`~/workspace/local-models`). K01–K21: welcome -> create
account -> draft survives reload -> analyze answered in
composer (no model) -> wrong-password plain -> instant floor
-> document office exports -> automation draft-first OFF
(AI draft saves/activates nothing, honest 409) -> email draft
never sends -> agent create/delete/undo restore -> telling
-> settings persist + invalid plain -> single-owner isolation
(2nd register 403 plain, bogus token 401, no list leak) +
wrong-shape inputs plain 422 + sheet csv/xlsx export ->
mobile 390 -> restart/old data -> real mini model streaming
+ Thinking + follow-up + history -> every chat mode
(chat/fast/think/heavy/analyze/research) -> code run
valid/class/syntax/runtime/js -> suggestion chip click ->
length-limit truncated -> no-model analyze honest + instant
still answers.

Run 1 (pre-fix) **16/21**: K02/K04/K20 analyze forms fell
through (below), K21 probe wrongly expected a second account
(single-owner by design — registration closes after the first
account; probe corrected to the real isolation story), K18
chip leg dropped under shared-model contention. Run 2
**19/21** (K02/K04/K20 fixed; K21 still old probe; K18 chip
again dropped — "could not reach a model", draft kept +
Retry shown, correct behaviour, chip click itself unproven).
Run 3 **20/21**: everything PASS except K18 chip
(dropped a third time under contention).

## Defects fixed (4 groups, all instant no-model floor)

Customer phrasings that fell through to a tiny/no model
(invented arithmetic or "connect a model first") although
the answer is deterministic:

1. **Analyze forms.** "analyze the numbers 4 8 15 16 23 42",
   "analyze my expenses ...", "data analysis [of] 100 200
   300", and a topic word before labelled pairs ("analyze
   expenses rent 10000 food 5000 travel 2000", "analyze
   report jan 100 feb 150") now answer instantly with the
   shown calculation, labels kept. Look-alikes ("analyze my
   life story", "analyze expenses in my family story") still
   fall through. Frontend candidate mirror updated — the
   composer now answers these with no model connected (K02).
2. **Extreme synonyms + numeric compare.** "highest/
   maximum/minimum of ...", "lowest number of ...",
   "compare 100 and 200", "which is bigger/smaller 100 or
   200" (largest/smallest already worked). Prose compare
   ("compare india and china essay") still falls through.
3. **Split bill "for N".** "split bill 1200 for 3 [people]"
   (only "among" worked).
4. **Interest/table/pythagoras/growth spellings.** Interest
   with bare years ("compound interest 10000 at 10 percent
   2 years"), "multiplication table 9" (no "of"), bare
   "pythagoras 3 4" / "hypotenuse 3 4", "growth from 100 to
   150 percent". All strict whole-message grammar;
   look-alikes fall through.

## Verified working (no fix needed)

Welcome/account/login, draft survival, document docx/pdf/md
+ sheet csv/xlsx real bytes, automation draft-first OFF,
email draft never auto-sends (send needs confirm; no account
honest), agent create/delete/undo, telling, settings
persist, wrong shapes 422 plain (chat/instant/artifact/
workflow/agent/draft/settings/code-run), mobile 390 no
overflow/errors, restart/old data, real 0.5b streaming +
Thinking toggle (run 1) + follow-up + history, all six chat
modes stream, code Run valid + class-based Snake + plain
syntax/runtime errors + js honest 422, length-limit reply
marked truncated (Continue can offer), no-model analyze
honest plain.

## Tests

Regression pins `tests/test_fix43_e2e.py` (5); one fix40
candidate pin updated to the widened split-bill form.
Isolated scratch `/dev/shm/sangam-fix43e`: fix43 + fix40-e2e
+ fix41-e2e + fix42-b + p48-wake **66 passed**. JS
`node --check` clean.

## Honest remaining

- Suggestion chip click (K18) unproven in this round: the
  long ask itself dropped twice under parallel workers
  sharing the 0.5b model ("could not reach a model", draft
  kept, Retry offered — behaviour correct, chip not reached).
  Seam re-run with a quiet model should close it.
- 0.5b answer quality is 0.5b-class: follow-up "which city"
  answered "Kolkata" for Pune in runs 1–2. Streaming/modes/
  truncation verified; quality not claimed.
- Thinking toggle found+clicked run 1, not found run 2
  (check does not gate on it); owner retest is the proof.
- Media engines, live providers, LAN QR pairing with a real
  phone unexercised here. No zero-defect claim; owner's
  laptop/phone retest is the real proof.
