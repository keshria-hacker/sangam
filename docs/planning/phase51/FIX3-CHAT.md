# FIX3-CHAT — fix-and-perfect round 3, batch CHAT-JARVIS

Branch `fix3-chat` from `6317492b` (FIX2 seam). Phases STOPPED: no
new features/tools/functions/settings/routes; counts stay
**729/4/0**; no merge, no push. Method: deep audit of
chat streaming/cancel/regenerate, voice, telling, undo, night
(backend + frontend), failing-first regression tests, local-model
TTFT measured with qwen2.5:0.5b. Owner laptop/phone retest still
pending — nothing here is claimed fixed for Abhishek until he
retests.

## Defects found and fixed

Telling:
1. Switching telling (or a source) off still showed and **spoke**
   already-queued tellings. Digest/what-needs-me/briefing now
   filter by enabled + source.
2. Reminder/calendar/notification tellings nagged after the source
   moved on (reminder done, event rescheduled, notification read).
   They now resolve like approvals already did.
3. Calendar title stayed "in 60 minutes" at T-5: repeat scans
   freshen title/body.
4. Budget needs-you then urgent created two rows (importance was
   in the dedupe key): one row, upgraded in place.
5. Notification backfill oldest-first starved everything past the
   first 100 unread forever: newest first.

Night:
6. Cancel raced the runner claim (read-then-write): a claimed item
   could be reported cancelled while it still ran/spent. CAS now.
7. Quiet-held items consumed the whole run-due batch, starving
   explicit-time items behind them: run-due pages in batches.
8. Stale recovery interrupted legitimately long runs (>2 h) still
   alive in this process: active runs are spared.
9. Two concurrent runners could both pass item/budget caps:
   cap check + claim serialised per (user, night).
10. Morning-report "told" counted suppressed tellings (telling
    off) and retried every tick: counted only when actually told.

Undo:
11. Scrub missed generic `key`/`auth`/`access_key` fields; bare
    key/auth now redacted when credential-shaped (setting payload
    `{"key": "theme"}` survives — neighbour test caught the
    over-broad first cut).
12. An undo claim orphaned by a dead process stuck in "undoing"
    forever, invisible and unrecoverable: `updated_at` column
    (+ idempotent ALTER for old DBs), claims older than 10 min
    return to pending.
13. Note/artifact/workflow create-undo had no conflict guard
    (P49 kinds did): undoing a create deleted newer edits.
    After-fingerprints at create sites + guard in restorers.
14. Setting undo overwrote a newer change: `after` value guard.
15. Night requeue ignored since-changed caps/enabled: checked.

Chat/voice/frontend:
16. Cached reply replay was presented and costed as a fresh
    provider answer: `cache_hit` in generation details, no cost,
    honest Thinking step ("Answered from cache…").
17. Voice: transcription finishing after Stop delivered the old
    transcript into a new dictation/composer (auto-send risk) —
    generation token. Discard-recording left the mic on (onstop
    replaced). Superseded speak() cleared the newer request's
    abort controller / audio handle. Browser-speech fallback
    started after Stop during its import. Push-to-talk release
    during the mic prompt recorded after release. Barge-in
    monitor double-start leaked a mic stream.
18. Response controller dropped buffered text on a truncated
    message_end (incomplete block): flush before the error.
19. Draft recovery kept the previous account's storage key after
    sign-out/sign-in without reload (cross-account drafts): key
    reset on logout, re-key on account change.
20. Thinking programmatic-collapse toggle event could consume a
    racing user toggle (choice unrecorded, reasoning unpainted):
    matched by expected open state.

## Measured (this machine, other agents running — loaded)

qwen2.5:0.5b raw Ollama `/api/chat` "hi", num_ctx 4096:
cold TTFT **16.82 s**; warm TTFT **0.72 / 0.30 / 0.99 s**.
Warm is sub-second even loaded; cold first message remains
seconds-scale (warm-on-select + keep-alive from FIX1/2 is the
mitigation, not a cure). Not claimed for his laptop.

## Verification

- New `tests/test_fix3_chat.py`: **16 failed on baseline,
  16 passed after fixes** (isolated runner, /dev/shm/f3c).
- Neighbours: fix3 + fix2 + telling + voice + undo journal +
  undo coverage + night (p48/p49) + streaming + chat experience
  = **103 passed** (one intermediate failure — over-broad scrub
  — fixed and re-run green).
- JS `node --check` on all touched frontend files: OK.
- Tabs/smoke not run in this batch (coordinator seam step).

## Honest remaining

- Owner laptop/phone retest pending; cold local-model first
  reply still seconds-scale.
- Provider hang mid-stream: heartbeat only rides provider
  events; provider stream timeouts bound it, but no route-level
  idle heartbeat was added this round.
- Cancel/stop discards the partial server-side; the frontend
  interrupted-reply snapshot + pending-draft recovery cover the
  user-visible side (audited, unchanged).
- Realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); spoken replies truncate at 4,000 chars in
  the TTS call (existing cap, not changed).
- Undo entries journaled before this round carry no
  after-fingerprint for note/artifact/workflow creates, so those
  old entries keep the unguarded behaviour (back-compat).
