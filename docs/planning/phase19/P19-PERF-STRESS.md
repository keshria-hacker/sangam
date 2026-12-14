# P19-PERF-STRESS — performance measured + stress/edge (Phase 19)

Branch `phase19/perf`, base `cf2ca44a`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/merge.
No route/table/Alembic/frontend change; first-load untouched.
Shared machine, so CPU medians/times are quoted, not wall times.

## Profiled first (seeded, before)

- **Summarize hang**: a valid 1.9M-char document with no sentence
  breaks (log dump / minified text / heading lines) never finished
  (>50 s, killed): one giant "sentence" meant each 200k chunk
  summarised to itself and the chunk summaries re-combined to ~the
  same size, recursing without shrinking. A 190k one-sentence doc
  returned a 190k-char "summary". Same root cause gave synthesis a
  637k-char "answer" for a 10,000-heading document.
- **Compare section overlap quadratic**: sections sharing common
  words but each with a unique word (P18 memo misses): 500 sections
  0.13 s, 1,000 0.53 s, 2,000 1.96 s, 4,000 (258k chars) 7.67 s CPU;
  a 2M-char pair extrapolates to minutes — on the event loop.
- **Report refused valid documents**: two 1.8M-char documents failed
  because the executive summary summarised the raw 3.6M concatenation
  against the 2M per-document cap. Key facts rode the response
  unbounded (50k e-mails whole).
- **Synthesis uncapped**: a 5M-char file was accepted (no size check
  in the engine; the route's file_id path skipped the cap too).
  Section lookup re-split the document per citation.
- **Extract rescans**: 50 fields on 1.8M chars = 2.6 s CPU
  (splitlines + lowercasing per field, plus 50 identical whole-text
  regex scans for same-type fields).
- **Event loop**: all six document routes ran 0.2–0.7 s of CPU inline.
- **Atomic overwrites (P18 leftover)**: avatar upload deleted the
  existing photo *before* writing the new one; media sidecar, design
  contracts, gateway config, extension state and skill-pack state
  overwrote in place.
- **Segmentation unguarded**: `segment_document` bypassed
  document.py's PDF page cap, extracted-char cap and DOCX zip guard.
- **Cold start** re-measured: `import backend.api` 4.07–6.33 s CPU,
  RSS ~145 MB, breadth-bound as recorded; no measured win available
  in this batch's scope, nothing landed for it.

## Findings fixed (failing-first)

1. **Sentence pieces capped** at 2,000 chars (word boundary, hard
   split for one giant token; pieces stay verbatim substrings modulo
   existing whitespace normalisation). Chunk summaries now always
   shrink. After: nospace 1.9M hang → 0.049 s, summary ~10k;
   repeat-word 1.9M → 0.25 s; synthesis answer 637k → ~6k.
2. **Section overlap bounded**: exact P18 algorithm under a work
   budget (sum dfA·dfB ≤ 4M increments, identical rows/tie-breaking);
   above it, candidates from rare words (df ≤ 32) + exact word-set
   match + common-word group representatives, each scored with its
   true Jaccard, method stated as `section_overlap_method`
   (`exact`/`bounded`), rows capped at 1,000 with
   `section_overlap_count`. After: 4,000 sections 7.67 s → 0.14 s
   (identical docs still overlap 1.0, correct best matches);
   15,000 sections (983k chars) 0.79 s.
3. **Report**: executive summary from per-document summaries when
   the concatenation exceeds the cap (small-report output unchanged);
   key facts capped at 100/kind with `key_fact_counts`. Two 1.8M
   documents now report in 1.39 s instead of erroring.
4. **Synthesis**: per-file 2M cap enforced in engine and route;
   sections split once per file.
5. **Extract**: lines/lowered precomputed once; whole-text first
   match cached per field type (semantics identical). 50 fields
   2.6 s → 0.17 s CPU.
6. **Routes off the event loop**: all six document endpoints via
   `asyncio.to_thread` (heartbeat-lag test: 0.4 s engine call no
   longer stalls the loop).
7. **Atomic overwrites wired**: avatar (write-new-then-delete-old),
   media file + sidecar, design contract create/transform, gateway
   config, extension state, skill-pack state — via the P18
   `atomic_write_*` helper.
8. **Segmentation guards**: 1,000-page PDF cap, 2M-char total cap
   (honest refusal), DOCX zip guard.

## Evidence

- New `tests/test_p19_perf_stress.py` 12 tests (failing-first:
  giant-sentence summary, hang and quadratic measured pre-fix;
  report/synthesize/extract/event-loop/avatar/gateway/segment
  assertions failed pre-fix).
- Neighbours isolated: p19 + document-capability + p18 + p17
  55 passed (3 /dev/shm-full artifacts re-run green standalone,
  3 passed); avatar/media/design/extensions/gateway neighbours
  84 passed.
- Ruff: new test file clean; touched backend files carry the
  pre-existing backlog pattern (relative-import/lazy-import counts
  rise only by the new atomic/lazy imports, same as siblings).

## Honest leftovers

- Bounded section overlap searches a candidate set, not every pair;
  reported overlaps are true Jaccards for the named section, but an
  exotic best match sharing only common words in a never-represented
  combination can be missed. Method + row count are stated.
- Sentence pieces over 2,000 chars are split, so compare/synthesis
  "sentences" for break-less text are pieces, not linguistic
  sentences (verbatim substrings, bounded).
- Cold start remains breadth-bound ~4 s CPU; httpx/rich eager via
  providers (recorded). MCP 8 MiB single-line cap stands.
- Remaining in-place overwrites exist elsewhere (skills
  audit/versioning, instincts, learnings, image overlays, browser
  replay); the helper is wired into the user-facing state files
  named in P18's leftover list.
- Extraction still has no JS rendering and PDF tables are not
  reconstructed (recorded, unchanged). No browser probe (subagent
  has no live browser); nothing frontend-facing changed.
