# FIX15 hunt — BACKEND reliability/security (worker C)

Branch `fix15-backend`, base `ae152e80` (FIX14 final), worktree
`~/workspace/sangam-fix15-backend`. Phases stopped, no new
features/tools/settings/routes/tables, no push/ZIP, `.venv-linux`
never staged, no frontend change. Flagged decisions (voice
cloning/FaceSwap/analytics/OS tweaking) untouched, language held,
4 Partials honest. Email still never auto-sends; automations
never auto-activate.

## Defects fixed (6 groups)

1. **PAT authority through still-open doors**
   (`account_security.py` block patterns): an admin-lite PAT could
   mint a phone-approval token and consume it to decide an
   approval itself (`/teams/hooks/phone/issue|consume` — the
   approval gate FIX12/13 closed elsewhere); rewrite the budget
   and run-budget caps bounding its own spend (`PUT /budgets`,
   `/run-budgets*`); edit the security allowlist/catalog; flip
   feature flags (`mcp`, `web_search`, …) and extension toggles;
   pull/delete/copy/create/serve local models (download, disk,
   process spawn); push a PR by self-supplying `confirm=true`
   (`/code-agent/git/pr`); run shell commands via the worktree
   runner, a chat background command, or the sandbox verify gate
   (caller-supplied command); steer/resume agent runs; spend
   subscription quota through a signed-in CLI; undo journal
   entries (delete/restore); claim legacy chats/media/memory
   (designs/files precedent); queue/retry durable agent tasks
   (persisted execution, night-queue precedent); prune artifacts
   in bulk; probe arbitrary local voice-engine URLs. All
   session-only now. Cancels/aborts, reads, the budget-preflight
   dry-run and ordinary admin-lite writes unchanged.
2. **Concurrency slot double-release stole another holder's slot**
   (`concurrency.py`): slots were pure `(kind, user)` values, so
   releasing one slot twice decremented a second holder's count —
   the documented double-release no-op only held when nobody else
   held a slot, and generation caps could be bypassed. Slots now
   carry a per-acquisition identity; double/foreign releases are
   true no-ops.
3. **Parallel completions shared one AsyncSession + raw errors**
   (`chat_perfection_routes.py`, `agents_routes.py`): multi-ask,
   message drafts and the two-axis code review ran gather legs on
   the request session — concurrent AsyncSession use, which
   SQLAlchemy forbids, so legs failed intermittently with
   session-state errors. Each leg now gets its own session (the
   compare-route precedent). Side/multi/draft/rewrite model
   errors also rode back raw (provider text, credentialed URLs);
   they are secret-scrubbed like compare's.
4. **Message edit/restore/rewrite/favourite lost concurrent
   changes** (`chat_perfection_routes.py`): read-check-write, so
   an edit landing while a rewrite generated was overwritten and
   its version lost. Writes are now conditional on the exact
   content+generation read; the loser gets a plain 409.
5. **Background-turn queue cap race + empty steer**
   (`chat_depth_routes.py`): cap check-then-insert let concurrent
   creates all read "under cap" and all queue past
   `MAX_QUEUED_PER_CHAT`. Check+insert now serialise on the
   owner's row write lock (night-queue precedent). A
   whitespace-only steer queued an empty steering message; it is
   a plain 422 now.
6. **Voice input/error hardening** (`voice/vad.py`,
   `voice/dictation_cleanup.py`, `voice/service.py`,
   `voice_routes.py`): a 244-byte WAV claiming a 200 MHz sample
   rate made VAD pad-allocate by rate (millions of samples);
   rates outside 1–384 kHz are refused plainly, frame/speech/
   silence parameters bounded and bool-refused. Deep-nested
   your-words JSON raised `RecursionError` past the route's
   ValueError mapping (500); it is a plain refusal now. The
   voice-note language hint was unvalidated (STT validates) and
   the note saved before the junk hint reached the engine; it
   validates first, before saving. Engine exceptions rode raw
   into 503 details / voice-note responses (httpx errors carry
   the request URL, userinfo included); they are secret-scrubbed.

Checked and found OK (no change): router-level auth covers the
route modules without an explicit user dependency
(`bind_tool_owner` implies `get_current_user`); instant-command
grammar (stated-but-unparseable times fall to the model, timer/
arithmetic bounds); calculator exponent bounds; cron parser +
DST handling; budget cap validation (finite/non-negative);
durable-task conditional transitions; approval-tray exactly-once
decisions; undo-journal payload scrubbing; secret-scrub pattern
lists (already exhaustive through FIX13).

## Tests

`tests/test_fix15_backend.py` — 11 tests, all failed on base, all
pass after (PAT door battery incl. alias spelling + allowed
writes, slot double/foreign release, multi-ask + drafts leg
sessions and error scrub, edit-vs-concurrent-edit 409 with the
concurrent text kept, 8-way background-turn cap race exactly
2×202/6×429, whitespace steer 422, crafted-rate VAD refusal,
deep-JSON dictation refusal, engine-error scrub, voice-note
language 422).

Isolated runner, exactly as assigned
(`--cached-embeddings --scratch-dir /dev/shm/s15c`): fix15 +
p7-13 chat-depth + p47 voice + p34-ui27 — 57 passed; fix13-sec +
fix12-sec + voice + voice2 + auth — 142 passed; fix15 + fix14
backend — 20 passed. Ruff clean on the new test file; backend
findings are pre-existing.

## Residuals / honest limits

- No zero-defect claim; owner laptop/phone retest is the real
  proof. Nothing here ran on his devices.
- Model-mediated agent/chat/crew/compare runs remain
  PAT-reachable (approval-gated; recorded FIX13 residual).
  Spend-only surfaces and SSRF-guarded ingest stay allowed for
  admin-lite; a read-scope PAT still reads broad owner data by
  design.
- The background-turn cap serialises on SQLite's write lock
  (single-process + shared-DB precedent from night queue); a
  competing create waits on the busy timeout, then counts the
  winner's committed row.
- No push. Parent integration (seam) still required.
