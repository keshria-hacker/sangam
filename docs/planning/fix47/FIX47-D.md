# FIX47-D — speed/performance/memory (worker D)

Phases stopped, no new features, no push/ZIP. Base `f9cb3a04`.
Branch `fix47-d`, worktree `~/workspace/sangam-fix47-d`.
Chat streaming/speed/mobile protected: no composer/chat-path
change; the one eager JS change (sidebar) rides inside the
first-load saving.

Hunt: first-load dead/lazy, heavy list endpoints, poll
fingerprints/304, N+1 await-in-loop (AST audit of routes —
remaining loops are chunked batches, retries, streams, or
already batched), event-loop blocking (sync subprocess/sleep
sites are threadpool/background paths), unbounded registries
(cancelled sets, session stores, caches, lock dicts, frontend
intent maps all already bounded/TTL'd in earlier rounds;
composer drafts deliberately unbounded — never lose a typed
prompt), DOM duplication.

## Defects fixed (6 groups)

Bench: seeded rows, catalogue probe faked at 50 ms, throttled
VM — catalogue-round counts and payload bytes are the stable
evidence, ms relative.

1. **First load 453,823 B gz -> 453,680** (budget 455,000
   unchanged, 1,320 B headroom; seam must re-measure after
   merging parallel workers). 43 dead CSS rules + 1 pruned
   selector: legacy agent/ca step twins of the live rl- runlog,
   insp-prov family, team-specialist/meta/output,
   provider-health variants, sg-preset-swatches, sg-quick-mix
   (+label), sg-skel-cards, reasoning-unsupported, tool-off,
   run-error, shortcuts-body, flex-row-gap, gateway status
   colours, rl-tool-name, chat-messages selector. Zero token
   references in JS/HTML/Python/tests and no dynamic
   construction (token-boundary scan; substring matches like
   agent-steps/team-specialists verified live). Dynamic
   families kept (hljs-/wf-node-/doc-/cat-/badge/inv-/hunk-/
   lib-risk-/email-badge- and vendor-DOM classes). No dead
   eager JS exports found (all remaining are used in-file or
   test-pinned module API). Pins updated (fix21/45/46/46f/46g/
   46h/46k).
2. **Monitor poll probed every provider twice per tick.**
   The 5 s team/crew monitor called `default_model_id` (its
   own `list_models` round: HTTP per linked provider + Ollama)
   and then `list_models` again for context windows — 6 polls
   = 12 catalogue rounds (~1,299 ms bench) to earn a 304. One
   cached snapshot (default + windows, 30 s fresh = the
   GET /models window, bounded 8 users, failed probe not
   cached) serves both monitors: 6 polls = 1 round (~182 ms).
   Rows still read live every poll (state/tokens never stale);
   a key added mid-window shows in context % within 30 s.
   `default_model_id(models=...)` derives from a fetched
   catalogue (role-default lookup unchanged).
3. **Goal-artifact list shipped checkpoints/evidence whole.**
   50 artifacts: 1,092,155 B payload, parsed per row. Light
   columns + SQL counts (`json_valid`-guarded; corrupt blob
   counts 0, matching the detail fallback): 33,905 B.
   Checkpoints/evidence omitted, not emptied; detail, export
   and create still whole.
4. **Gateway alias save probed the catalogue per alias.**
   Validating 10 aliases = 10 `list_models` rounds (~999 ms
   bench); the gateway model list probed twice (catalogue +
   default). One shared resolution context per batch
   (aliases/catalogue/agents/workspaces/combos memoised):
   10 aliases = 1 round (~84 ms), model list = 1. Refusal
   still names the offending alias; single resolves unchanged.
5. **Delegated-runs poll hauled every error to earn its 304.**
   20 runs x 50 KB error: 1,002,920 B body, ~3.9 MB peak per
   unchanged tick. Light fingerprint first when a validator is
   presented (scalars + length/head/tail of title/model/error;
   first poll stays one query, ETag derived from the same
   fields): unchanged 304/0 B at ~160 KB peak, changed serves
   the identical body, plain callers keep the plain dict.
6. **Sidebar rebuilt the whole chat list when identical.**
   Turn end / title update / list reload re-created hundreds
   of rows and listeners, churning DOM and focus. A render
   fingerprint over every shown input (query, filters, status,
   active chat, pins, cursor, day bucket, row fields) skips
   the rebuild; focus and inline rename survive. Eager cost
   inside group 1's saving.

## Tests

- New `tests/test_fix47_d.py` (5 tests): first-load budget +
  strictly below round start + dead CSS gone + live/dynamic
  kept + sidebar fingerprint present; monitor 6 polls = 1
  catalogue round with rows/context identical; goal list
  light (counts, corrupt=0, foreign excluded) + detail whole;
  gateway 10 aliases = 1 round + bad alias named + model list
  1 round; delegated first/304/plain/changed-identical.
- Pin updates: first-load exact 453,680 in fix21/45/46/46f/
  46g/46h/46k; `fake_default(..., models=None)` in fix11 +
  p7_4 gateway (new keyword), monitor cache reset in fix11.
- Isolated (`/dev/shm/sangam-fix47d`, cached embeddings):
  fix47_d + fix11 monitor + p3_31 monitor + p3_65 goal
  10 passed; p7_4 gateway alias/model 5 passed; fix33/30
  sidebar/history 1 passed; fix46/45/21 first-load sets
  18 passed with the one fix47 substring assertion since
  fixed and re-proven in the 10-pass run.
- Wider fix11 + p3_31 + p3_65 run hit /dev/shm exhaustion
  (Errno 28, parallel workers sharing 800 MB) with 14
  failures incl. pre-existing stale fix11 first-load pin
  (448,600 vs base 453,823); targeted re-runs above are the
  evidence, not that run.
- Edited JS node --check green; CSS braces balanced
  (3,686/3,686).

## Honest remaining

- First-load headroom is 1,320 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure
  and trim/lazy, never raise. Remaining dead-name CSS classes
  are dynamic families or test-pinned and were kept on
  purpose; `.agent-result`/`.ca-result`/`.provider-health`
  bases kept (test-pinned, owner transparent-output order).
- Monitor context %/default can lag a provider-key change by
  up to 30 s (the /models fresh window); rows/tokens are live.
- Delegated fingerprint trusts length + head/tail of text
  columns (FIX45-D precedent): a same-length, same-head/tail
  middle edit would answer one stale 304 and self-heal on the
  next row change.
- Goal-artifact list no longer carries checkpoints/evidence
  (no screen consumer; detail/export whole). Diary/life/
  quick-note bodies still ship whole — their cards display
  them whole.
- Bench times on this throttled VM vary widely; round counts
  and payload/peak bytes are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here
  is claimed perfect or zero-defect.
