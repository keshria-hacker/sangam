# FIX9-CHAT — fix-and-perfect round 9, hunt: chat / voice

Branch `fix9-chat` from `8f867a1d` (FIX8 final), worktree
`../sangam-fix9-chat`, not merged, no push. Phases STOPPED: no new
features/tools/functions/settings/routes; counts stay **729/4/0**.
Method: customer journeys probed for defects rounds 1–8 missed
(local-model warm-up/size/plain-chat routing, provider stream
terminal/tool frames, SSE framing, circuit-breaker probe
cancellation, fallback routing numbers, voice-approval spelling,
spoken decisions, speech cleaning, dictation, response-controller
tool blocks, ghost dismissal, recorder/barge/browser-TTS races,
chat search). Failing-first: `tests/test_fix9_chat.py` **18/18
failed on baseline, 18/18 pass after**. Owner laptop/phone retest
still pending — nothing here is claimed fixed for Abhishek until
he retests. The real mini local model was not re-run this hunt
(parallel hunts saturating the machine, as in FIX6–FIX8);
FIX7-CUSTOMER qwen2.5:0.5b leg stands, unclaimed for his laptop.

## Defects found and fixed (18 groups)

Local model / speed:
1. Saved-default warm-up recognised only `ollama::ollama/<name>`;
   catalogue ids are `ollama::<name>` (legacy `ollama:<name>`), so
   most saved defaults never warmed and paid the full cold load on
   the first message (backend parser + frontend warm regex).
2. `schedule_ollama_preload` from a sync context (no running loop)
   set the 60 s cooldown although nothing was scheduled, blocking
   the next real trigger.
3. Model-size parsing took the LAST size in the name:
   `deepseek-r1:1.5b-distill-qwen-7b` read as 7b (lost every
   tiny-model speed path), `qwen3:30b-a3b` as 3b, and a custom
   `my-1b-model:latest` as proven-tiny (tools stripped, reply
   capped). The tag is authoritative, its first size is the model,
   a size-less tag is unknown. Tiny-model plain chat also stripped
   tools from live-information questions ("weather today",
   "latest news", prices, scores) — the model invented answers
   instead of searching; those keep the tool loop.

Chat streaming / Thinking / fallback:
4. Ollama: a bare `done` frame (no finish reason/usage/content)
   was dropped, so the reply never got its terminal chunk;
   nameless tool calls were handed downstream with `name=None`,
   non-string arguments/ids passed raw, bool/negative usage counts
   accepted. Malformed image parts crashed native-message building.
5. Provider SSE: a BOM before the first frame made it invisible;
   `data: [DONE] ` (trailing space) raised malformed-JSON at the
   end of a good reply. LiteLLM chunks with non-list choices,
   list-shaped content, or string `tool_calls` entered the reply
   as objects / per-character tool calls.
6. **Circuit breaker wedged forever**: a cancelled half-open probe
   (user pressed Stop) recorded neither success nor failure, so
   `_probe_in_flight` stayed set and every later message to that
   provider was refused with retry-after 0 until restart. Probe
   release is synchronous (safe inside a cancellation handler) and
   wired into both execute and stream-resilience paths.
7. Fallback routing numbers: NaN cost was "lowest known cost
   (nan)", -inf cost won, NaN quota counted as healthy capacity
   and won headroom/quota-weighted; a corrupt round-robin index
   crashed the send. Non-finite/negative numbers are unknown now.
8. Response controller: a duplicate `tool_start` made a duplicate
   Thinking step; tool-input deltas addressed to a different tool
   landed in the open tool's step; a null frame crashed the stream
   loop; non-string legacy tokens entered the reply; circular tool
   arguments threw; buffer-order removal could splice the wrong
   channel (`splice(-1, 1)`).
9. Chat search silently ignored words past the eighth (false
   hits) and an empty quoted search (`""`) matched every chat.

Composer / draft:
10. Ghost completion: Escape/blur before the ghost appeared did
    not cancel the pending 650 ms timer or stale the in-flight
    request, so the ghost popped up anyway after dismissal;
    aborting the composer could resurrect it; a non-string
    completion would be inserted as "[object Object]" on Tab.

Voice:
11. Voice-approval sensitive check was spelling-sensitive again:
    camelCase names (`deleteFile`, `sendEmail`, `executeCode`,
    `fileDelete`, `chargeCard`, `gitPush`, …) tokenised as one
    unknown word and a spoken yes could approve them. Case
    boundaries split before tokenising.
12. Spoken decisions: STT's curly apostrophe ("don’t") decided
    nothing; clear forms "yeah please", "ok go ahead",
    "approve that", "reject it", "no way" decided nothing.
    Hedged/mixed still decides nothing.
13. Speech cleaning (frontend + server): "$5 and $10" and
    "$5. Tax is $1." paired as maths and both dollar signs
    vanished; `<mailto:…>` autolinks vanished into the HTML strip.
14. Dictation cleanup: unhyphenated "uh huh" / "mm hmm" (how STT
    writes them) lost their first half to filler removal; a dotted
    acronym mid-sentence ("U.S.A. is…") capitalised the next word;
    a quoted sentence start stayed lowercase.
15. TTS/STT service: empty/non-bytes engine audio was a silent
    no-sound success; a non-string transcript raised AttributeError
    (500) instead of a plain VoiceError; NaN/absurd speed reached
    engines unclamped.
16. Recorder races: a discarded recorder's late data contaminated
    the next recording's transcript and its late stop could steal
    it; MediaRecorder constructor/start throwing after getUserMedia
    left the mic stream open; Safari mp4 dictation was uploaded as
    `dictation.webm`; a non-string STT reply was inserted as
    "[object Object]" and auto-sent in a voice session; an empty
    take stranded a waiting callback/target.
17. Barge-in: `ctx.close()`/`resume()` returning undefined (some
    browsers) crashed on `.catch` before barge-in fired; a dead
    analyser threw every 100 ms forever with the mic open; caption
    truncation could split a surrogate pair.
18. Browser TTS: `speak()`/utterance construction throwing
    mid-queue left queued utterances speaking and the resume
    watchdog running after the state went idle.

## Verification

- New `tests/test_fix9_chat.py`: **18 tests, 18 failed on
  baseline, 18/18 pass after** (isolated runner,
  `/dev/shm/sangam-fix9chat`).
- Neighbours: fix9+fix8+fix7+fix6 chat, fix5+fix4 chat/voice,
  p47 voice, voice/voice2, fallback chain, resilience, provider
  resilience contracts, p51 perf/mobile, fix6+fix5 speed —
  **320 passed, 7 failed**: 5 voice/voice2 failures were
  `database or disk is full` (parallel hunts filled the 800 MB
  `/dev/shm` scratch) and 2 first-load pins (below). Rerun of
  fix9 + voice + voice2 + both first-load tests on disk scratch:
  **51 passed** — the ENOSPC five pass standalone.
- First-load: eager frontend grew past the 454,950 tripwire;
  compacted back (shared buffer-order helper, merged tool-start
  guard, single warm regex, comment trims in eager files only) to
  **454,949 B source gz** (budget 455,000 unchanged, 51 B
  headroom — honestly thin) and wire inside its 321,250 pin.
  No pin was re-based.
- JS `node --check` on all touched frontend files: OK. Ruff clean
  on the new test file; backend ruff findings on touched files are
  the pre-existing pattern (relative imports, counter globals).
- Tabs/smoke not run in this hunt (coordinator seam step).
- Real mini local model not re-run (above).

## Honest remaining

- Owner laptop/phone/Windows retest pending after a push he
  instructs; nothing post-Phase-50 is on his laptop, no push
  made. Cold local-model first reply still seconds-scale.
- First-load headroom is 51 B source gz; the next eager growth
  must lazy-load or trim (coordinator seam).
- Tagless custom model names are still size-scanned whole
  (`smollm2-360m-instruct`); only a present tag is authoritative.
- Barge-in is level-based and can false-trigger on speakers;
  realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); wake word not shipped/faked. Spoken
  approval remains strict by design.
- The 4 Partials stay Partial: SG-0095, SG-0184, SG-0189,
  SG-0676. No zero-defect claim.
