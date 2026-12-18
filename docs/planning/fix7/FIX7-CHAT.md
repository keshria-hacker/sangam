# FIX7-CHAT — fix-and-perfect round 7, batch CHAT + VOICE

Branch `fix7-chat` from `430d5649` (FIX6 seam, 2,000 commits).
Phases STOPPED: no new features/tools/functions/settings/routes;
counts stay **729/4/0**; no merge, no push. Method: deeper hunt of
streaming edge cases (slow/dead provider, stop/regenerate/edit/
branch races, markdown, Thinking, composer draft/IME/attachments,
model picker, Auto fallback), voice (dictation, spoken replies,
barge-in, approval voice, plain errors). Failing-first tests:
28 of 33 failed on baseline (4 weak pins were strengthened until
they failed too; the currency pin already passed and stays as a
regression pin), 33/33 pass after. Owner laptop/phone retest still
pending — nothing here is claimed fixed for Abhishek until he
retests. The real mini local model was not re-run this round
(parallel agents saturating the machine, as in FIX6); FIX4/FIX5
qwen2.5:0.5b measurements stand, unclaimed for his laptop.

## Defects found and fixed (33)

Streaming / SSE:
1. Buffered text/reasoning was overtaken by tool_start, citation,
   artifact, media, usage and unknown events — the tool card
   rendered before the words that preceded it. Non-delta events
   flush buffers first, in arrival order.
2. tool_end flushed only tool input, so buffered text could land
   after the tool block it preceded.
3. Hidden tab: rAF never fires there, so buffered tokens sat
   unrendered until the tab was shown; `batchWindowMs` was
   accepted but never used. It is now a real timer fallback
   (whichever of frame/timer fires first), and a scheduled flush
   whose buffer was drained no longer fires `onFlush` after
   finalization.
4. SSE parser: a BOM before the first frame made it a legacy
   message (raw JSON in the reply); multi-line data lost its
   leading empty line; a cut-off heartbeat comment at stream end
   was reported as a stream error, and a final frame missing only
   its blank line was an "interruption". All parse honestly now;
   only real garbage is an error.
5. A trailing plain-text error copy after `[DONE]`/terminal end
   removed a complete saved reply and showed "No reply" until
   reload. Terminal is final for the plain copy too.
6. Temporary chat: a non-string token entered the reply as
   `[object Object]`.
7. The reply paint itself was rAF-only; a 300 ms timer fallback
   paints in a hidden tab (cancelling the pending frame so it
   never double-paints).

Composer:
8. Slash menu open + click to the end of a longer draft + Enter
   sliced from the stale token start to the new caret and deleted
   the draft between. The token must still end at the caret.
9. Same stale-caret draft deletion in @/#/$/: triggers; a refused
   replace no longer fires the model/URL callback.
10. `/Image` closed the slash menu (lowercase-only query regex).
11. Format toolbar stacked instead of toggling: Bold on bold made
    `****x****`, Heading on a heading `## ## x`, list/quote/
    numbered likewise; a selected URL became the link label with
    a placeholder href. All toggle; URL becomes the target.
12. Ghost completion: turning autocomplete off mid-request still
    showed the ghost; any edit now stales the request, and the
    overlay mirrors textarea height/scroll so a long draft shows
    it at the caret line.

Attachments / paste:
13. Large paste-as-file swallowed the paste, then the attachment
    could be refused (10 files / duplicate) — words gone, toast
    still said "attached". The paste is only swallowed once the
    file really attached; otherwise it pastes inline, plainly.
14. A file upload response without a real `file_id` marked the
    chip done and Send silently sent without the file. Validated
    like image uploads.
15. Duplicate detection was name+size only: a different file with
    the same name and byte size was silently skipped.
    `lastModified` tells them apart; picking the same file twice
    still matches.
16. Image compression uploaded JPEG bytes under the `.png` name,
    and a negative `imageMaxWidth` setting reached `canvas.width`.

Markdown / speech text:
17. Mermaid fences with CRLF, ` ```Mermaid ` capitals or `~~~`
    rendered as plain code, not a diagram.
18. Footnotes showed raw `[^1]` while streaming, then swapped at
    the final render (layout jump). Streaming renders them too.
19. `cleanForSpeech` spoke entities (`&amp;` → "amp"), task boxes
    (`[ ]`), horizontal rules (`---`), footnote markers and bare
    `www.` addresses raw.
20. `splitSpeechChunks` could split a surrogate pair at the cap
    (emoji as replacement characters) and looped forever on a
    non-positive cap.

Voice:
21. Stale browser-recognition `onerror` was unguarded (onend was
    guarded): aborting one dictation and starting another let the
    old error idle the new session, clear its callback, or deliver
    old words to a new voice approval.
22. A discarded MediaRecorder's late error could kill the
    recording that replaced it (identity guard now).
23. `speak()` stopped whatever was playing before checking the new
    text had anything speakable — a code-only reply silenced the
    current speech and said nothing.
24. Audio playback refusal (autoplay policy) or decode error ended
    read-aloud silently. Plain toast now, suppressed when Stop or
    a newer speak already moved on.
25. Browser speech rate was unclamped while the server path clamps
    0.5–2; NaN speed is ignored.
26. Barge-in monitor: AudioContext construction throwing left the
    microphone stream open with no monitor and no retry.
27. Thinking steps past the cap vanished silently; expanding on a
    long run showed only the tail as if it were the whole story.
    An "Earlier steps omitted (n)" marker now says so.
28. Workspace model picker sorted pinned models first, then
    `appendModelChoices` re-read `getModels()` unsorted and threw
    the order away.
29. Dictation cleanup: a your-words written form containing `\1`
    crashed `re.sub` (500, transcript lost); a heard form like
    `C++` never matched its `\b` boundaries.
30. STT validated your-words JSON after transcription (and usage
    recording): a 422 threw the finished transcript away.
    Validated before transcribing now.
31. Voice-approval sensitive-tool check was spelling-sensitive:
    `mcp.delete_file` / `Delete_Note` slipped past the tap-only
    gate. Case and namespace prefix are normalised.
32. Auto routing ranked impossible numbers: NaN latency sorted as
    fastest, negative latency beat real models, NaN price slipped
    the cost cap, negative context/blind weights skewed ranking.
    Impossible values are unknown, never invented.
33. Idle-heartbeat wrapper cancelled the pending provider wait but
    did not await it before `aclose()` — closing raced a running
    generator and could leave it generating unseen.

## Verification

- New `tests/test_fix7_chat.py`: **33 tests** (node behaviour for
  response controller order + hidden-tab timer, SSE parser,
  formatter toggles, markdown mermaid/currency, speech
  cleaning/chunking; Python for dictation cleanup, sensitive-tool
  normalisation, routing numbers, heartbeat close; pins for the
  frontend races). 28 failed on baseline as first written, the
  4 weak pins strengthened to fail, **33/33 pass after**
  (isolated runner, /dev/shm/f7c).
- Neighbours, in chunks (one combined run was interrupted by a
  runtime restart at ~70% with the same 2 failures below; rerun
  in chunks to completion): fix7+fix6+fix5+fix4+fix3+fix2 chat
  **164 passed**; streaming + voice + voice2 + P47 voice + P46
  chat experience **73 passed**; composer draft + behaviour
  cluster + routing cluster + P16 dictation **70 passed, 1
  failed** — the same `test_other_accounts_memories_never_reach_
  the_provider` embedding-store failure FIX6 recorded (needs
  --cached-embeddings; "External connections are disabled in the
  test fixture" in upsert, unrelated to this batch). Two stale shape
  pins corrected in place preserving intent (`await`→`void`
  Promise.all — uploads still parallel; cleanForSpeech pin window
  widened after the function grew).
- JS `node --check` on all touched frontend files: OK.
- Tabs/smoke not run in this batch (coordinator seam step).
- Real mini local model not re-run (machine saturated, above).

## Honest remaining

- Owner laptop/phone retest pending; cold local-model first reply
  still seconds-scale on a weak laptop.
- Barge-in is level-based and can false-trigger on speakers;
  realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); wake word not shipped/faked.
- Provider hang: heartbeat + 360 s idle cap + Stop (FIX5) stand.
- Queued follow-ups still wait behind a newly typed draft (by
  design: never clobber), and a queue behind a failed history
  load waits silently until the chat is reopened.
- Maths preprocessing still runs inside link URLs and indented
  code blocks; footnote bodies do not get maths preprocessing.
- Dictation cleanup is deterministic: spoken-punctuation words in
  ordinary sentences ("new line of products") still convert; the
  raw transcript rides along when cleanup changes anything.
- Spoken approval remains strict English yes/no by design;
  anything hedged or longer decides nothing and the card stays.
