# P37-AUTO-AGENT — learn single-call family exactly-once + budget gate, PBL transitions conditional, score-offline sibling (Phase 37)

Branch `p37-auto`, base `4ca884ad` (Phase 36 COMPLETE).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims`),
no new routes/tools/step types/settings, **no Alembic
migration**. 1 frontend file touched. Email still has NO agent
send tool (pinned in the new suite); nothing here auto-activates
or auto-applies anything. This closes the P36 leftover: the learn
single-call family was the largest remaining no-key/no-reservation
family, with score-offline's duplicate-row retry beside it.
Foreground streaming / crew rerun (P33), debate/council (P34),
compare (P35) and eval (P36) were verified, not repeated.

Failing-first: `tests/test_p37_auto_agent.py` (11 tests;
9 failed / 2 passed pre-fix — the email-guard pin and the PBL
review race, which SQLite locking happened to serialise).

## Findings fixed

- **Learn spend family exactly once + budget gate.** Lesson,
  feedback, outline, quiz, slides, scenario, interactive
  (model path) and PBL create each spent a model call, and the
  roundtable up to 10 (3 classmates × 3 rounds + summary), with
  no client idempotency key and no global budget reservation —
  a double-click, a lost response, or a restored draft spent
  again, and a hard-stopped account could still spend via Learn.
  All now reserve the worst case (roundtable reserves all
  3×rounds+1 calls; output ceilings 1500/2000 as the routes set)
  against the global budget **before** claiming the intent
  (scopes `learn-lesson` … `learn-pbl-create`): a budget refusal
  (429, pinned, incl. a hand-edited corrupt cap row) burns no
  intent; the twin that loses the claim settles its own
  reservation at zero and replays the winner's stored result
  with `deduplicated: true` and plain words (4-way concurrent
  lesson pinned: one execution); a still-running twin answers a
  plain 409, a recorded failure a scrubbed 502 with "not run
  again" words, never a fake empty result. Reserved internal
  key prefixes are refused (422); an undecidable claim fails
  closed (503, nothing starts, pinned). Pre-effect refusals
  (unknown lesson scope, empty topic/answer, unknown interactive
  type) refuse before the claim, so fixing the cause and
  retrying the same intent runs for real. Model ids are bounded
  at the door (≤200, 422 pinned); grade question/answer lists
  are bounded (≤100). Outline/quiz parse failures are now a
  plain recorded 400 ("not JSON") instead of a 500 carrying the
  raw exception. Usage is not reported by the completer, so
  reservations settle at zero (compare/eval precedent) — the
  gate bounds the start; no spend numbers are invented. The
  durable run record's title is generic ("Learn — lesson"): the
  topic is the user's words and never rides into the record.
  The lesson analytics event fires only on the fresh run, not
  on a replay.
- **Secret-scrub siblings.** Model output is secret-scrubbed
  (parsed structure, never the JSON text — the labelled-secret
  pattern eats a closing quote and corrupts JSON; found by the
  failing-first suite) before it is returned or stored, so a
  teacher echoing a labelled credential persists nowhere:
  lesson/feedback/outline/quiz/slides/scenario/interactive/
  roundtable first answers and replays are clean (pinned).
  PBL project goal/deliverables/milestones and the tutor review
  hint are scrubbed before storage, so list/get cannot ride a
  leak back out (pinned). The learner's own submission text is
  left as typed in the row (echo scrubbed like everything else).
- **PBL transitions conditional, exactly once.** Submit and
  review were check-then-act on the milestones JSON blob:
  concurrent writes could overwrite each other from stale
  copies, a same-key submit retry errored on the
  already-submitted milestone, and concurrent reviews each
  spent a tutor call. Submit now claims the intent (replay
  returns the original; a different intent on a
  submitted/done milestone refuses pre-effect, burning no
  intent), review reserves + claims plus a per-milestone
  active claim across intents (released on completion;
  no resource id, so a holder that dies leaves a stale claim
  the next attempt takes over — 4-way concurrent different-key
  reviews pinned: one spends, the rest plain 409/400), and
  both writes are conditional on the stored milestones being
  exactly what was read (compare-and-swap on
  `milestones_json`), so a stale copy never overwrites a newer
  state.
- **Score-offline sibling (P36 leftover).** A retry created a
  duplicate run row, and supplied replies were stored raw
  (the P36 record claimed offline replies scrubbed; the
  score-offline path was not). It now claims the intent
  (`eval-score-offline`, no model spend so no reservation;
  replay returns the original run), unknown cases refuse
  before the claim (burn no intent, pinned), and replies are
  scored raw then stored secret-scrubbed with their checks.
- **Frontend intent keys.** All ten learn spend/submit/review
  actions in learn.js ride one `learnPost` helper: one key per
  user intent scoped to the exact form content, kept only
  while the outcome is unknown (network failure, 409
  still-running) and rotated after a definitive answer; a
  deduplicated answer toasts the plain "not run again" detail.

## Evidence

- New file: 11 passed. Pre-fix: 9 failed / 2 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/p37auto`):
  learn + P3-61 classroom + P3-76 deep extraction + SG-0139
  recipients + P36 auto agent 77 passed.
- Ruff: tests file clean; touched backend delta vs base is
  TID252 relative imports (the files' existing style) plus
  targeted noqa for the claim helper's complexity and lazy
  imports; learn.js parses (`node --check`).

## Honest leftovers

- Learn usage is unreported, so reservations settle at zero:
  the budget gate bounds starts, but this spend does not
  accumulate into the global ledger (same as compare/eval).
  Outline/quiz pass `user_id` into `stream_completion` (account
  budget records actuals); the classroom `_complete` path
  (lesson/feedback/roundtable/slides/scenario/interactive/PBL)
  still does not thread `user_id`, so account-budget actuals
  are not recorded there — threading it changes `_complete`'s
  signature against existing test fakes; recorded for its own
  batch.
- Remaining no-key/no-reservation spend siblings found by
  audit (not re-opened here): fit, distribution, code-graph
  explain, image-prompt and knowledge single-call routes, and
  the gateway/chat-stream paths (their own shapes). The
  largest of those is the next exactly-once sibling.
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32/P35/P36). Reconciling interrupted learn runs on restart
  rides the same recorded item as eval.
- Two different PBL milestones of one session submitted/
  reviewed concurrently: the CAS makes one win and the other
  refuse plainly (no lost update), but the loser must retry
  by hand — per-milestone row split would remove that.
- Live legs unexercised (no keys/devices): a real provider
  lesson replayed after a lost response, Windows laptop
  behaviour, real-phone/laptop retest still Abhishek's.
- Carried: cross-proposal snapshot version numbering not
  serialised (P36); event-trigger/scheduler cap refusals
  retry next poll/tick (P28); mutation-lock table growth
  (P20); a timed-out sync handler's thread may still apply
  its effect (P22); tool-result filters guard user-role
  content only (P25); lease-takeover schedule/check-state
  races (P29); a resumed sub-workflow child does not resume
  its parent (P28); account budget estimate-then-record by
  recorded decision (P31).
