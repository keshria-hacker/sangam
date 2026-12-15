# P24-PERF-STRESS — user-regex hangs, zip sniff bomb, quadratics (Phase 24)

Branch `phase24/perf`, base `362c93cc` (Phase 23 complete).
Counts unchanged: 729 / 4 / 0. Language held, flagged decisions
untouched, no push/packaging/merge. No route/tool/table/Alembic/
frontend change (first-load untouched; one additive `truncated`
field on code-graph find-all). Shared machine, so CPU times are
quoted, not wall times, except bounded-regex budgets.

## Profiled first (before)

- **Cold start**: re-profiled (`-X importtime`), still breadth-bound
  (`backend.main` cumulative ~23.2 s importtime units under heavy
  contention; `backend.api` dominates, no new repeat found). No
  cold-start claim this batch; lazy-route architecture remains the
  only real lever (P23 leftover stands).
- **Inlet-filter regex hang**: declarative filters run on every user
  message before it leaves for a provider. The save-time
  catastrophic check is crude: `(a|aa)+$` (22/26/30 chars:
  0.014/0.10/0.49 s CPU, exponential) and `(\w+\s?)*$` (22 chars:
  0.69 s) both validate and hang `apply_filters`. An invalid
  replacement (`\9` for a one-group pattern) also validated, then
  crashed every apply — which the chat path swallows, sending the
  message unredacted. A zero-width pattern with a 100-char
  replacement expanded 20,000 chars to 2,020,000.
- **Code-graph find-all**: user/agent regex ran unbounded over
  every symbol with unbounded results. `(a+)+$` on 5 symbols with
  20-char names: 1.26 s CPU; 24 chars: >29 s (killed). Pattern had
  `min_length=1` and no maximum.
- **RAG separator chunking**: user separator regex split a whole
  document unbounded: `(a|aa)+$` at 20/24/28/32 chars of text:
  0.004/0.028/0.183/1.31 s CPU.
- **ODS sniff zip bomb**: `spreadsheet._is_ods` read the whole
  `mimetype` member before `import_ods`'s zip-bomb guard ran. A
  48,823-byte file declaring a 50 MB mimetype cost 0.283 s CPU and
  131.2 MB peak traced memory just to answer "is this ODS?".
- **Reflection consolidation quadratic**: pairwise fresh
  `SequenceMatcher` per record pair, re-stripping kept contents per
  comparison. 100/200/400 records (~210-char contents):
  1.20/4.24/17.26 s CPU.
- **Auto-routing sort quadratic**: every strategy's sort key
  appended `rows.index(row)` — an O(n) dict-equality scan per row.
  5,000 rows: 0.45 s CPU (least-used), 0.53 s (headroom).

## Findings fixed (failing-first)

1. **Bounded regex sub/split/search-many** (`resource_limits`):
   `user_regex_sub`, `user_regex_split`, `user_regex_search_many`
   join search/find-all under the same contract (the `regex`
   engine's real timeout when installed, else stdlib `re` on a
   daemon thread abandoned at the 2 s budget; one overall deadline
   for search-many, not per text). `user_regex_sub` builds match
   by match so an expansion cap aborts before allocating.
   300-case fuzz vs `re.subn` identical (incl. empty matches).
2. **Inlet filters bounded**: regex filters apply through
   `user_regex_sub` with an output cap of
   `max(4×len, len+10,000)`; a runaway pattern now raises
   `DeclarativeExtError` within the budget (measured ~4.1 s wall
   under contention for a 40-char hostile message that previously
   hung) instead of hanging Sangam. Replacement templates are
   validated at save (`\9` refused with a plain message; valid
   `\1` still saves and applies). Honesty note: the chat path
   still swallows filter failures by design ("filters never break
   a call"), so a timed-out filter sends unredacted rather than
   blocking chat — unchanged policy, now bounded in time and
   impossible to trigger via an invalid replacement.
3. **Code-graph find-all bounded + capped**: whole scan under one
   deadline, pattern length capped by the shared 1,000-char bound,
   results cap at 500 with `truncated: true` when more exist
   (`count` is the returned count — previously it could return
   every symbol in the graph). Invalid-pattern error wording
   preserved (`Invalid regex: …` pin intact).
4. **RAG separator bounded**: split through `user_regex_split`;
   a catastrophic separator falls back to paragraph chunking
   within the budget, exactly like an invalid pattern (the
   existing contract). Normal splits unchanged (pinned by test).
5. **ODS sniff prefix read**: `_is_ods` reads 128 bytes of the
   mimetype member (the real one is 46). Bomb file now:
   0.002 s CPU, 0.14 MB peak (was 0.283 s / 131.2 MB); real ODS
   still detected (pinned).
6. **Reflection exact pruning**: length bound
   (`ratio ≤ 2·min/(la+lb)`), `quick_ratio` upper bound, matcher
   reuse (seq2 index built once per target), kept contents
   stripped once, triage contents/token pass shared. 400 records:
   17.26 → **4.76 s CPU**; decisions identical (500-case fuzz vs
   plain ratio, near-duplicate merge pinned). Still O(n²) pairs —
   a shingle candidate index is the next lever if memory counts
   grow into the thousands; not attempted to keep decisions exact.
7. **Auto-routing stable sort**: dropped `rows.index(row)` from
   all strategy keys; `sorted` stability already keeps written
   order within a tier (duplicate-equal rows shared one index
   anyway, so output is identical). 5,000 rows: 0.45 → **0.001 s
   CPU** (least-used), headroom 0.003 s; order pinned by test.

## Evidence

- New `tests/test_p24_perf_stress.py` 11 tests (failing-first:
  5 failed / 2 guards passed pre-fix in-suite; the catastrophic
  and scale cases were measured manually pre-fix since they hang
  or take minutes on base).
- Neighbours isolated (`--scratch-dir /dev/shm/p24perf`): new +
  P23/P22 perf + deep codegraph + stab7 + P8 ext1 + P7 auto-routing
  + performance cluster + RAG: **219 passed, 3 failed** — the 3
  (stab7 memory-claim, 2 RAG integration) fail identically on a
  clean base worktree at `362c93cc` in this environment (embedding
  provider unreachable), proven pre-existing, not this batch.
  Deep knowledge + P21/P22 office + P23 RAG extract + P21 perf:
  **54 passed**.
- Ruff: new test file clean; every touched backend file at or
  below its base error count.

## Honest leftovers

- Cold start remains breadth-bound; lazy-route architecture not
  attempted.
- Inlet-filter timeout still sends unredacted (chat-path swallow
  policy unchanged — see finding 2). Making it fail closed is a
  product decision, not a perf fix.
- Reflection consolidation is still pairwise; exact pruning gives
  ~3.6×, not linear.
- Bounded-regex fallback (no `regex` engine installed) abandons a
  daemon thread that keeps burning CPU — the pre-existing honest
  cost, now shared by sub/split/search-many.
- No browser probe (subagent has no live browser); no frontend
  change in this batch.
