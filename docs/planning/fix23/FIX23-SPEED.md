# FIX23-SPEED — speed / performance / memory (worker)

Base `00a7a839` (fix22 seam), branch `fix23-speed`, worktree
`sangam-fix23-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS/JS change. First-load pin unchanged 449,999 B gz,
budget 455,000 B gz.

## Defect groups (6)

Seeded probes on the throttled VM (parallel workers, so timings are
relative; counts/bytes exact), payloads/semantics pinned by
`tests/test_fix23_speed.py`.

1. **Telling digest poll hydrated + re-scrubbed the whole queue.**
   The strip polls `GET /telling` every 60 s. With 5,000 pending
   held in quiet hours the digest took **~291–301 ms** for a 459 B
   payload; with 5,000 deliverable at noon **~12.0–13.7 s** and a
   4,560,458 B payload. It hydrated every pending row, filtered
   sources in Python, computed the quiet window twice per row,
   re-scrubbed every title/body through ~160 secret regexes on
   every poll, and marked fresh rows through per-row ORM flushes;
   a disabled digest still loaded the queue and discarded it.
   Now: quiet computed once, source-off filtering and the held
   count in SQL, only urgent rows hydrate in quiet hours, disabled
   runs zero queue queries, fresh marking is one bulk UPDATE per
   500 ids, and scrub results sit in a bounded 2,048-entry LRU
   keyed by SHA-256 of the text (original text never retained as a
   key; read-time scrub kept as legacy-row defence). The route
   first fingerprints the digest with one SQL aggregate over light
   fields (id, every mutable/payload field, title/body lengths —
   words change only through `tell()`, which bumps repeat_count +
   updated_at; the FIX21 background-turn precedent), so an
   unchanged poll answers 304 without building the payload; a
   pending speak sentence still answers the full body every poll.
   After: quiet 5,000 held **~9–10 ms**, noon 5,000 deliverable
   **~214–436 ms**, fingerprint at 5,000 pending **~23 ms** median.
   Honest limits: seeded titles/bodies were identical, which
   flatters the scrub cache; 5,000 *distinct* titles scrub cold in
   ~1.0–1.3 s, and a cyclic working set larger than the 2,048-entry
   cache re-scrubs on changed polls (unchanged polls now 304 via
   the fingerprint). The deliverable payload still returns every
   deliverable event — API contract preserved, not paginated.
2. **Artifacts list sized every artifact before LIMIT.** SQLite
   evaluated the correlated `length(current_artifact_text())` for
   all 2,000 seeded artifacts (50 KB current versions) before
   paging 50: endpoint median **~409.5 ms**. Now the page query
   selects light columns only, the count is a plain `count()`, and
   sizes are fetched second for page ids only, with the same
   current-version expression so semantics are exact. After:
   endpoint median **~8.0 ms** (page-then-size query ~8.5 ms).
   Artifact *content search* still scans current-version text
   (seeded no-match ~929 ms at 2,000 × 50 KB); no FTS/schema change
   was attempted.
3. **RunStore terminal records grew for the process life.** Every
   mirrored run stayed in memory; 20,000 terminal records made
   list+sort+top-50 **~2.05 ms** and growing. Terminal records are
   now bounded to the newest 2,048 (`MAX_TERMINAL`), pruned on
   create, on store transition to terminal, and on the poll path
   (direct `record.transition()` callers bypass the store).
   Non-terminal records are never evicted. After seeding 20,000:
   2,048 retained, list+sort median **~0.19 ms**. An evicted
   terminal run leaves the live board/agent-time view (already
   reported as unknown when absent); its durable AgentRun row is
   untouched.
4. **Artifact JSON stores re-parsed whole files on the event loop.**
   `GET /artifacts/{id}` synchronously parsed both the manifest
   and render-check stores (seeded 2,000 entries, ~9.2–9.3 MB;
   parse medians **~83 / ~103 ms**) to fetch one entry each, and
   single save/delete did whole-store read-modify-write + fsync on
   the loop. `json_store.read_json_cached` now caches the parsed
   store keyed by resolved path + `(inode, mtime_ns, size)` stamp
   (atomic tmp+replace writes always change the inode, so a stale
   generation cannot be served), bounded to 4 entries / 64 MiB
   accounted raw bytes; corrupt parses are never cached, so a
   repaired store is picked up. Loaders deep-copy the single entry
   handed out. Artifact create/get/render-check/reproduce/delete
   store operations run in the threadpool. After (8.1 MB seeded
   store): cold parse **~30–36 ms**, cached read **~0.04 ms**.
5. **Prompt-variable regex was quadratic on unclosed placeholders.**
   The default-value pattern `[^}]*` backtracked over the 100,000
   char prompt cap: `{{a=` ×8,000 (32 KB) took **~13.6 s** in
   parse/render; ×20,000 did not finish within 60 s. A linear
   scanner replaces it, fuzz-verified against the old
   implementation (3,000 random strings plus hand cases: escapes,
   triple braces, defaults containing `{{`, invalid/64/65-char
   names, first-declaration-wins, the 50-variable cap, missing
   order). After: 100 KB unclosed **~0.0 ms** (no `}` exists, so
   no token can complete); 10,000 valid tokens parse+render
   **~24.7 ms**.
6. **Fallback-chain state maps and session pins were unbounded.**
   Quota exhaustions, connection cooldowns/terminals, model
   lockouts, scoped provider cooldowns, and session pins keyed by
   user/provider/connection/model/session ids accumulated for the
   process life, and `POST /models/route` accepted an unbounded
   `session_id` that was never unpinned in production. Each map is
   now a 1,024-entry LRU (pin hits refresh recency), and
   `session_id` is capped at 200 chars (longer now 422s).
   Honest tradeoff: evicting a terminal/lockout entry after 1,024
   newer entries can cause one reprobe of a bad connection/model;
   durable DB pool-key health is unaffected.

Profiled and left alone, honestly: first-load eager JS graph (39
modules; largest `chat.js` 77,098 B gz) — UI workers' territory,
pin protected. Full-payload list endpoints (agents/automations/
notebooks/prompts/projects at 2,000 seeded rows, ~83–385 ms,
multi-MB payloads) — unrealistic counts and payload-contract
changes, not attempted. Most other caches/registries were already
bounded. Startup import profile was heavily throttled by parallel
workers; no startup fix chosen.

## Tests

- `tests/test_fix23_speed.py` 7 passed — isolated
  `--cached-embeddings --scratch-dir /dev/shm/s23sp`. Covers the
  first-load pin (449,999 ≤ 455,000), telling quiet/day/repeat/
  disabled (zero queue queries)/source-off/fresh counts, digest
  fingerprint stability + speakable flag, scrub-cache bound,
  artifacts page-first sizes + pagination + content search,
  RunStore bound keeping live + newest, prompt-variable
  equivalence + large-unclosed timing guard, JSON parsed-cache
  copy isolation/new generation/corrupt-repair, fallback map
  bounds + pin recency.
- Neighbours isolated: fix23 + p47 telling + fix3/fix4/fix13 chat/
  jarvis + fallback chain + opt9 json-store race + p7-11 artifact/
  prompts + phase0 contracts + phase1 runs/artifacts **114
  passed**; fix22-speed + p3-36 artifact recipe + p3-11 run board
  + fix9/fix6 jarvis **75 passed**; after the fingerprint
  aggregate change, fix23 + p47 telling + fix13 + fix22-speed
  **32 passed**.
- Ruff on touched production files + new test: **199** findings vs
  **200** at base (pre-existing); no new findings introduced.

## Honest remaining

- Owner laptop/phone retest is still the real proof, after a push
  he explicitly instructs; this round is local only. No
  zero-defect claim.
- Cold local-model first reply is still seconds-scale; composer
  breadth is unchanged (UI workers).
- Telling deliverable payload still returns every deliverable
  event; a changed poll with a huge distinct-text queue still
  pays one cold scrub per text.
- Artifact content search still scans current-version text absent
  an FTS/schema change.
- Fallback terminal/lockout eviction can cause one reprobe;
  RunStore eviction drops old terminal runs from the live view
  only.
- The 4 Partial requirements (SG-0095, SG-0184, SG-0189,
  SG-0676) stay Partial; wake word is not shipped.
