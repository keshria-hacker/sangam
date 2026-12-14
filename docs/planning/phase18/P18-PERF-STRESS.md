# P18-PERF-STRESS — performance measured + stress/edge (Phase 18)

Branch `phase18/perf`, base `a9fcd035`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/table/Alembic/frontend change; first-load unchanged
(452,367 B gz, budget <455,000; no frontend file touched). Shared
machine, so CPU medians/times are quoted, not wall times.

## Profiled first (seeded, before)

- **Cold start**: `import backend.api` ~4.0–4.7 s CPU, RSS ~145 MB,
  1,242 modules. Breadth-bound as recorded (backend self ~3.3 s of
  5.1 s importtime wall; no single heavy library — PIL/numpy/chroma/
  torch already lazy; httpx+rich ~260 ms via providers). A field-cache
  key optimisation (direct attribute tuple instead of asdict+freeze)
  was A/B'd interleaved 3 pairs: CPU median 4.013 s old vs 4.077 s
  new — **measured, not landed** (reverted).
- **Document compare hangs**: char-level `SequenceMatcher.ratio()` —
  20 KB docs 0.88 s CPU, 100 KB docs never finished (>60 s), although
  the cap allows 2M chars per document. Section overlap rebuilt every
  B section's word set for every A section.
- **Entity extraction quadratic**: the e-mail regex copy in
  `document_capability` missed the P17 lookbehind fix (50k run with no
  `@` = 2.9 s) and `unique()` was an O(n²) list scan (10k unique
  e-mails = 0.73 s).
- **MCP stdio pump fragile**: asyncio's default 64 KiB line limit
  killed the pump (and every pending request) on any larger tool
  result; a non-object JSON message, unhashable id, non-object error
  or deeply-nested line crashed it the same way. Garbage
  tools/list / tools/call shapes crashed with AttributeError. A server
  that stops reading stdin hung the send forever (timeout covered
  only the reply wait).
- **Disk-full data loss**: hunk-reject, snapshot-restore and
  memory-note merge overwrote the user's file in place
  (`write_text`/`write_bytes` truncate first) — a disk-full mid-write
  destroyed the only copy, and note merge then deleted the duplicates.
  Note listing read every note whole (one huge/corrupt note could blow
  memory or crash the listing with UnicodeDecodeError).
- **Code-graph cache unbounded**: one graph (≤500 files of symbols)
  per root kept forever — RSS growth on a long-lived weak laptop.

## Findings fixed (failing-first: 10 of 13 new tests failed pre-fix)

1. **Document compare bounded** (`document_capability`): exact char
   ratio kept for pairs ≤16,000 combined chars (identical values,
   pinned); larger pairs use linear word-3-gram Dice (identical=1.0,
   disjoint≈0, 10%-edited=0.975), reported honestly as
   `similarity_method` (`exact`/`word-shingles`, additive field).
   Kill switch `SANGAM_DOC_COMPARE_EXACT=1` forces exact at any size.
   After: 20 KB pair 0.88 s → 0.010 s; 205 KB pair >60 s → 0.092 s;
   1.5 MB pair 0.60 s. Section overlap: word sets precomputed +
   inverted index + repeated-section memo, output identical incl.
   tie-breaking (pinned fixture); 500 identical sections 2.2 s →
   0.18 s for the whole compare.
2. **Entity extraction linear**: e-mail pattern anchored with the
   P17 lookbehind (same matches), unique via set with first-seen
   order preserved. After: 50k run 2.9 s → 0.004 s; 30k unique
   e-mails 0.072 s.
3. **MCP client survives weak servers** (`mcp/client`): stdio line
   limit 8 MiB (300 KB tool result now works end-to-end against a
   real subprocess); corrupt/deep/non-object lines skipped, pump
   keeps dispatching; non-object errors and garbage
   tools/list/tools/call shapes are honest `MCPError`s; send drain
   bounded by the request timeout; HTTP deep-JSON caught.
4. **Atomic overwrite** (`json_store.atomic_write_bytes/text`):
   tmp+fsync+replace+dir-fsync, original intact on failure, tmp
   cleaned, permission bits preserved, symlink written through.
   Wired into hunk-reject, snapshot-restore (the recovery path) and
   memory-note merge (duplicates deleted only after a durable
   keeper). Note listing reads a bounded 256K-char head and degrades
   undecodable bytes per-note; corrupt notes are skipped by merge,
   never deleted.
5. **Code-graph cache bounded LRU** (`code_graph`): default 8 roots,
   `SANGAM_CODE_GRAPH_CACHE_MAX` overrides (0 = unbounded, the old
   behaviour, as kill switch). Evicted roots rebuild on next use,
   exactly like a cold start; fresh hits touch the LRU.

## Evidence

- New `tests/test_p18_perf_stress.py` 13 tests (10 failing-first,
  2 guard fixtures passed pre-fix, 1 large-compare deselected pre-fix
  because it hangs — that hang is the measured bug): compare
  bounded/sensible/exact-small/kill-switch, section-overlap exact
  fixture, entity timing bounds + order, MCP pump survival, garbage
  shapes, real-subprocess 300 KB result, atomic-write failure/mode/
  symlink, snapshot-restore + note-merge disk-full, bounded note
  listing, code-graph LRU bound.
- Neighbours isolated, all green: p18 + document-capability + mcp +
  json-store-race + code-graph-off-loop **64 passed**; p4-e1 restore
  + batch9 memory + deep-codegraph + p17-perf **69 passed**.
- Ruff: new test file clean; touched backend files at pre-existing
  backlog counts (one new TID252 relative-import in markdown_notes,
  same pattern as every sibling memory module).

## Honest leftovers

- Large-document similarity is now a shingle Dice, not the exact char
  ratio — values differ from the old (hanging) computation above
  16,000 combined chars; method is stated in the response and the
  kill switch restores exact. Compare still runs on the event loop
  in its route (≤~0.6 s CPU at the 1.5 MB scale, was unbounded).
- Cold start remains breadth-bound ~4 s CPU; the one measured
  micro-optimisation did not win and was reverted. httpx/rich
  (~260 ms) stay eager via providers — deferring them is a wide
  provider-module change for a later batch.
- MCP single-line cap is 8 MiB; a larger tool result still fails the
  pending request honestly rather than streaming.
- Other in-place overwrites remain (avatar, media sidecar, design
  contracts, gateway config, skills state) — the atomic helper now
  exists; wiring the rest is follow-up, not done here.
- No browser probe (subagent has no live browser); nothing
  frontend-facing changed.
