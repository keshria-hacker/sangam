# P39-AUTO-AGENT — image vary/upscale/inpaint/outpaint/remove-background/edit/generate/rerun/vary-media exactly-once + budget gate (Phase 39)

Branch `p39-auto`, base `19decf52` (Phase 38 COMPLETE + P38-LOCAL-MODEL).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging. Shape change for the coordinator:
**none** — no new table (reuses P32 `run_idempotency_claims` via
the P38 `backend/single_call_once.py` helper), no new
routes/tools/step types/settings, **no Alembic migration**; one
new test file. Email still has NO agent send tool (pinned in the
new suite); nothing here auto-activates or auto-applies anything.
This closes the P38 leftover named "the next exactly-once
sibling": image vary/inpaint/outpaint/remove-background ops, plus
their same-file siblings upscale, instruction edit, generate and
media rerun/vary, which had the identical duplicate-spend/
duplicate-attachment shape. Image-prompt/describe/caption (P38),
learn (P37), eval (P36), compare (P35), debate/council (P34) and
streaming/crew (P33) were verified, not repeated.

Failing-first: `tests/test_p39_auto_agent.py` (12 tests;
10 failed / 2 passed pre-fix — the compare-unclaimed and
email-guard pins).

## Findings fixed

- **Ops that ignored their own key.** `ImageOpIn` already carried
  `idempotency_key` (P38), but vary/upscale/inpaint/outpaint/
  remove-background never read it: a double-click, lost response
  or restored draft spent the engine again and saved a duplicate
  attachment. All five now reserve + claim through the shared
  helper (scopes `image-vary` … `image-remove-background`); a
  replay returns the original attachment with `deduplicated:
  true` and plain "not run again" words (4-way concurrent vary
  pinned: one engine spend). Engine/method presence, missing
  prompt, missing/invalid mask refuse **pre-claim** (422, intent
  not burned — configuring an engine or adding the mask and
  retrying the same intent runs for real; pinned). The inpaint
  mask is decoded through the validating decoder now — a bad
  mask was an uncaught 500, now a plain 422. `strength` is
  bounded at the door (≤32, 422 pinned); reserved internal key
  prefixes refused (422 pinned).
- **Budget gate, corrupt caps fail closed.** Engine spend
  (vary/inpaint/outpaint, engine-native upscale/remove-background,
  generate for every requested image `n`, rerun/vary-media)
  reserves the worst case on the token axis (engine price
  unknown, never invented — image-prompt precedent) **before**
  claiming, so a tight cap and a hand-edited corrupt cap row
  both refuse 429 with no spend and no burned intent (pinned on
  vary + generate). Local fallbacks claim **without** a
  reservation — Pillow upscale, local solid-background removal
  and instruction edit are free local work, so a corrupt cap
  never blocks them, but the claim still dedupes the attachment
  (pinned). Usage is unreported by these engines, so
  reservations settle at zero (compare/eval/learn/P38 precedent)
  — the gate bounds the start; no spend numbers are invented.
- **Generate / rerun / vary-media keyed.** `ImageGenIn`/`VaryIn`/
  `ImageEditIn` now carry the key and rerun takes an optional
  keyed body (old no-body callers unchanged). Hosted shape/key
  validation, configured-engine presence, unknown hosted recipe
  model and blank vary prompt refuse pre-claim (burn no intent,
  pinned); the account-budget preflight still runs before the
  claim, and analytics + usage-ledger recording moved inside the
  claimed produce so a replay never double-records. Scopes carry
  the media id (`image-rerun-<id>`, `image-vary-media-<id>`) so
  one key cannot replay across media.
- **Edit exactly once.** Instruction edit saved a duplicate
  attachment per retry and had no key. It now claims (local, no
  reservation); an unmapped instruction is parsed pre-claim and
  refuses 422 burning no intent (pinned).
- **Secret-scrub siblings.** Recipe builders
  (`build_image_recipe`/`build_image_op_recipe`/
  `build_audio_recipe`) now secret-scrub prompt/text, parameters
  and op arguments (incl. a previous recipe's chain/prompt)
  before the durable sidecar is written — generate/inpaint/
  outpaint/vary-media prompts and edit instructions (watermark
  text) can no longer persist a labelled secret in the recipe
  that rides back with every media read (pinned). The user's
  prompt still goes to their engine as typed; only durable
  records are scrubbed (image-prompt's pre-scrub from P38 is
  unchanged). Engine/op error details are scrubbed at the raise
  site (`_run_op`, generate/rerun paths) and the shared helper's
  recorded-failure detail now scrubs labelled secrets too
  (`redact_error_message` alone missed `access_key=…`; pinned:
  first 503 and recorded-failure 502 replay both clean, engine
  spent once).
- **Deterministic ops stay unclaimed.** Compare (and analyze)
  spend nothing and save nothing: never claimed, no
  `deduplicated` field (pinned) — a replayed diff would be stale
  truth (explain-change precedent).
- **Frontend intent keys.** Every image op except compare,
  generate, and detail rerun/vary ride the existing per-module
  intent helper: one key per intent scoped to the exact fields
  + source file identity (never image bytes; edit buttons share
  one action so the instruction is part of slot and scope),
  kept only while the outcome is unknown, rotated after a
  definitive answer; a deduplicated answer toasts the plain
  "not run again" detail.

## Evidence

- New file: 12 passed. Pre-fix: 10 failed / 2 passed.
- Neighbours (isolated, `--scratch-dir /dev/shm/s39auto`, two
  sequential chunks after a combined run hit a full /dev/shm
  mid-suite): batch7 writing/diagrams/images + P8 media +
  image-gen **50 passed**; new + P3-36 artifact recipe + vision
  + P38 auto agent **66 passed** — 116 passed / 0 failed total.
- Ruff: new test + `artifact_recipe.py` + `single_call_once.py`
  clean; `image_routes.py` error count unchanged vs base (56,
  existing TID252 relative-import style); `image.js` parses
  (`node --check`).

## Honest leftovers

- Usage is unreported on these paths, so reservations settle at
  zero: the budget gate bounds starts, but this spend does not
  accumulate into the global ledger (same as compare/eval/learn/
  P38). Generate's account-budget ledger still records as before.
- Remaining no-key/no-reservation siblings by audit (not
  re-opened here): gateway/chat-stream paths (their own shapes,
  recorded P37), fit ollama pull/copy/create + HF download
  (active-pull already dedupes; copy/create/download are
  duplicate-effect paths of a different shape), knowledge
  ingest-url/crawl/reindex (job-shaped, dedupe exists),
  distribution publish/republish/package import (duplicate-row
  paths, no model spend). The agent `generate_image` tool rides
  the agent run's own exactly-once claim and was not re-opened.
- A crash mid-run leaves the durable run row `running`; a
  same-key replay answers 409 (claim-holder-dies carried from
  P32/P35/P36/P37/P38). Reconciling interrupted runs on restart
  rides the same recorded item.
- Unsupported-control/validation failures inside generate
  produce are recorded failures (replay answers 502, not run
  again); the frontend rotates the intent after a definitive
  answer, so fixing the controls and retrying runs under a new
  intent.
- Live legs unexercised (no keys/devices): a real provider
  vary/generate replay after a lost response, a real hosted
  rerun, Windows laptop behaviour, real-phone/laptop retest
  still Abhishek's.
- Carried: cross-proposal snapshot version numbering not
  serialised (P36); event-trigger/scheduler cap refusals retry
  next poll/tick (P28); mutation-lock table growth (P20); a
  timed-out sync handler's thread may still apply its effect
  (P22); tool-result filters guard user-role content only
  (P25); lease-takeover schedule/check-state races (P29); a
  resumed sub-workflow child does not resume its parent (P28);
  account budget estimate-then-record by recorded decision
  (P31); learn `_complete` user_id threading (P37).
