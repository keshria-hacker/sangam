# FIX19 backend (worker, base e8478332, phases stopped, no push/ZIP)

Probes (synthetic DB, mock provider, two accounts): PAT door
classification over all 2,716 OpenAPI routes (339 dangerous-keyword
admin-lite mutations reviewed by handler), 582 GET query-param
extremes, 1,152 body-encoding edges (invalid UTF-8, lone
surrogate, duplicate keys, deep nesting, NaN/Infinity, huge
strings), 468 path-encoding variants, auth/CSRF/Host edges,
owner-scope matrix (227 auto-create attempts, 100 created, second
account list/item read+write+delete), idempotency conflicts
(same key/different body/other user/empty/NUL/huge), corrupt
settings rows (6 shapes × 5 surfaces), secret-scrub shapes, and
8-thread races (same-key chat create, settings puts, register,
PAT mint). Clean: no 500s (only plain 502 web-search provider
failure), CSRF/Host/auth plain, idempotency per-user with replay,
corrupt settings degrade, races exactly-once. 4 defect groups
fixed:

1. **PAT admin-lite doors** — execute/chain a skill with the full
   tool universe (skill run/install were already session-only),
   enable/disable a skill pack, pin a skill version, self-approve
   a skill-proposal apply overwriting SKILL.md, restart a
   crew/team worker, run an engineering chain task / bug fix /
   review fix (agent plus arbitrary-argv `test_command`
   subprocess), self-approve a selfbuild helper apply/undo.
   Session-only now; cancels, reads, skill drafts and ordinary
   admin-lite writes unchanged.
2. **Workflow import-bundle PAT plant** — import bypassed the
   dangerous-node guard create/restore enforce, so a token could
   plant send/skill/agent/file-write steps in a paused import for
   the owner to enable later. Guard applied; benign PAT imports
   and owner session imports unchanged.
3. **Secret scrub gaps** — QR pairing secret in its `/pair#s=`
   fragment, long OAuth `?code=` value, labelled recovery code in
   colon form, TOTP secret in space form rode through bare in
   both scrub lists (parity kept; `?code=200` and ordinary prose
   survive).
4. **Owner-scope leaks in file-backed stores** — memory-as-
   markdown notes (list/read/knowledge-search/normalize-delete)
   and hive agents (list/mailboxes/archive/send-as/route-drain)
   were visible and mutable by any other account. New writes
   stamp an owner (note frontmatter / agent registry); legacy
   unstamped files stay readable and reads never claim them
   (single-owner-legacy rule); normalize merges only the caller's
   own notes. A newline in a note title could also inject
   frontmatter fields (forged owner) — title/source are now
   single-line.

Tests: `tests/test_fix19_backend.py` (6) + fix18 backend +
security redaction (28 passed); deep-teams, batch9 memory-
research, fix17/fix15 backend, fix13-sec (76 passed). All via
`run_isolated_tests.py --cached-embeddings --scratch-dir
/dev/shm/sangam-fix19-backend`.

Honest remaining: spend-only execution starts (eval/data-
analysis/research/media-graph/debate runs) remain admin-lite by
the earlier design choice, not re-litigated; other file-backed
stores were not all owner-audited (learnings already scoped;
code workspace/designs legacy-claim precedent unchanged); bare
generic tokens (session/webhook/share values without a label or
URL context) cannot be pattern-scrubbed without false positives
on ids/hashes. No zero-defect claim. Counts 729/4/0.
