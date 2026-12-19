# FIX48-D — speed/performance/memory (worker D)

Phases stopped, no new features, no push/ZIP. Base `aad45942`.
Branch `fix48-d`, worktree `~/workspace/sangam-fix48-d`.
Chat streaming/speed/mobile protected: no composer/chat-path
change; every JS change is in a lazy module, so the first-load
saving below is pure dead-CSS trim.

Hunt: first-load dead/lazy (class/id/custom-property token scan
over JS/HTML/Python/tests + surfaces.css; eager export/import
scan — all live), heavy list endpoints (AST scan of GET routes
selecting whole entities), poll fingerprints/304 (every
setInterval/setTimeout poller), N+1 await-in-loop (AST audit —
remaining loops are chunked batches, retries, streams, fixed
tuples, or already cached/batched), unbounded registries
(backend dicts and frontend Maps/Sets audited — already
bounded/TTL'd except group 6; composer drafts deliberately
unbounded, never lose a typed prompt), DOM duplication.

## Defects fixed (6 groups)

Bench: seeded rows on the throttled VM — payload bytes and
tracemalloc peak are the stable evidence, ms relative.

1. **First load 454,889 B gz -> 454,512** (budget 455,000
   unchanged, 488 B headroom; seam must re-measure after
   merging parallel workers). Dead CSS only: studio-preview
   card/muted/bubble (the preview renders user/reply/composer/
   code/badge only), the has-line-highlights/.hljs-ln block
   (nothing adds the class and no line-numbers plugin ships;
   the live gutter is .code-line-number), #tokenDropdown (no
   such element anywhere), and --surface-page /
   --hljs-meta / --hljs-doctag definitions (no var() consumer
   in either sheet or JS). Dynamic families kept deliberately
   (cat-/doc-/hljs-/wf-node-/hunk-/lib-risk-/email-badge- and
   vendor-DOM .task-list-item from marked). Exact-duplicate
   rules in the same media context were audited and kept:
   each is a deliberate cascade re-assertion after an
   intervening override. Pins updated (fix21/45/46/46f/46g/
   46h/46k/47 exact size; fix19 line-number pin repointed at
   the live gutter; fix25 muted-preview pin now asserts the
   dead rule is gone).
2. **Trigger list shipped every config whole.** 100 triggers
   with 25 KB configs: 2,535,794 B payload, ~5.2 MB peak,
   hauled/parsed/shipped plus the webhook token hash, for
   cards showing the first 50 with task[:60]. Light columns +
   SQL task_preview (exact 60 chars, text-typed only; corrupt
   or non-text config previews empty): 38,694 B, ~291 KB peak.
   `config` is omitted, not truncated — a truncated config PUT
   back would silently shrink the stored task — so the
   toggle and edit paths now load the chosen trigger whole
   from the detail route first (edit refuses to open if that
   load fails). Detail/create/update unchanged.
3. **Integration list hauled secret ciphertext to answer a
   boolean.** 100 rows x 20 KB ciphertext: ~2.2 MB peak for a
   24,298 B payload. `secret_set` is computed in SQL and the
   ciphertext never leaves SQLite on a list load; payload
   byte-identical, peak ~176 KB.
4. **Studio generation poll was the lone unconditional
   media-job poller** (media watchJob and motion already send
   validators; the backend fingerprint landed in FIX45-D).
   Every 3 s it re-downloaded the whole job and rewrote the
   result DOM. ETag/304 now: an unchanged tick is 0 B with
   no DOM rewrite; a changed poll (progress/status/result)
   serves and renders exactly as before.
5. **Devices pairing poll rebuilt identical lists.** The
   3 s/15 s poll re-created every pairing/paired row and its
   listeners on every identical answer, dropping focus from
   Approve/Revoke buttons. Render fingerprints over every
   shown field skip the rebuild; write-state disabling still
   syncs on the surviving buttons.
6. **Voice announced-approvals set was unbounded** for a
   session's life. Capped at 512, oldest evicted (the
   telling-spoken precedent); only recent approvals can be
   re-offered and the approval card remains the backstop.

## Tests

- New `tests/test_fix48_d_speed.py` (3 tests): first-load
  budget + strictly below round start + dead CSS gone +
  live/dynamic kept; seeded trigger/integration lists light
  (preview exact, corrupt/non-text empty, foreign excluded,
  detail whole, secret_set true/empty/none) + frontend
  preview/detail-fetch wiring; studio conditional wiring +
  devices fingerprints + voice bound + seeded media-job
  first/304 poll.
- Pin updates: first-load exact 454,512 in fix21/45/46/46f/
  46g/46h/46k/47; fix19/fix25 dead-CSS pins repointed.
- Isolated (`/dev/shm/s48d` scratch, cached venv):
  fix48_d + fix47_d + fix19/fix25/fix21 pins 11 passed;
  fix45/46/46f/46g/46h/46k first-load 6 passed;
  p3_3 guardrails + p3_29 integrations 112 passed, 1 failed
  (test_run_agent_blocks_destructive_under_automatic expects
  'Blocked by shell guard', code_agent answers 'Denied by
  policy' first — pre-existing at base aad45942, untouched by
  this branch; the command is still blocked and never runs).
- Edited JS node --check green (automations/ui, media/studio,
  settings/devices, voice/session); CSS braces balanced
  (3,689/3,689).

## Honest remaining

- First-load headroom is 488 B; parallel workers' eager
  additions can re-break the budget — seam must re-measure
  and trim/lazy, never raise. Remaining dead-name CSS classes
  are dynamic families or vendor DOM and were kept on
  purpose. `--glass-bg` and `--code-block-header-bg` are
  user-customizable tokens that no rule consumes (setting
  them does nothing) — a customization defect for the UI
  worker/seam, not trimmed here because the token catalogue
  contract pins them.
- Trigger list no longer carries `config` (task_preview
  instead); detail/create/update still whole. Any other
  consumer reading config from the list must use detail.
- Bench times on this throttled VM vary widely; payload and
  peak bytes are the stable evidence.
- Owner laptop/phone retest is the real proof; nothing here
  is claimed perfect or zero-defect.
