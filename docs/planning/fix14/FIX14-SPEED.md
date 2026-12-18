# FIX14-SPEED — speed / performance / memory (fix round 14)

Base `0fc7bf11` (2,137 commits, 729/4/0), branch `fix14-speed`,
worktree `~/workspace/sangam-fix14-speed`. No new features, no
push/ZIP. Owner speed is fast now and mobile is okay — both
protected: no frontend change this round, first load unchanged.

Measurements are SQL-counter / timing probes on the throttled VM
(relative, not laptop claims). Cold local-model first reply stays
seconds-scale, honestly unchanged.

## Groups fixed (8 tests in `tests/test_fix14_speed.py`)

1. **N+1 / row weight** (`72660cce`)
   - Undo goal-restore relink: `db.get` per task → one conditional
     UPDATE per 500-id chunk (WHERE = old per-row check verbatim:
     yours + still unlinked; deduped ids count once).
     200 tasks: **402 queries / ~354 ms → 3 queries / ~10 ms**.
   - Background-turn reconcile (rides every 3 s poll): full rows →
     `id/status/chat_id` columns only. 20 queued turns with 50k
     content + 80k steer JSON each was ~2.6 MB hauled per poll.
2. **Event-loop blocking CPU/IO** (`f2e14e87`, `db587c22`)
   - Pixel-RAG: full-page PNG read + Pillow tile slice
     (1600×8000 measured **~1.65 s**) + Chromium-profile rmtree
     ran on the loop → thread.
   - Image mask feather (9 MP **~1,019 ms**), two-photo compare
     (9 MP **~802 ms**), image analyze (decode + pixel stats +
     DOM/CSV parse) → threadpool, decode included.
   - Media graph execution (TTS / image-generation nodes) ran
     synchronously in the async endpoint → `asyncio.to_thread`.
   - Voice-ask TTS synthesis inline (the /voice/tts lane already
     threadpooled it) → threadpool.
   - Browser heal-pass screenshot copy + scratch-profile rmtree
     inline → `_merge_heal_screenshots` in a thread, partial-copy
     and remap semantics preserved.
   - Large base64 image decodes inline in 14 async call sites
     (32 MB decode measured **~114 ms** CPU) →
     `_decode_b64_async` threadpools payloads >256k chars, small
     payloads stay inline. Same for typed-decisions photo-vs-record.
3. **Unbounded registries / memory** (`c6401f87`)
   - Prompt-cache affinity: one entry per distinct system-prompt
     prefix forever (2,000 prefixes → 2,000 entries) → LRU cap 512
     (after: 512), recency refreshed on re-record.
   - Lesson players: non-transient players never expired, no cap,
     expired-transient sweep only on transient creates → sweep on
     every create + cap 256 oldest-first.

## Verified, no change needed

- Polling: every `setInterval` poll already guards `document.hidden`
  and overlap (background turns 3 s + ETag, data-analysis 1 s,
  motion 2 s, runs 5 s/15 s, teams 5 s, telling 60 s, approvals
  60 s, settings sync 30 s + ETag, plan pill 60 s + ETag).
- First load: **448,856 B gz** source-graph (47 files), budget
  455,000 — unchanged, no frontend files touched. Largest: style.css
  92,017, chat.js 76,396, message_view.js 34,111, markdown.js 32,618.
- Startup: `backend.main` import ~5.76 s cumulative on this throttled
  VM; 102/107 route modules already lazy, only chat/chats/features/
  notifications/settings eager (core). No safe further slice found
  this round — `backend.rag` (188 ms self) is pulled by eager chat +
  memory store and carries patch points; recorded, not forced.
- Registries audited and already bounded: gateway idempotency,
  blind runs, debate jobs, grill/diagnose sessions, pulls/HF
  downloads, pending skill runs/bootstrap, steering queues,
  payload/write/cap/claim/save-workers locks, code-graph cache,
  gzip cache, pool cache, font cache, session pins/leases, state
  nonces, tool-description vectors, panes/machines, chat jobs.
  Per-owner/per-provider maps (compression totals, quota store,
  combo state) are bounded by accounts/providers/combos.
- Background loops: calendar reminders (1 min, prefiltered +
  batched dedup), watched folders (1 min, opt-in per source),
  workflow scheduler (30 s, opt-in env), run-guardrail sweep
  (60 s) — no waste found.

## Tests

- `tests/test_fix14_speed.py`: 8 passed.
- Neighbours: fix13_perf + undo journal/coverage + chat_depth +
  context_efficiency + pixel_rag + media1 + lesson TTS +
  typed_decisions + fix14: **140 passed**;
  security-browser + media-design neighbours: **28 passed** (isolated runner,
  `--cached-embeddings --scratch-dir /dev/shm/sangam-fix14-speed`).

## Remaining / honest notes

- Image-op endpoints still decode small payloads inline by design
  (<256k chars ≈ <1 ms); engine work already threadpooled.
- `_json_store` per-path locks and settings per-user locks grow
  only with distinct store paths / accounts (single-user shape).
- Startup breadth is the known lever (lazy routes already at
  102 modules); rag/document eager chain is the next candidate
  but needs its patch-point neighbours reworked, not a drive-by.
