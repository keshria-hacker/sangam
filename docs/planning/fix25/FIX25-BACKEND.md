# FIX25 — backend/reliability/memory/performance (worker B)

Worker branch `fix25-be` from `4f8299dc`. No new features, no push.
Hunt: N+1, event-loop blocking, unbounded memory/registries, leaks,
races, error handling, corrupt-data paths. 6 defect groups fixed,
each with regression tests in `tests/test_fix25_backend.py`
(13 tests).

## Groups

1. **mDNS parser/registry** (`mdns.py`): a compression pointer to
   itself (or a pointer cycle) spun `_decode_name` forever at 100%
   CPU in the listener thread — one crafted LAN packet permanently
   killed peer discovery (verified: parse hung >3 s before, returns
   `[]` instantly now). Pointers must land in-packet, never repeat,
   capped at 16; labels obey 63-byte and names 255-byte DNS limits.
   Peer registry was unbounded and expired peers were filtered on
   read but never deleted; now pruned + capped at 256 (oldest-seen
   evicted), IPs capped at 8/peer, TXT capped, instance names
   capped. A-record attach scanned every peer per record
   (quadratic on a crafted packet) — now a dict lookup. PTR targets
   were decoded in rdata isolation, mangling compressed suffixes;
   now decoded in full-packet context.
2. **Hook approval queue** (`hook_monitor.py`): decided/fallback
   history appended forever — unbounded store file, every locked
   mutation rewrote/rescanned all of it (O(n) per enqueue, O(n²)
   lifetime). Now all pending + newest 1000 history kept (decided
   head moved to newest so a polling agent never loses its
   decision). Corrupt `created_at` (`"soon"`, `"1e999"`→inf) crashed
   construction/reload past every guard; stored fields are now
   type/length/status-validated. Nested payload containers bypassed
   every field cap in `cap_fields`; only scalars ride along now.
   Deeply-nested stdin JSON raised RecursionError past the
   never-block relay guard.
3. **Embeddings** (`embeddings.py`): a batch with more distinct
   texts than the LRU cache holds — indexing a >1024-chunk document
   — evicted its own early texts during insertion, then KeyError'd
   on the return lookup; the whole document failed to index.
   Results now assemble from a local map, duplicates embed once,
   cache hits refresh LRU order. Full texts retained as cache keys
   made the "1.6 MB" cache unbounded (100k-char keys); texts over
   4096 chars embed uncached. Empty forward crashed
   `np.concatenate`. A typo'd `SANGAM_EMBED_THREADS` crashed the
   module at import; env knobs now fall back and clamp. Singleton
   construction raced (two first-use threads built two EFs/ONNX
   sessions, one leaked); now double-checked under a lock.
4. **TaskGraph / plan_tool_calls** (`agent_runtime/orchestration.py`,
   `loop.py`): recursive cycle-check and depth layering hit
   RecursionError on long dependency chains (20k tasks, well inside
   the body cap) instead of planning or plainly refusing;
   `execution_order` rescanned all pending tasks per level
   (quadratic, on the event loop). Both iterative Kahn now, same
   level/sorted output. `depends_on` as a string iterated per
   character; now one dependency, other shapes refuse plainly.
5. **Night mining** (`night_mining.py`): `marker_lines` split,
   regex-matched and cleaned every line of every note/message body
   (100 notes + 300 messages) only for callers to slice `[:5]`;
   now stops at the caller's limit and never regexes an unbounded
   line. `_clean` whitespace-collapsed and ran 3 redaction regexes
   over multi-MB text to truncate it to 200 chars; now bounded
   prefix.
6. **Agent-runtime routes** (`api_routes/agent_runtime_routes.py`,
   `agent_runtime/sandbox.py`): sandbox/verify ran git/worktree
   creation and a 300 s-timeout test subprocess inline on the event
   loop, freezing chat/phone/health for the whole run; now
   `run_in_threadpool`. `detect_test_command` crashed with
   AttributeError on a package.json parsing to a non-object (or
   `scripts` as a list) and read workspace files unbounded; now
   shape-checked and prefix-capped (package.json 2 MiB, others
   256 KiB).

## Verification

- `tests/test_fix25_backend.py`: 13 passed.
- Related existing suites: `test_deep_infra.py`,
  `test_batch10_agent_skills.py`, `test_p49_night.py`,
  `test_opt9_json_store_race.py`, `test_deep_teams.py` — green
  after raising MAX_HISTORY to 1000 (the race suite pins that 200
  concurrent enqueues are all retained; 1000 keeps that contract
  while bounding growth).
- Honest limits: no full-suite run by this worker; embedding fix
  tested with stubbed forward (no ONNX model run); mDNS listener
  thread itself not exercised live (parser/registry unit-tested).
