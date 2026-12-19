# FIX20-SPEED — speed / performance / memory (worker)

Base `1ef1161f` (fix19 seam), branch `fix20-speed`, worktree
`sangam-fix20-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS/JS change. First-load pin unchanged 447,293 B gz,
budget 455,000 unchanged.

## Defect groups (7)

Seeded probes on the throttled VM (load ~3-4 from parallel
workers, so timings are relative; query counts and bytes hauled
are exact), median of 9 unless noted; payloads pinned identical
by `tests/test_fix20_speed.py`.

1. **Engineering list N+1.** `GET /engineering` asked
   `list_stages` once per pipeline: 100 pipelines = **101
   queries, ~112 ms → 2 queries, ~15 ms** with one batched
   `list_stages_for` IN query, same per-pipeline position order.
2. **Published-pages list + revoke-all + text direction.**
   `GET /distribution/pages` loaded every full snapshot (200 x
   50 KB seeded) to read the first 20,000 chars for `dir`:
   light columns + `substr(content,1,20000)` in SQL.
   `text_direction` itself was a per-character Python loop
   (~13.7 ms per 20k sample, run per page on the event loop) —
   same counts via C-level `map(str.isalpha, ...)` + RTL regex
   (**13.7 → 0.44 ms** Latin, 7.3 → 2.8 ms Urdu; equivalence
   pinned over fixed + 200 randomised cases). List total
   **~2,770 → ~369 ms** median. Revoke-all loaded every live
   page/widget whole, unbounded, to set two fields — now one
   conditional UPDATE each, rowcount = revoked count.
3. **Skill-graph / registry-freshness hauled system prompts.**
   Both loaded full `CustomAgent` (+ bindings) rows for
   id/name/skill_names (200 agents x 20 KB prompts seeded).
   Light columns now; test asserts no statement selects
   `system_prompt`.
4. **Calibration loaded + parsed everything.**
   `GET /decisions/calibration` loaded every `DecisionRecord`
   whole (question + three JSON blobs) and `decision_to_dict`
   parsed all of it, for engine/outcome/abstained/verdict
   counts: 5,000 seeded **~1,299 → ~80 ms** with SQL grouped
   counts carrying `_count` weights into `calibration_summary`
   (weighted == expanded pinned; summary byte-identical).
5. **Life summary hauled every note.** Unbounded full rows
   (5,000 x 2 KB notes) for capped shown lists (20/20/50):
   **~1,098 → ~275 ms** with light columns (no note) through
   the unchanged `summarise`, then one IN query patches the
   shown entries' notes. Summary identical to full-row version.
6. **Startup reconciles: one UPDATE per stale row.** Backup
   (also full-entity load), durable-task, and agent-run
   reconciles: 200 stale = **201 queries each → 1 conditional
   UPDATE each** (~494/~399/~209 ms → ~9/~8/~3 ms). Guard
   predicates preserved in the UPDATE itself (P37/P38-STRESS);
   fresh rows untouched, counts identical.
7. **Response cache not byte-bounded; stats map unbounded.**
   Exact-match cache was count-bounded (256) but each entry
   holds a full reply (text + events): now also bounded to
   16 MiB total stored bytes (gateway FIX19 precedent), oldest
   evicted first, single over-cap reply not stored, replace/
   invalidate/expire byte accounting pinned. Per-owner stats
   map is now a 512-entry LRU (2,000 owners → 512).

## Hunted, already sound (no change)

Polls (data-analysis 1 s, motion 2 s, runs/teams 5 s, telling,
settings 30 s) ETag/304 + hidden-tab skip + in-flight guards;
registries/caches otherwise count/byte/LRU-bounded (spot-checked
the full module-level dict inventory again); first-load eager
graph 47 files — remaining lazy candidates (http-banner,
document_drafts) are deliberately eager (LAN security banner at
init; draft-recovery init race), served bytes already
comment-stripped, pin is source-gz conservative and unchanged.

Deliberately not done: media-jobs list trim (fix19 reasoning
stands); workflow/automation/agent lists return their
definition/config/prompt payloads (the payload is the feature);
life export/import completeness (recovery copy).

## Tests

- `tests/test_fix20_speed.py` 9 passed — isolated
  `--cached-embeddings --scratch-dir /dev/shm/sangam-fix20-speed`.
- Neighbours isolated: fix19-speed + typed-decisions +
  context-efficiency + life + agent-depth + deep-pipeline +
  everyday 102 passed (with fix20); backup/durable/reconcile
  filtered 16 passed. Ruff: touched files back to base count
  (235 pre-existing), test file clean.

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9-20 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  two-row breadth unchanged (UI workers).
- Pages list still substr-hauls 20k chars/page for direction
  (exact-ratio contract); life summary still scans all light
  rows (exact counts/money contract).
- 4 Partials stay Partial; wake word not shipped.
