# FIX48-E — customer E2E journeys re-run + extended

Phases stopped, no new features, no push/ZIP. Base `aad45942`.
Branch `fix48-e`, worktree `~/workspace/sangam-fix48-e`.

Probe: `tests/e2e/probe_fix48_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499, browser session
token reused for API legs — no API login superseding the UI
session). K01–K27 (FIX47 K01–K24 + new K25/K26/K27).
One full run on the shared box (load ~9, parallel agents on
the same ollama): **26/27 PASS**. Only K14 failed, on a probe
gate bug (below); the journey itself completed.

## Journey table (full run)

| Check | Journey | Result |
|---|---|---|
| K01 | cold start healthy | PASS (12.1 s) |
| K02 | welcome→create, draft survives reload, analyze in composer, transparent output | PASS (`rgba(0,0,0,0)` ×2) |
| K03 | wrong password plain, correct login | PASS |
| K04 | instant floor forms, look-alikes fall | PASS |
| K05 | document docx/pdf/md exports, bogus plain | PASS |
| K06 | automation draft-first OFF | PASS |
| K07 | email draft never auto-sends | PASS |
| K08 | agent create/delete/undo | PASS |
| K09 | telling readable | PASS |
| K10 | settings persist, invalid plain | PASS |
| K21 | single-owner isolation, wrong shapes, sheet export | PASS |
| K11 | mobile 390 marks% + analyze, no overflow | PASS |
| K26 | **NEW** instant rate limit: plain wait wording, draft kept, no connect-model mislead | PASS (toast "Too many quick commands… Wait about 60 seconds… Your words are kept.") |
| K25 | **NEW** customization: Design your Sangam Ink evening preset applies + persists reload | PASS (aria-pressed true before and after reload) |
| K12 | no-model log: no Traceback | PASS |
| K13 | restart/old data survives | PASS |
| K14 | REAL model: noted, Thinking expands, follow-up, history, transparent | FAIL gate only (below); journey completed, Thinking 3 real steps, transparent ×2, history restored; 0.5b answered "Kolkata" for Pune — model quality, recorded |
| K27 | **NEW** reload restores active chat without history click | PASS (FIX47 intermittent not reproduced) |
| K16 | every mode chat/fast/think/heavy/analyze/research stream | PASS |
| K17 | code run valid/class/syntax/runtime/js-422 | PASS |
| K22 | long ask direct API | PASS (200, 24.5 KB, 78 s shared box) |
| K19 | length-limit truncated flag | PASS |
| K20 | no-model analyze honest, instant answers | PASS |
| K24 | UI research + analyze modes via Mode popover | PASS |
| K18 | suggestion chip click sends chip text | PASS (chip "Tell me more about Climate") |
| K23 | snake-game code ask in UI + Continue | PASS (pygame code present; Continue not offered — reply complete/auto-continued, honest) |
| K15 | real-model leg log: no Traceback | PASS |

## K14 fail: probe gate, not product

The follow-up took over a minute on the shared tiny model, so
the waiting banner "Over a minute with no reply yet…" was in
the transcript tail, and the probe's failure gate
(`"no reply" not in city_tail`) false-failed a completed
journey. Probe now strips that banner before the gate. The
gate fix is **not** re-proved by a second full run (one run
≈25 min on this shared box); the run log itself shows every
K14 sub-behaviour working except the 0.5b's wrong city.

## Defect fixed

**Instant rate-limit misled the customer** (FIX47 honest
remaining, reproduced as K26): after ~60 instant asks in a
minute the instant-command door 429s; `tryInstantCommand`
returned null, so the composer fell through — a no-model user
was told "Connect a model first" for an ask that needs no
model, and with a model connected the ask went to the model
(a note/reminder could be re-done by it). Fix, scoped:

- `instant_commands.js`: 429 returns `{rateLimited, retryAfterSeconds}`
  distinctly; idempotency key kept for the retry.
- `chat.js`: plain toast "Too many quick commands — Sangam is
  catching its breath. Wait about N seconds, then send again.
  Your words are kept." Draft kept, nothing sent anywhere.
- `ratelimit.py`: 429 now carries `Retry-After` (from
  `X-RateLimit-Reset`); `main.py` CORS exposes `Retry-After`
  + `X-RateLimit-Reset` cross-origin so the wait is real.

The 60/min/IP instant window itself is unchanged (security
tradeoff, not this agent's call to loosen).

## Tests

Regression pins `tests/test_fix48_e.py` (5). Isolated scratch
`/dev/shm/s48e`: fix48 + fix47-e + fix46-e2e + fix33-chatui +
ratelimit-redis **29 passed**. JS `node --check` clean.

## Honest remaining

- **Continue button UI click** still not exercised: K23 snake
  reply completed without offering manual Continue again.
  Length truncation proven (K19); Continue offering is
  code-verified (FIX45-A/46-A). Owner retest is proof.
- **K14 gate fix not re-run live** (above); 0.5b city recall
  wrong this run ("Kolkata") — tiny-model quality, journey
  completed. Bigger model on owner's laptop is the proof.
- **Provider circuit breaker cascades** (FIX47): not hit this
  run, not claimed fixed.
- Reload-restore intermittent (FIX47): K27 PASS this run;
  one pass does not prove it gone.
- Media engines, live providers, LAN QR pairing with a real
  phone unexercised. No zero-defect claim; owner's
  laptop/phone retest is the real proof.
