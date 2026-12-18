# FIX4-CHAT-VOICE — fix-and-perfect round 4, batch CHAT-VOICE

Branch `fix4-chat` from `7ac47928` (FIX3 seam). Phases STOPPED: no
new features/tools/functions/settings/routes; counts stay
**729/4/0**; no merge, no push. Method: deep audit of chat
streaming/stop/regenerate/continue/edit/branch, composer/More,
drafts/queue, message actions, voice dictation/conversation/
barge-in/spoken replies (backend + frontend), failing-first
regression tests, Chromium probe against a worktree backend +
real local qwen2.5:0.5b (Ollama), raw TTFT measured. Owner
laptop/phone retest still pending — nothing here is claimed fixed
for Abhishek until he retests.

## Defects found and fixed

Streaming / provider death:
1. SSE heartbeat rode provider events only (FIX3 honest
   remaining): a provider hanging mid-stream, or a local model
   still loading, sent no bytes — proxies could time out and the
   browser waited with no sign of life. Route-level idle heartbeat
   now races the next provider item against a 15 s timer (pending
   wait kept across heartbeats; closing cancels + closes the
   provider). Main and temporary streams both.
2. Provider dying mid-stream after visible tokens discarded the
   partial reply the user was reading (only two interrupted codes
   kept it). Any stream error with partial text now keeps it with
   Continue recovery and a plain toast naming the error.
3. Whitespace-only "reply" left the typing node on screen forever
   (no final message, no draft back, Stop gone). It now settles
   as no-reply with the prompt restored.
4. Malformed optional SSE events (`context_budget`,
   `chat_history_revision`) threw inside the stream loop and
   killed the reply. Guarded like every other optional event.
5. Stop was disabled at `message_end`; a stream hanging after
   that (saving, provider death) had no way out. Stop stays live
   until generation actually ends.
6. Error guidance misdiagnosed by substring: "invalid
   max_tokens" was blamed on the API key; any mention of "token"
   became a context-length failure. Phrases are precise now.
7. Temporary chat rebuilt the whole message node (full markdown)
   per token — O(n²) jank, selection/details killed each token.
   Paints coalesce per animation frame; errors read plainly.
8. `parseSSE` early break (chat switch/supersede) only released
   the reader lock — the server kept generating unseen. It now
   cancels the underlying stream.
9. Response controller dropped buffered text before a malformed-
   frame error, and legacy terminal frames could finalize twice
   (error then `[DONE]`). Flush-first; terminal fires once;
   malformed-frame message is plain words, not a JSON parse error.
10. Final stopped reply kept the "Stopping…" Thinking label and
    its live counter forever. It settles to "Stopped — Xs".
11. Reload after Stop restored the prompt twice: interrupted
    snapshot in the transcript AND pending draft in the composer.
    A successful interrupted snapshot now clears the pending
    draft (probe-verified: composer empty, Continue restored).

Composer / queue / drafts:
12. Follow-up chip queued while generating erased the draft being
    typed (its own comment promised the opposite). Queueing from
    a chip no longer clears the composer.
13. Switching chats discarded queued follow-ups; reload lost
    them entirely (memory-only). Switch returns them to the
    composer/draft; the draft snapshot folds queued words in.
14. Instant command while streaming appended its exchange after
    the streaming node (out of order) and could talk over it. It
    queues like any follow-up now.
15. Background send cleared the composer unconditionally —
    words typed during the request were lost. Steer double-submit
    sent guidance twice. Both guarded.
16. Mobile More menu was 360 px tall (43% of a phone screen —
    the owner's Phase 50 complaint) because phones forced one
    column. Two columns on phones: measured 258 px (31%), labels
    fit, nothing off-screen. Composer measured 124 px mobile /
    88 px desktop, no horizontal overflow.
17. One huge draft pushed the recovery snapshot over its cap and
    silently disabled recovery for every draft. Longest older
    entries drop until it fits; the current composer never does.
18. Disposed chat workspace kept its queue-drain and background
    poll timers (could send/poll from a dead view). Disposed now.
19. The 600 ms "Thought for" settle delayed queued follow-ups;
    skipped when follow-ups are waiting.

Message actions:
20. Every rendered reply's Speak button left a voice-state
    listener (and its node) alive for the session. Unsubscribes
    when the node leaves the document.
21. Custom reply actions filled/sent through whichever
    `#messageInput` was first in the document — wrong composer
    from a workspace chat tab. Scoped to the message's own view.

Voice:
22. TTS `synthesize()` ran synchronously in the async route,
    stalling the event loop (every chat stream + heartbeat) for
    the whole synthesis. Threadpool now, like STT.
23. Spoken replies were silently truncated at 4,000 characters
    mid-sentence (server and browser paths). Speech is chunked
    at sentence boundaries and spoken in order; Stop works
    between/during chunks; a later-chunk engine failure says so
    plainly instead of restarting or stopping silently. Audio
    object URLs are revoked (leaked per reply before).
24. Transcription finishing after Stop/Escape/chat-switch could
    idle a NEW recording's state (mic UI off under a live
    recorder; next tap leaked a second stream), clobber the
    placeholder, and toast an error for a cancelled dictation.
    Token-guarded finally/catch.
25. "Recording kept, tap mic to retry" was a lie — tapping mic
    started a new recording. Retry is real now (plain mic path
    only; fresh-listen intents clear the kept recording).
26. Browser voice typing re-appended cumulative final results on
    every event ("hello hello"), dropped already-heard words on
    error, and stranded waiting callbacks. `resultIndex` used;
    partial finals deliver; error words are plain.
27. Push-to-talk: releasing off-button latched click-suppression
    and swallowed the next genuine mic tap; `pointercancel`
    (scroll takeover) left the hold running. Timestamped
    suppression + pointercancel release.
28. Barge-in monitor's AudioContext could start suspended
    (created outside a gesture) — analyser read silence forever
    and speak-to-interrupt silently never fired. Resumed now.

## Measured (this machine, other agents running — loaded)

- qwen2.5:0.5b raw Ollama `/api/chat` "hi", num_ctx 4096: cold
  TTFT **4.43 s**; warm **0.33 / 0.70 s**. In-app first text
  ~10–11 s under parallel-agent CPU contention (1.5 shared CPU);
  the prompt Sangam sent was only ~80 tokens (tiny-model plain
  chat), so the gap is contention, not Sangam overhead. Not
  claimed for his laptop.
- Chromium probe (390×844 + 1440×900, worktree backend, real
  local model): composer 124 px mobile / 88 px desktop, no
  horizontal overflow; More 360→**258 px** mobile after fix 16,
  on-screen both sizes; Thinking Connecting→Thinking→Writing
  with real steps; Stop mid-stream kept the partial with
  Continue; reload restored the interrupted turn with Continue
  and (after fix 11) an empty composer.

## Verification

- New `tests/test_fix4_chat_voice.py`: **29 failed on baseline
  in parts (26 first run + 3 probe-found), all pass after fixes**
  (isolated runner, /dev/shm/f4chat).
- Neighbours: fix3 + fix2 chat, voice ×3, streaming, P46 chat
  experience, FIX3-WB composer = **106 passed**. Wider chat set
  (behaviour cluster, P39, P49/P50/P51 UI chat, P8 perfection):
  109 passed, 1 failure in
  `test_other_accounts_memories_never_reach_the_provider`
  (Chroma embedding fetch blocked in the fixture) — verified
  failing identically on the untouched `7ac47928` baseline in
  this environment, not caused by this batch.
- JS `node --check` on all touched frontend files: OK. Node
  probe: malformed-frame flush + legacy terminal-once;
  `splitSpeechChunks` rejoins exactly, caps chunk length.
- Tabs/smoke not run in this batch (coordinator seam step).

## Honest remaining

- Owner laptop/phone retest pending; cold local-model first
  reply still seconds-scale (warm-on-select + keep-alive is the
  mitigation, not a cure).
- Provider hang forever: heartbeat keeps the connection honest
  and Stop always works, but there is still no route-level idle
  cap that fails the turn by itself (long tool runs make a safe
  cap a product decision, not a silent default).
- Realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); wake word not shipped/faked.
- Queued follow-ups restore after reload as draft words, not as
  a live queue (deliberate: never auto-send after a reload).
- Welcome Begin stage needed a beat before inputs appeared in
  the probe (auth/screens territory, not this batch) — noted,
  not touched.
