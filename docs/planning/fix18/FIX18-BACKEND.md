# FIX18 backend (worker B, base 8ba9f8bb, phases stopped, no push/ZIP)

White-box probes (synthetic DB, mock provider): 6,016 wrong-shape
writes over no-path-param routes, 5,789 path-param (bogus/-1/0/huge/
traversal/NUL ids), 3,000 extreme-value (10^30, NaN, ±Infinity,
1e308, year 0001/9999), 852 GET query-param, unauth sweep (clean —
only intended public surfaces). 6 defect groups fixed:

1. **NUL-byte path 500s** — code-agent workspace file/tree/preview
   + git status/commit-draft (`resolve_contained` bare ValueError),
   knowledge packs/code-map refresh/analysis/change-impact (caller
   resolved before the NUL-safe `_is_path_allowed` guard), SPA
   fallback `GET /a%00b` (bare 500). Now plain 422/403/404.
2. **Unusable model id 502/propagated** — through the central
   `run_single_call_once`/`run_create_once` (e.g. agents code-review
   two-axis, keyed 502 + stored replay, unkeyed propagated) and
   compare review/synthesize. Now plain 422 "pick a model"
   everywhere (FIX17 learn precedent); the idempotency intent is
   released, so fixing the model and retrying the same key runs
   for real (verified in tests with the mock model).
3. **PAT admin-lite doors** — start tool-using agent execution
   (`/agent/run` incl. `execute_code`, `/agents/{id}/run`,
   `/teams/run(/stream)`, `/crew/runs`), resume a workflow via the
   devqa alias of the blocked workflows resume, rewind a run via
   `/runs/{id}/restore` (undo precedent), and weaken the approval
   gate via settings (empty `requireApproval`, lower
   `decisionConfidenceThreshold`). Session-only now; cancels,
   reads and ordinary admin-lite writes unchanged.
4. **Secret scrub gap** — Sangam's chat-share snapshot token
   (32-hex nonce + "." + 64-hex HMAC) rode through bare in both
   scrub lists (`contracts`, `response_events` parity kept).
5. **Email malformed-body swallow** — sync/search/triage (one +
   bulk)/reply-draft/send swallowed `json_body`'s plain 422 and
   ran with defaults. Malformed/non-object body now 422s; empty
   body keeps documented defaults; send still requires
   `confirm=true` (never auto-sends).
6. **Timedelta overflow** — artifact prune `days` and memory
   forget `older_than_days` unbounded; huge values overflowed
   into a bare 500. Plain 422 above 36,500 (schema-neutral manual
   bound, OpenAPI pin untouched).

Tests: `tests/test_fix18_backend.py` (9) + fix17/fix15 backend +
security redaction (45 passed); related fix9–13 security, p35,
p38/p40, email, settings, workspace, compare-arena (101 passed,
3 pre-existing failures below); teams/crew/fix16/fix14 (38
passed). All via `run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/s18be`.

Pre-existing at base 8ba9f8bb (verified untouched, not this
worker): `test_fix12_sec::test_first_load_pin_unchanged` (pin
451,000 vs seam 454,676), p38/p40 OpenAPI hash pins. Coordinator
seam owns re-basing.

Honest remaining: probe coverage is shape/extreme/unauth fuzz,
not a full owner-scope matrix per resource (static `db.get`
audit found owner checks present); other execution-start
surfaces that spend without tools (eval/data-analysis/research/
media-graph runs) remain admin-lite by design choice, not
verified as intended; cold local reply and composer breadth
unchanged (other workers). No zero-defect claim. Counts 729/4/0.
