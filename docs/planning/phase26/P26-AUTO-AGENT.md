# P26-AUTO-AGENT — automation/agent reliability hunt (Phase 26)

Branch `phase26/auto`, base `7a962790`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging.
No new routes/tools/tables/Alembic; no frontend change, so the
first-load budget is untouched (454,951 B gz, 49 B headroom).
Email still has NO agent send tool (pinned in the new suite);
AI-drafted automations still never auto-activate; delete / publish /
spend still wait for approval; privacy filters still fail closed
(P25) — spend caps now do too. P24/P25 records were read first;
nothing below repeats their fixes.

Failing-first: `tests/test_p26_auto_agent.py` (26 tests; 23 failed
pre-fix, pinned-when-gates-pass / real-sentinel / email-guard
passed; the automation DB harness needed a user-commit fix before
its two failures were genuine).

## Findings fixed

- **Pinned (mock) steps ignored gating.** A pinned step fed its
  mock value downstream even when `run_if` was false or its
  success/error branch was not taken — a mock presented as a real
  branch result. Pinned steps now pass the same `run_if` and
  branch gates as real steps before the pinned value is used
  (explicit "test this step" still returns the pinned value).
- **Control sentinels collided with error text.** A node failure
  whose error merely started with `paused:` / `awaiting_input:` /
  `cancelled:` (e.g. a provider saying "paused: upstream
  maintenance") was finalised as a paused/awaiting/cancelled run
  with the error erased, the playground reported it done, and a
  sub-workflow reported it as needing human input. Sentinels are
  now honoured only when the checkpoint evidence agrees (the
  named node's result is pending / awaiting_input) via
  `_control_error_kind`, used by finalise, playground,
  sub-workflow and the background cancel guard.
- **Fake success in effect steps.** A failed Gotify push attempt
  returned as a succeeded step (retries never fired); an inbox
  notify with no row landed reported `delivered: False` as
  success; an empty LLM reply, an empty team-agent output, no
  generated image and empty speech audio all recorded success;
  an automation agent run ending in an empty/whitespace answer
  recorded "completed". All are plain failures now.
  `file_list` also reported `truncated: False` when its limit cut
  the list, returning an arbitrary filesystem-order subset; it
  sorts first, then limits, and says when it cut.
- **Secret scrubbing siblings.** `passphrase` / `pwd` / `totp` /
  `mnemonic` / `seed_phrase` keys, and labelled text forms
  (`session=`, `private_key=`, `passphrase=`, `pwd=`, `otp=`,
  `csrf=`/`xsrf=`, `authorization=`, `secret_access_key=` /
  `access_key=`, CLI `--token VALUE`) rode into shared bundles,
  run history/exports and the approval tray. Tuple/set/bytes
  values bypassed the bundle scrub (history learned that in P24).
  The opt-in tool-result redaction hook was top-level-only with a
  five-word key list: nested `api_key`, `authorization` /
  `passphrase` keys, list-item secrets and the `error` field
  reached the model verbatim; it now redacts recursively and
  scrubs content/error with the tray's labelled scrubber.
  Ordinary values (`theme=dark`, `author`, `token_count`) stay
  readable, as before.
- **Stored check config watched the wrong thing.** An unknown
  check kind silently fell through to internal counts, an unknown
  internal source to workflow-attention, and an unknown compare
  crashed with a bare `KeyError` — the automation fired (or never
  fired) for something the owner never asked to watch. Unknown
  shapes now fail plainly in run history, like a missing file.
  A backslash file-check path (saved on Windows) also missed its
  file on other OSes — the P24 file-step trap on its sibling
  surface; backslashes are separators here too.
- **Non-finite spend budget bypassed the gate.** A stored
  `budget_usd_per_run` of NaN/Infinity (config JSON carries both)
  compared false against every estimate, so the per-run spend
  gate silently never fired and the model was called. A present
  but invalid budget or daily model-run cap now blocks the model
  call plainly — spend caps fail closed, like privacy filters.
- **Corrupt event-trigger state consumed events.** A non-text
  stored `_trigger_state` crashed the fire check after the poller
  had already committed the new fingerprint (silently consuming
  the event) or fired for a non-event. It re-baselines silently,
  like an unparseable stamp.

## Evidence

- New file: 26 passed. Pre-fix: 23 failed / 3 passed.
- Isolated (`run_isolated_tests.py --scratch-dir /dev/shm/p26auto`):
  new + P17–P25 auto/agent **134 passed**; deep-agent-core +
  security-redaction + P9/P10 auto + P11/P12 auto/agent +
  graph-canvas playground + Gotify **119 passed**.
- Ruff: new test file clean; touched backend files at their
  pre-existing backlog counts (workflows 136, automations 83,
  hooks 10, approval 0 — same before and after).

## Honest leftovers

- An LLM/team step that legitimately should return empty text
  (e.g. "reply with nothing if no news") now fails the step; the
  author can branch on a sentinel word instead. Chosen over
  silently feeding "" downstream.
- `file_list` now collects and sorts the full match set (bounded
  by the existing 50,000-scan cap) before limiting, instead of
  stopping at the limit — a large tree costs more per run, in
  exchange for a deterministic, honestly-truncated list.
- A stored automation with a broken budget/cap or check shape now
  blocks/fails visibly until edited — intended, and the history
  detail says where to fix it, but it is a behaviour change for
  hand-edited configs. Save-time validation already refused these
  shapes; only stored/hand-edited rows are affected.
- Live legs unexercised (no keys/devices): a real Gotify server
  refusing a push, a weak local model returning empty replies in
  a scheduled automation, a paired device reading the tray.
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22); tool-result
  filters guard user-role content only (P25).
