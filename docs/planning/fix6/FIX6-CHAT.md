# FIX6-CHAT — fix-and-perfect round 6, batch CHAT

Branch `fix6-chat` from `1b8391d9` (FIX5 seam). Phases STOPPED: no
new features/tools/functions/settings/routes; counts stay
**729/4/0**; no merge, no push. Method: deeper hunt of
chat/voice/composer/streaming/thinking — races, stop/regenerate/
edit/branch, draft loss (multi-tab last-writer-wins was FIX5's
named remaining item), IME, markdown/code/tables, attachments,
voice barge-in/captions/approval, error plainness, local-model
paths, mobile composer. Failing-first tests: 27 of 28 failed on
baseline (the barge pin was tightened after it passed vacuously),
28/28 pass after. Owner laptop/phone retest still pending —
nothing here is claimed fixed for Abhishek until he retests. The
real mini local model was NOT re-run this round: the machine was
saturated by parallel agents (load ~13.8 on 1.5 shared CPU,
~1 GB RAM available), so starting Ollama risked starving other
batches; FIX4/FIX5 qwen2.5:0.5b measurements stand, unclaimed
for his laptop.

## Defects found and fixed

Multi-tab drafts (the FIX5 remaining item, now fixed):
1. A browser tab opened earlier saved its whole in-memory draft
   list and erased drafts another tab typed meanwhile. Saves now
   merge against this tab's baseline (what it last knew):
   unknown entries are kept, per-scope versions ride in the same
   version-1 snapshot as optional fields older code ignores.
2. A stale tab's unchanged copy reverted a newer same-chat draft
   when it snapshot for another chat. Unchanged stale copies no
   longer overwrite newer stored words.
3. Both tabs editing the same chat draft lost one tab's words.
   A conflict keeps both (appended), and the next snapshot from
   the still-typing tab keeps the other half instead of
   vanishing or duplicating it.
4. Sent/cleared drafts were resurrected by a stale tab's
   snapshot. Deletions leave tombstones; a stale unchanged copy
   cannot come back, a genuinely retyped draft can.
5. Two browser tabs holding the same workspace id on different
   chats erased each other's workspace drafts (keyed by workspace
   alone). Keyed by workspace + chat now; discarding a workspace
   tombstones its drafts.
6. Two tabs sending in the same chat: the second pending-
   submitted save deleted the first tab's held prompt (its only
   copy until success). Only the same submission replaces
   itself. An over-long pending list also kept nothing at all;
   it keeps the newest now.
7. Drafts typed in another tab only appeared after reload, and
   init rewrote the shared snapshot (a clobber window). Storage
   events refresh this tab live (local attachments preserved);
   init no longer rewrites.

Streaming / Thinking:
8. Buffered reasoning was overtaken by the first text token's
   immediate emit, and flush always emitted text before
   reasoning. Channels flush in arrival order.
9. A provider error before `message_start` was swallowed; the
   reply died later as a generic incomplete stream. It surfaces
   with the provider's plain reason.
10. Non-string delta content from a buggy provider entered the
    reply (`[object Object]`). Dropped.
11. `flush()` on text_end marked the controller finalized
    mid-stream, and events after a real flush still emitted.
    Internal buffer flush and finalizing flush are separate;
    late events after finalize are ignored.

Composer / IME / attachments:
12. IME: composer Escape stopped a reply while cancelling a
    composition; slash/trigger menus ignored keyCode 229 (Enter
    confirming a candidate ran a command/inserted an emoji);
    format shortcuts rewrote the textarea mid-composition.
13. Global voice Escape killed the session when it meant cancel
    IME / close dialog / cancel message edit; held
    Ctrl+Shift+Space toggled dictation repeatedly.
14. Send during an upload queued for up to three minutes and
    was uncancellable (not generating yet, re-click swallowed).
    Escape cancels the queued send, draft kept.
15. `/spec` and pure "open X tab" ran over a streaming reply
    (instant commands queue) and cleared text while attachments
    stayed behind. They queue / refuse plainly now.
16. Ten attachments uploaded one serial round-trip at a time;
    picking the same file twice uploaded and sent it twice.
    Parallel uploads; duplicates skipped with a plain note.
17. A paste-threshold setting of 0/negative turned every paste
    into a file. Clamped to a sane floor.

Regenerate / edit:
18. Regenerating an unsaved/interrupted reply removed it from
    the transcript before validation that could refuse (image
    model gone, reply format unsupported) — the reply was gone.
    Validation happens before removal.
19. Saving a message edit trimmed intentional leading/trailing
    whitespace and treated an unchanged padded message as
    changed (branching it). Exact text preserved.

Markdown / tables / speech text:
20. "$5 and $10" rendered as KaTeX maths; maths inside ~~~
    fences was preprocessed as prose; escaped display maths was
    converted. Currency stays currency, tilde fences are code.
21. Each streamed token replaced the growing table/code node,
    yanking a sideways-scrolled reader back to the start.
    Scroll position is preserved across paints.
22. `cleanForSpeech` read an unclosed code fence (stopped/
    truncated reply) aloud in full, plus HTML tags and
    quote/list markers. All stripped/omitted plainly.

Voice:
23. Voice approval could never finish from its own button:
    "tap again when finished" discarded the recording and
    re-listened. Second tap finishes; dictate-once during
    transcription says so plainly instead of doing nothing;
    the dictate hotkey while recording no longer retargets the
    words to whatever field has focus now. The approval card
    only promises "Listening" once it really started.
24. Barge-in grace used the first reply's start time, so it was
    already expired while the next reply was being fetched
    (instant false barge-in). Grace restarts each reply.
    Approval announcements could say "Approval needed:
    undefined".

Errors / mobile / local model:
25. Error guidance overwrote Ollama's exact next step
    ("ollama pull …", "start the Ollama app") with generic
    subscription/check-your-internet words, and repeated the
    same text under Details. Local plain instructions survive;
    duplicate detail hidden.
26. Mobile keyboard: no `interactive-widget=resizes-content`,
    so the layout did not resize for the keyboard on Android
    Chrome and the composer could sit under it.
27. Warm-on-select latch never expired in a page session, but
    Ollama unloads after keep-alive — reselecting the same
    local model after half an hour did not warm it. Latch
    expires after ten minutes.

## Verification

- New `tests/test_fix6_chat.py`: **28 tests** (node behaviour
  tests for multi-tab draft merge — two module instances sharing
  one localStorage — response controller, speech cleaning and
  markdown maths; pins for the rest). 27 failed on baseline,
  28/28 pass after (isolated runner, /dev/shm/f6chat).
- Neighbours (fix6+fix5+fix4+fix3+fix2 chat, composer draft,
  streaming, voice x3, behaviour cluster, P46): **231 passed,
  6 failed** — 5 were stale shape pins for the changed code
  (flush→flushBuffers, dictateOnce branch order, /spec guard,
  draft merge before trim), corrected in place preserving
  intent and re-verified with the fix6 file; 1
  (`test_other_accounts_memories_never_reach_the_provider`)
  failed on embedding-store access ("External connections are
  disabled in the test fixture" in upsert — needs
  --cached-embeddings, unrelated to this batch's frontend-only
  changes; no backend code touched).
- JS `node --check` on all touched frontend files: OK.
- Tabs/smoke not run in this batch (coordinator seam step).
- Real mini local model not re-run (machine saturated, above).

## Honest remaining

- Owner laptop/phone retest pending; cold local-model first
  reply still seconds-scale on a weak laptop.
- Same-chat draft conflict appends both tabs' words into one
  draft — nothing is lost, but the user tidies the join. A
  deletion by one tab while another tab holds unsnapshot edits
  of the same draft keeps the edited words (never-lose wins
  over delete).
- iOS Safari still overlays the keyboard (no
  interactive-widget support); composer font is already >=16px
  so no auto-zoom. Android resizes now.
- Escape during an instant command's execution cannot undo the
  command; it cancels queued/routed sends.
- Provider hang forever: heartbeat + Stop, still no route-level
  idle cap (product decision). Realtime spoken conversation
  still needs a live voice engine (SG-0676 Partial); wake word
  not shipped/faked. Barge-in is level-based and can
  false-trigger on speakers.
- Queued follow-ups still wait behind a newly typed draft (by
  design: never clobber).
