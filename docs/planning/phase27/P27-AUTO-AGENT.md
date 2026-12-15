# P27-AUTO-AGENT — automation/agent reliability hunt (Phase 27)

Branch `p27-auto`, base `3f3b5b2d` (Phase 26 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging. No new routes/tools/tables/Alembic; no frontend
change, so the first-load budget is untouched (444,695 B gz).
Email still has NO agent send tool (pinned in the new suite);
AI-drafted automations still never auto-activate (the draft repair
below only makes a draft parse — it is still never saved or
activated); delete / publish / spend still wait for approval;
privacy filters and spend caps still fail closed. P26/P25 records
were read first; nothing below repeats their fixes.

Failing-first: `tests/test_p27_auto_agent.py` (22 tests; 21 failed
pre-fix, the email-guard pin passed).

## Findings fixed

- **Stored automation caps/check shapes silently ignored.** An
  invalid `max_runs` / `max_model_runs` (string `"5"` from a weak
  draft, 0, negative, float) never capped, so the model kept
  spending — the siblings of the P26 budget/daily-cap fail-closed
  rule. A non-object `check` was treated as "no check", so the
  action ran unconditionally on every schedule. A contains check
  with no threshold always fired (`""` is in every value;
  not_contains never did), a non-text extract pattern was
  `str()`-ified into a regex nobody wrote, and string `"false"`
  check flags were truthy (`fire_on_first` fired, `notify_on_change`
  notified). All now block/fail plainly in run history or fall back
  to the flag's default. Decision recorded: a boolean cap stays
  ignored, not a cap of one (P17 pin preserved) — a boolean is not
  an attempted cap value; every other invalid shape is.
- **Workflow daily cap bypassed off the manual route.**
  `max_runs_per_day` was enforced only by the manual run endpoint;
  scheduler, event-trigger and webhook runs bypassed it and kept
  spending. It is now enforced in `run_workflow_row`, the one path
  all three share (idempotent replay still returns its existing
  run first; a stored invalid cap fails closed; the webhook route
  answers 429/422 plainly instead of 500). Resume/replay stay
  uncapped by design: they are the owner's explicit action on an
  existing run, not a new scheduled spend.
- **Rendered-empty / fake-success effect steps.** `file_list` with
  an empty rendered path listed the whole workspace as success;
  `file_write` to an empty path crashed with a raw OS error naming
  an absolute server path; `memory_save` with empty content
  recorded `memory_id: None` as success; a crawl where every page
  failed returned `[]` as success ("the site has no pages" for
  "the crawl never happened"). The same rendered-empty guard now
  covers llm/agent (before any model spend; a non-finite
  temperature also refuses before the call, and JSON field checks
  no longer pass a non-object reply), notify, calendar/note/task
  creation, email/email_draft recipients+subject, knowledge
  search, image and voice steps.
- **Event triggers lost edits; poller could destroy a definition.**
  A calendar event edited in place (same id) never moved the
  id-only fingerprint; a same-size file edit with a restored mtime
  never moved the stat fingerprint; a watched folder's subfolder
  changes were invisible. Fingerprints are now v2 (calendar hashes
  the visible fields; small files hash content, large files keep
  stat; folders walk recursively, bounded, no symlinked folders).
  A recognised pre-v2 stored fingerprint re-baselines once instead
  of firing spuriously on upgrade (P23 precedent); appearance from
  missing still fires. A corrupt stored definition was loaded as
  `{}` and the poller's baseline write overwrote it with
  `{"settings": ...}` — corrupt rows are now left exactly as they
  are.
- **Secret scrubbing siblings.** `jwt` / `signature` / `salt` /
  `keystore` / credential-carrying database URLs
  (`database_url`, `redis_url`, …) as keys, and labelled text
  forms (`jwt=`, `signature=`, `salt=`, `webhook=`, `dsn=`,
  `connection_string=`, `database_url=`) rode into shared bundles,
  run history/exports and the approval tray. Ordinary values
  (`theme=dark`, `author`) stay readable, as before.
- **Windows file-step traps.** Control characters and name parts
  over 255 characters write on Linux and fail/mangle on Windows;
  a write path naming them is now refused plainly, like the P24
  reserved-name/trailing-dot traps.
- **Weaker-model AI drafting.** A draft with trailing commas,
  single-quoted (Python-dict-style) JSON, or the definition nested
  as a JSON string was refused outright; it now goes through the
  same tolerant parser as tool directives, then full validation —
  still never saved, never activated. An empty explain/debug
  reply returned as an empty "explanation" success; it fails
  plainly now.

## Evidence

- New file: 22 passed. Pre-fix: 21 failed / 1 passed.
- Isolated (`run_isolated_tests.py --scratch-dir /dev/shm/p27auto`,
  split in two runs after /dev/shm filled mid-run — the first
  combined attempt's 31 failures were all `No space left on
  device`, proven in its log, and every file re-ran green):
  P27 + P16–P26 auto/agent **162 passed**; P9–P15 auto/agent +
  batch3 nodes + phase3 workflows + workflow task controls +
  deep-agent-core + security-redaction **146 passed**.
- Ruff: new test file clean; touched backend files at their
  pre-existing backlog counts (workflows 136, automations 83,
  approval 0, workflows_routes 63 — same before and after).

## Honest leftovers

- The daily-cap count and the run creation are not one atomic
  claim: two truly concurrent runs can both pass the count (the
  manual route had the same race). Closing it needs a claim row /
  unique constraint — a schema batch, not guessed here.
- A stored automation/workflow with a broken cap or check shape
  now blocks visibly until edited — intended, and history says
  where to fix it, but it is a behaviour change for hand-edited
  configs. Save-time validation already refused these shapes.
- Event-trigger upgrade: the first genuine edit after upgrading
  can be absorbed by the one-time re-baseline if it lands before
  the first poll. Chosen over a spurious spend/send on upgrade.
- A crawl that fetches some pages and fails others still succeeds
  with the fetched set (partial is honest data); only a total
  failure fails the step.
- Live legs unexercised (no keys/devices): a real webhook caller
  hitting the daily cap, a weak local model drafting automations,
  a paired device reading the tray.
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22); tool-result
  filters guard user-role content only (P25).
