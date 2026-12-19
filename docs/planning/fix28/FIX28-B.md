# FIX28-B — backend speed/performance/memory (worker B)

Base `cae3ac40` (fix27 seam), branch `fix28-b`, worktree
`sangam-fix28-b`. Phases stopped, no new features, no push/ZIP.
6 defect groups fixed, regression tests in
`tests/test_fix28_backend.py` (7 tests). Timings on the throttled
VM under parallel workers — relative only; seeded bench, same
data before/after.

## Groups

1. **Notebook context hauled full texts it then discarded**
   (`notebooks_routes.py`): `_context_entries` fetched every
   source's full text first — for summary sources with a stored
   summary that meant hauling the whole extracted text and, with
   a query, running RAG chunk retrieval per file source, then
   throwing it away; full sources hauled whole extracted
   texts/chat transcripts for a token-budgeted head (default
   8,000 tokens ≈ 32 KB kept); every note was loaded whole
   although notes past the budget are only listed omitted.
   Bench (20 summary sources over 200 KB files + 50 notes ×
   100 KB, budget 8,000): **179.5 ms / 22 queries → 14.5 ms /
   3 queries**. Now summary-with-summary skips the fetch,
   summary fallback fetches a 500-char prefix, full sources
   fetch the remaining-budget prefix (`substr` in SQL, chat
   transcripts stream and stop), notes fetch SQL lengths first
   and content only for notes that can still contribute.
   `_full_source_text(prefix_chars=…)` returns the exact prefix
   with unchanged availability notes; default-transforms also
   use it (only 12,000 chars were ever used). Entries are
   byte-identical — differential test vs the old algorithm at
   budgets 0/1/10/100/8,000/100,000 over summary/full/excluded/
   unavailable file/chat/note/url sources.
2. **Media history parsed 1,000 JSON blobs for any limit**
   (`conn2_routes.py`): 500 jobs + 500 owned rows fetched and
   input/result JSON parsed, then filtered/sorted/sliced in
   Python. Bench (500 jobs × 20 KB result, limit 20):
   **53.7 ms → 11.6 ms** (queries 2 → 4: two capped count
   subqueries replace the parse-everything count). Without a
   text needle, kind/status now filter in SQL and only `limit`
   rows per source are fetched/parsed (the merged top-`limit`
   can draw at most `limit` from either newest-first source;
   merge sort is stable). `count` keeps its exact old meaning
   (filtered, capped at 500 per source). A needle still needs
   every title and keeps the old path unchanged.
3. **Data-analysis run list unbounded**
   (`data_analysis_routes.py`): steps/method/result JSON hauled
   and parsed for every run ever made. Bench (500 runs × 20 KB
   result): **78.7 ms → 15.5 ms**. Bounded newest 100,
   `?limit=` up to 500 — the workflow/media run-list precedent.
4. **Hunt-campaign list hauled `report_json`**
   (`hunt_campaign_routes.py`): full entities for a list that
   shows id/name/scope/status/stage/run. Bench (200 campaigns ×
   100 KB report): **72.4 ms → 5.7 ms**. Light columns, output
   identical (statement-capture test pins `report_json` out of
   the SELECT).
5. **Agent routing hydrated every agent whole**
   (`agents_routes.py`): route + dry-run ran `agent_to_dict`
   over all agents — `system_prompt` (Text) and tool lists
   hauled/parsed to score name/description/tags/skills/prompts.
   Bench (200 agents × 50 KB prompt): **29.8 ms → 10.3 ms**.
   Light candidate columns with `agent_to_dict`'s exact list
   parsing for the scored fields (suggestions identical,
   differential-tested); dry-run fetches only the chosen
   agent's preview fields. A corrupt `tool_names` no longer
   breaks routing (it was never scored).
6. **Workflow list hauled webhook token + secret**
   (`workflows_routes.py`): full entities to show
   `webhook_token_set: bool`. Light columns + SQL boolean;
   secret/token never leave the DB on list loads. Output
   identical for token set/empty/NULL.

## Verification

- `tests/test_fix28_backend.py`: **7 passed** (isolated,
  `--cached-embeddings --scratch-dir /dev/shm/sangam-fix28b`).
- Neighbours isolated: data-analysis **17 passed**, hunt
  **60 passed**, agent2-depth + fix28 **12 passed**,
  fix4-security passed inside a hunt+fix4 run (77 passed).
  Notebook-picker / legacy-chat-source / conn2 neighbours
  could not complete: every failure seen across repeated
  retries was `sqlite3.OperationalError: database or disk is
  full` on `/dev/shm` under parallel round-28 workers, in
  fixture setup (13 passed in the last contended run) — none
  in the touched code paths. Seam should re-run those three
  files when `/dev/shm` is quiet.
- Ruff clean on the new test file; touched modules carry
  pre-existing findings, unchanged in kind.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–28 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  breadth unchanged (UI workers).
- Media-history needle search still scans the 500+500 window
  in Python (title is derived from input JSON; SQL pushdown
  would change unicode/prompt-shape semantics).
- Security-run and other config-object lists (workflows,
  automations, projects, agents) stay unbounded by design —
  bounding them could hide a pending/owned item from its UI;
  their per-row payloads are the shown fields.
- 4 Partials stay Partial; wake word not shipped.
