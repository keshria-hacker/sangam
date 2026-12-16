# P38-AUTO-AGENT — fit/distribution/code-graph/image-prompt/knowledge single-call exactly-once + budget gate (Phase 38)

Branch `p38-auto`, base `b960da7f` (Phase 37 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims`),
no new routes/tools/step types/settings, **no Alembic
migration**; one new backend module (`single_call_once.py`, the
shared claim helper instead of a sixth copy of the learn block)
and one new test file. Email still has NO agent send tool
(pinned in the new suite); nothing here auto-activates or
auto-applies anything. This closes the P37 leftover: the
fit/distribution/code-graph explain/image-prompt/knowledge
single-call siblings. Learn (P37), eval (P36), compare (P35),
debate/council (P34) and streaming/crew (P33) were verified, not
repeated.

Failing-first: `tests/test_p38_auto_agent.py` (12 tests;
11 failed / 1 passed pre-fix — the email-guard pin).

## Findings fixed

- **One shared exactly-once helper.** `backend/single_call_once.py`:
  reserve the worst case against the global budget **before**
  claiming the intent (a budget refusal, incl. a hand-edited
  corrupt cap row, burns no intent; pinned), the twin that loses
  the claim settles its own reservation at zero and replays the
  winner's stored result with `deduplicated: true` and plain
  words, a still-running twin answers a plain 409, a recorded
  failure a scrubbed 502 with "not run again" words, an
  undecidable claim fails closed (503, nothing starts). Reserved
  internal key prefixes refused (422). Pre-effect refusals burn
  no intent. Stored results are secret-scrubbed before chunking
  and gzip-packed when that is what fits the run record's 50k
  steps cap (tour/batch/eval results are larger than a lesson);
  a result too large even packed replays as the caller's summary
  with the truncation stated. Usage is unreported by these
  completers, so reservations settle at zero (compare/eval/learn
  precedent) — the gate bounds the start. Generic run titles:
  the user's words never ride into the record.
- **Fit.** Benchmark (1 call) and batch-inference (up to 50,
  reserves all valid rows) reserve + claim (`fit-benchmark`,
  `fit-batch`); remote refusal and no-model refuse pre-claim.
  Subscription-CLI ask spends subscription quota, not the API
  budget, so it claims without a reservation (confirm refusal
  burns no intent). Model/prompt/max-tokens bounded at the door.
  The stored benchmark prompt is secret-scrubbed (list cannot
  ride a leak back out, pinned); batch outputs are scrubbed
  before the JSONL is built, per-row errors redacted.
- **Distribution.** Eval-loop run (cases × models, ≤50) reserves
  all legs + claims (`distribution-eval-run-<dataset>`); replies
  scored raw then stored secret-scrubbed with their checks
  (score-offline precedent), leg errors redacted. Public embed
  chat reserves worst case against the owner's global budget and
  claims per widget; the already-atomic daily-cap reservation
  rides the claim guard, so a capped message burns no intent and
  a replay counts no cap (pinned: cap counts once, corrupt
  global cap fails closed with CORS/plain detail preserved).
  The embed widget script sends one intent key per message, kept
  while the outcome is unknown.
- **Code-graph explain.** Explain-change itself is deterministic
  (no spend): bounded (diff ≤200k, root ≤500), deliberately
  never claimed — a replayed explanation of a changed graph
  would be stale truth. The actual explain spend was beside it:
  tour notes (up to 10 calls + a saved Library document) and
  domain labels (one call on a GET) had no key/reservation.
  Both now reserve worst case (tour: one call per 12 stops,
  capped 120) before claiming; no-model/no-notes tours still
  claim so a retry cannot duplicate the tour document (pinned:
  one document). Notes/labels are scrubbed before storage or
  return. The deterministic domain view is never claimed.
- **Image-prompt.** Engine edit is model spend: engine/method
  pre-check refuses pre-claim (configuring an engine and
  retrying runs), then reserves on the token axis (engine price
  unknown, never invented) and claims; a replay returns the
  original attachment, no duplicate (pinned, engine spent once).
  The prompt is scrubbed before the op so the recipe sidecar
  cannot persist a labelled secret. Describe and caption (one
  vision call each) reserve + claim; caption with no model
  stays the unclaimed awaiting slot. Describe errors redacted.
  `token_source`/`token_source_note` joined the scrubber's
  exact-key allowlist (benchmark provenance, not credentials —
  a neighbour caught the redaction).
- **Knowledge.** Grounded-answer reserves + claims; weak-evidence
  abstention and no-model refuse pre-spend and burn no intent
  (pinned). The LLM grade reserves + claims and degrades to the
  deterministic grade on budget/claim refusal instead of
  breaking retrieval (corrupt cap pinned: no spend). Extract-save
  claims the intent so concurrent saves of one page fetch+store
  once (4-way concurrent pinned: one file; the old
  check-then-insert dedupe raced); a blocked page is a
  pre-effect refusal. Answers/errors secret-scrubbed/redacted.
- **Frontend intent keys.** Fit benchmark + cookbook serve,
  distribution eval run, knowledge tour + extract-save and image
  image-prompt/describe ride per-module intent helpers (learn.js
  precedent): one key per intent scoped to the exact form
  content, kept only while the outcome is unknown, rotated after
  a definitive answer; a deduplicated answer shows the plain
  "not run again" detail.

## Evidence

- New file: 12 passed. Pre-fix: 11 failed / 1 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/s38auto`):
  new + batch7 fit + P3-19 advisor + P7-14 distribution +
  P3-62 graph teaching + P8 media + batch7 images + P3-27
  pixel-RAG + P8 misc depth + P37 auto agent **166 passed**
  (two neighbour regressions found and fixed on the way:
  `token_source` redaction, engine patch seam).
- Ruff: new test + helper clean; touched backend delta vs base
  is TID252 relative imports (the files' existing style) only.
  Frontend files parse (`node --check`).

## Honest leftovers

- Usage is unreported on these paths, so reservations settle at
  zero: the budget gate bounds starts, but this spend does not
  accumulate into the global ledger (same as compare/eval/learn).
- Remaining no-key/no-reservation siblings by audit (not
  re-opened here): gateway/chat-stream paths (their own shapes,
  recorded P37), fit ollama pull/copy/create + HF download
  (active-pull already dedupes; copy/create/download are
  duplicate-effect paths of a different shape), image
  vary/inpaint/outpaint/remove-background ops (engine/local
  siblings of image-prompt — the next exactly-once sibling),
  knowledge ingest-url/crawl/reindex (job-shaped, dedupe
  exists), distribution publish/republish/package import
  (duplicate-row paths, no model spend).
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32/P35/P36/P37). Reconciling interrupted runs on restart
  rides the same recorded item.
- Embed replay is keyed to the widget owner: a visitor who
  reuses their own intent key replays their own reply; keys are
  client-minted UUIDs, and the daily cap/rate limit still bound
  abuse. A replay after the widget is revoked answers 403 (gate
  first), never the stored reply.
- Live legs unexercised (no keys/devices): a real provider
  benchmark/embed/grounded replay after a lost response, a real
  image engine edit, Windows laptop behaviour, real-phone/laptop
  retest still Abhishek's.
- Carried: cross-proposal snapshot version numbering not
  serialised (P36); event-trigger/scheduler cap refusals retry
  next poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent (P28);
  account budget estimate-then-record by recorded decision
  (P31); learn `_complete` user_id threading (P37).
