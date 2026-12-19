# FIX47-E — customer E2E journeys re-run

Phases stopped, no new features, no push/ZIP. Base `f9cb3a04`.
Branch `fix47-e`, worktree `~/workspace/sangam-fix47-e`.
Owner round-40 retest: chat + research working, replies stop
at length limit, suggestions/thinking confuse, analyze and
other features not working, code not proper; output must be
transparent — no white box, no black box. Round 46 honest
fails: K18 chip, K02 draft, K14 Thinking.

Probe: `tests/e2e/probe_fix47_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). K01–K24.
Final full run (run 7, shared box, parallel agents on the
same ollama, two VM restarts killed runs 1/8 mid-leg):
**23/24 PASS**, only K23 snake UI failed — root-caused and
fixed below, then proved at API level and by targeted UI
probe (fresh chat, complete pygame snake code, 52 s,
no length stop, no Continue needed). Earlier runs: 17/24 and 20/24 with provider
circuit-breaker cascades after heavy UI asks; API legs now
run right after K14 while the breaker is fresh.

## Journey table (final full run)

| Check | Journey | Result |
|---|---|---|
| K01 | cold start healthy | PASS |
| K02 | welcome→create, draft survives reload, analyze in composer, transparent output | PASS (draft snapshot proven in localStorage before reload; computed `rgba(0,0,0,0)` ×2) |
| K03 | wrong password plain, correct login | PASS |
| K04 | instant floor FIX47+46 forms, look-alikes fall | PASS |
| K05 | document docx/pdf/md exports, bogus plain | PASS |
| K06 | automation draft-first OFF | PASS |
| K07 | email draft never auto-sends | PASS |
| K08 | agent create/delete/undo | PASS |
| K09 | telling readable | PASS |
| K10 | settings persist, invalid plain | PASS |
| K21 | single-owner isolation, wrong shapes, sheet export | PASS |
| K11 | mobile 390 marks% + analyze, no overflow | PASS (after 60 s instant rate-limit retry; first ask 429s after K04 barrage) |
| K12/K15 | no Traceback in logs | PASS |
| K13 | restart/old data survives | PASS |
| K14 | REAL model: noted, Thinking expands, follow-up, history, transparent | PASS (`.msg-thinking` 3 real steps, city correct, `rgba(0,0,0,0)` ×2 on real reply) |
| K16 | every mode chat/fast/think/heavy/analyze/research stream | PASS |
| K17 | code run valid/class/syntax/runtime/js-422 | PASS |
| K22 | K18 isolation: long ask direct API | PASS (200, 26 KB, 11 s, no error) |
| K19 | length-limit truncated flag | PASS |
| K20 | no-model analyze honest, instant answers | PASS |
| K24 | UI research + analyze modes via Mode popover | PASS (both answered; think/agent/council honestly aria-disabled on 0.5b) |
| K18 | suggestion chip click sends chip text | PASS (chip "Tell me more about Climate" clicked, sent, answered) |
| K23 | snake-game code ask in UI + Continue | FAIL in full run → fixed + proved separately (below) |

## Round-46 fails: what actually happened

- **K18 chip**: FIX46-A root cause (fresh API login
  supersedes the one signed-in browser) was fixed in
  product, but the round-46 *probe* still logged in fresh
  before the chip click. Probe now reuses the browser's own
  token (`sangam-access-token`) for API legs — long ask
  answers in UI, chip appears, click sends. Chip earning
  note: plain prose with no headings gets no chips by design
  (hidden beats irrelevant, FIX41); "Explain … ## Climate"
  also suppresses heading chips as already-told. A
  structured "Write about … ## Climate/## Food/## Travel"
  reply earns plain chips even when the tiny model's
  suggestion call yields <2 clean chips.
- **K02 draft**: PASS every run this round; save-side now
  proven (snapshot in localStorage before reload), so a
  future fail separates save from restore.
- **K14 Thinking**: round-46 gates were probe bugs (magic
  "done" word, guessed selectors). Real DOM
  `.msg-thinking` + steps + correct-city gate: PASS.
  One run the 0.5b answered "Kolkata" — model quality,
  journey completed; recorded, not hidden.

## Defects fixed

1. **Snake/code ask on tiny model died fresh-chat**
   (K23 root cause, owner "code not proper"): tool schemas +
   code guidance + 2048 reply reserve exceed the 8192 tiny
   context cap → `context_length` "conversation too long,
   start a new chat" in a brand-new chat. Proven:
   `allow_tools=True` stream errored in 20 s,
   `allow_tools=False` answered (99 KB stream). Fix:
   `tiny_local_plain_chat` now also skips the tool loop for
   code asks ≤600 chars on ≤2B models (explicit tool actions
   — search/open/save/file/send/… — keep tools; bigger
   models unchanged). After fix the same request answers
   (123 KB stream, 596 output tokens, no error).
2. **Instant floor next forms** (deterministic, fell through
   to tiny/no model): perimeter rectangle "5 by 4" (18),
   bare square area/perimeter, bare CGPA↔percentage
   ("8.5 cgpa percentage" 80.75, "80 percentage cgpa" 8.42),
   percent increase/decrease from X to Y (plain
   "20 percent increase" via `pct_change`), "born
   2000-06-15 age", "1200 divided by 4 people" (300).
   Frontend candidate mirror updated; look-alikes
   ("perimeter of rectangle story", "cgpa percentage in
   life", …) still fall through.

## Tests

Regression pins `tests/test_fix47_e.py` (7, incl. tiny
code-ask tool-skip + probe session-reuse pins). Isolated
scratch `/dev/shm/sangam-fix47e`: fix47 + fix46-e2e +
fix45-e2e + fix44-e2e + fix46-a-chat **32 passed**.
JS `node --check` clean.

## Honest remaining

- **Continue button UI click** still not exercised: snake
  reply after the fix completes/auto-continues without
  offering manual Continue in the targeted probe; length
  truncation itself is proven (K19) and Continue offering
  is code-verified (FIX45-A/46-A). Owner retest is proof.
- **Provider circuit breaker cascades**: after context/
  timeout failures on the shared tiny model, later legs got
  "Circuit breaker open … retry after ~20 s" plain errors
  (Retry offered, draft kept — behaviour correct), but
  retries inside the open window did not recover within
  the probe budget in runs 2/5/6. On the owner's laptop
  with one user this is far less likely; not claimed fixed.
- **Instant rate limit**: after ~40 instant asks, mobile
  instant asks 429 and the composer says "Connect a model
  first" instead of naming the rate limit — misleading
  wording, draft kept. Recorded for chat owner; not fixed
  here.
- Reload sometimes lands on new-chat instead of restoring
  the active chat (history click recovers it; K14 PASS with
  that path). Intermittent, not root-caused.
- Media engines, live providers, LAN QR pairing with a
  real phone unexercised. No zero-defect claim; owner's
  laptop/phone retest is the real proof.
