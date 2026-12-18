# FIX5-CHAT-VOICE — fix-and-perfect round 5, batch CHAT-VOICE

Branch `fix5-chat` from `9dd53e38` (FIX4 seam). Phases STOPPED: no
new features/tools/functions/settings/routes; counts stay
**729/4/0**; no merge, no push. Method: deep audit of streaming
smoothness/TTFT, Thinking expand races, draft preservation,
stop/regenerate/continue/edit/branch, message actions, composer
More compactness, voice barge-in/captions/spoken replies, error
plainness, stale failure link, avatar, space/clutter — benchmarked
honestly against ChatGPT/Claude/Muse. Failing-first regression
tests, Chromium probes (desktop + mobile) against a worktree
backend + real local qwen2.5:0.5b (Ollama), raw TTFT measured.
Owner laptop/phone retest still pending — nothing here is claimed
fixed for Abhishek until he retests. This machine was heavily
loaded by parallel agents throughout (1.5 shared CPU), so every
timing below is a loaded-machine number, not a laptop claim.

## Defects found and fixed

Streaming / TTFT / Thinking:
1. First token paid two animation frames (response-controller
   buffer + chat paint) before any word showed. First delta of a
   text/reasoning block now emits and paints immediately; later
   deltas still coalesce per frame.
2. A stray error frame after `message_end` turned a complete,
   saved reply into a failure. Terminal is final.
3. An event dropped for mismatched message/request id (or before
   message_start) never advanced the sequence, so the next good
   event looked like a gap and the reply died as "part missing".
   Dropped events advance the sequence; dropped ≠ missing.
4. Whitespace-only first token flipped Thinking to "Writing…".
   Writing starts on first visible words.
5. Reasoning streaming for a minute still got "Over a minute with
   no reply yet" wait notes. Wait notes now know reasoning is a
   reply arriving.
6. Thinking steps cap (30) removed the oldest step while the user
   was expanded and reading. Expanded cap is 200.
7. Show-thinking preference changed mid-reply was ignored (value
   captured at panel creation). Live preference honoured; Hide
   also hides already-painted reasoning.
8. The 600 ms "Thought for" settle delayed actions/queue/Send
   after a complete reply, and Stop inside that window stamped
   "Stopping…" onto the finished chip forever. Settle removed —
   the chip transplants to the final node anyway (ChatGPT/Claude
   swap back at once).
9. Stop in agent/council mode (no Thinking chip of their own)
   stamped "Stopping…" on the *previous* reply's settled chip.
   Only a live connecting/thinking/writing chip is labelled.
10. Artifact deltas repainted the whole artifact per token
    (innerHTML + code enhance). Paints coalesce per frame; final
    paints immediately.
11. Repeated citation events duplicated in the saved/final reply.
    Deduped by id/url/title.
12. Tool elapsed timer ticked forever on detached nodes (one 1 s
    interval per stopped/switched-away tool). Dies with the node.
13. Autoscroll ResizeObserver re-pinned to bottom when the
    composer grew, yanking a reader of history near the bottom.
    Only re-pins when actually at the bottom.

Temporary chat (was the weakest chat surface):
14. Whole node rebuilt per frame (selection/open details killed),
    smooth-scroll every frame (yanked scrolled-up readers), no
    Thinking chip at all, and its own error / "(No reply
    received.)" text was written into history and fed back to the
    model next turn; a partial reply + error said nothing about
    the failure. Now: in-place article paint like the main
    stream, near-bottom scroll only, Connecting/Thinking/Writing/
    Done/Stopped chip, failure is a plain toast, empty/error
    turns are excluded from the wire history, backend temporary
    errors are plain words (reach/timeout/model/rate-limit).

Composer / drafts / queue / More:
15. `/spec …` and pure "open image tab" cleared the composer
    *before* the action ran — failure lost the typed words. Clear
    only after success, only if untouched.
16. An instant command that executed while the user kept typing
    vanished from the transcript. Exchange always shows; only
    untouched words clear. Instant/agent/council also clear the
    stale failure link + error panel (they floated over success).
17. Retry hid the error panel before checking a model exists —
    "Model required" left no error and no Retry. Error stays
    until a generation actually starts.
18. Error guidance misdiagnosed by loose substrings
    ("subscription", "authentication", "401", "quota" anywhere).
    Phrases are precise now (FIX4 fixed two, left four).
19. Clarification buttons stayed live after a newer turn —
    clicking one appended an out-of-context turn. Any new
    generation spends them.
20. Continue joined prefix + blank line + continuation, breaking
    mid-sentence/mid-word. Exact concatenation (the model
    continues the exact prefix).
21. Budget-confirm dialog could resend an old turn after a newer
    message (duplicate, out of order) or silently drop it when a
    queued follow-up drained first. Resends only if still the
    latest turn.
22. Queued/background labels rendered the full message in the
    queue bar — a wall of text over the composer. One line,
    ellipsised, full words on hover.
23. More menu stayed open when tapping into the message box
    (composer-row clicks were exempt) and stranded its position
    on resize/rotate. Composer tap closes it; resize repositions.
24. Reply-finished deduped by content — a second identical reply
    ("Yes.") got no auto-copy/haptic/title pass; notification
    AudioContext leaked per reply. Identity dedupe; context
    closes.

Message actions / avatar / clutter:
25. Speak read rendered `innerText` — code blocks (fences gone)
    were read aloud in full. Speaks the markdown source, so code
    is omitted; viewed version honoured.
26. Save-as-Markdown button stayed disabled "Saved" forever.
    Re-enables with its label restored.
27. Version pager round-trip restored pre-finalize HTML — code
    document actions, outline and citation links died. One shared
    final-render wiring, reused after paging.
28. Avatar initials broke on emoji/astral names (`part[0]`).
    Grapheme-safe first character. (Assistant avatar stays
    deliberately hidden by CSS — calm, Claude-like; the typing
    node's avatar markup is therefore invisible, noted honestly
    below rather than churned.)
29. Message editor never said Enter saves / Shift+Enter breaks /
    Esc cancels. Hint sits beside Save/Cancel.
30. Agent/council replies were never spoken or captioned in a
    voice session (instant replies were). Same auto-speak path.

Voice:
31. Speech-speed setting never reached the server TTS engine
    (which supports it) — only the browser fallback honoured it.
    Sent now, clamped 0.5–2.
32. Long spoken replies paused between chunks for a full
    synthesis round-trip. Next chunk prefetches while the current
    plays.
33. Browser TTS: one chunk erroring could strand the queued rest
    with state stuck "speaking" (Interrupt + barge mic on
    forever); Chrome's ~15 s long-utterance pause froze speech.
    Error cancels the rest and settles with a plain toast;
    watchdog resumes a paused synthesis.
34. Speak on text with nothing sayable (symbols only) was silent
    — button looked dead. Plain "Nothing to read aloud".
35. Barge-in monitor only started on "speaking", not TTS
    "fetching" — speaking over Sangam during the fetch did
    nothing, then the reply started over the user. Covers both.
36. Approval announcement talked over a spoken reply or a live
    recording (mic transcribing Sangam itself). Caption carries
    it then; card stays tappable.
37. Stop/Escape during transcription left dictation state
    "transcribing" until the STT request returned — mic dead,
    restarted voice session captioned "Listening…" while deaf.
    Stop frees the mic at once; listen caption is honest while
    transcribing.
38. Approval yes/no (`dictateOnce`) tapped while dictating into
    the composer stopped *that* recording and delivered it there;
    the callback heard nothing. Discards and listens fresh.
39. Dictation target field vanishing mid-dictation landed words
    in the composer *and auto-sent* them in a voice session.
    Words kept, never auto-sent.
40. `cleanForSpeech` spoke bare URLs, table pipes and snake_case
    raw. URLs → "link", pipes → commas, snake_case → spaced
    words, table separator rows dropped.
41. Recording ran forever (upload cap eventually rejected every
    word at once); recorder/track errors left state "recording".
    Five-minute cap transcribes what was said; errors settle
    plainly.
42. Microphone errors showed raw DOMException text. Plain words
    for permission refused / no mic / mic busy.
43. Voice caption truncated mid-word at 280 chars. Word-boundary
    truncation.
44. Auto-speak spoke over live dictation — the mic transcribed
    Sangam's own reply as the user's words. Caption only then.
45. Mobile composer was 150 px (18% of a phone screen): the meta
    line ("Sends to Ollama" + counters, duplicating the model
    button) wrapped onto its own row, and the FIX4 CLS reserve
    pinned the taller height. Provider words hide on phones,
    counters share Format's slim row, reserve follows the new
    settled height: **134 px** probe-measured, no overflow.

## Measured (this machine, other agents running — loaded)

- qwen2.5:0.5b raw Ollama `/api/chat` "hi", num_ctx 4096:
  cold TTFT **20.6 s**, warm **0.94 s**, cold after unload
  **84.2 s**, warm **18.2 s** (load varied wildly through the
  run; totals 47–717 s). Contention numbers (FIX4 measured cold
  4.4 s / warm 0.3–0.7 s quieter) — parallel-agent CPU, not
  Sangam overhead. Not claimed for his laptop.
- Chromium probe (worktree backend + real qwen2.5:0.5b):
  desktop composer **88 px**, More **400×258 px** on-screen and
  now closes on composer tap; mobile composer **150 → 134 px**
  after defect 45, More **360×298 px (35% of screen)** on-screen
  and scrollable, no horizontal overflow either size. In-app
  "hi" first text at 148 s under extreme load (raw warm TTFT
  0.94 s in a quieter moment — the gap is contention);
  Thinking Connecting→Thinking→Writing, expanded mid-stream and
  stayed open with 5 real steps; Stop kept the partial
  ("Hello! How") with Continue reply and Copy/Regenerate/Save/
  More actions, label settled "Stopped — 180.3s", queued words
  returned to the composer, no stale failure link, assistant
  avatar hidden by design. Draft survived reload on desktop
  and mobile (restored after Begin). No page errors.

## Verification

- New `tests/test_fix5_chat_voice.py`: **44 tests, all failed on
  baseline, all pass after fixes** (isolated runner,
  /dev/shm/f5chat). Node behaviour tests cover the response
  controller (first-token immediacy, terminal-final, sequence
  advance); the rest are pins in FIX2–FIX4 style.
- Neighbours: fix5 + voice ×4 = **131 passed**; chat behaviour
  cluster + fix4 + fix3 + streaming = **72 passed**; earlier
  fix5+fix4+fix3+fix2+streaming+P46 run 110 passed (1 pin since
  corrected, re-verified in the 131).
- JS `node --check` on all touched frontend files: OK.
- Chromium probe (1440×900 + 390×844, worktree backend, real
  local model): numbers above.
- Tabs/smoke not run in this batch (coordinator seam step).

## Honest remaining

- Owner laptop/phone retest pending; cold local-model first
  reply still seconds-scale on a weak laptop (warm-on-select +
  keep-alive is the mitigation, not a cure). Warm TTFT here was
  contention-bound; re-measure quiet before claiming speed.
- Assistant avatar markup exists on the typing node but CSS hides
  assistant avatars by design (calm, no avatar column — closer to
  Claude than ChatGPT). User avatar (photo/initials/emoji) shows.
  If Abhishek wants a visible Sangam avatar, that is his call —
  not churned silently in a fix round.
- Draft recovery is last-writer-wins across browser tabs: two
  tabs typing in different chats can overwrite each other's
  snapshot (read-modify-write window). Single-tab draft law
  holds; multi-tab merge needs a deletion-safe design, not a
  silent guess.
- Queued follow-ups still wait behind a newly typed draft (by
  design: never clobber), with no on-screen "waiting" note beyond
  the queue row itself.
- Provider hang forever: heartbeat + Stop (FIX4), still no
  route-level idle cap (product decision).
- Realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); wake word not shipped/faked. Barge-in is
  level-based and can false-trigger on speakers — headphones or
  tap Interrupt.
- Space/clutter vs ChatGPT/Claude/Muse, honestly: composer and
  More are now compact (probe numbers above); message action row
  is calmer than ChatGPT's but the More menu carries far more
  actions than any of the three — every one is a real Sangam
  feature, kept one click deep. Thinking chip matches
  Claude/ChatGPT behaviour (expandable, real steps, settles to
  "Thought for Xs" only when reasoning actually happened).
