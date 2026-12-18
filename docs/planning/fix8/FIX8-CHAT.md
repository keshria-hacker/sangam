# FIX8-CHAT — fix-and-perfect round 8, hunt A: chat / voice / Jarvis

Branch `fix8-chat` from `2b3c8559` (FIX7 final), worktree
`../sangam-fix8-chat`, not merged, no push. Phases STOPPED: no new
features/tools/functions/settings/routes; counts stay **729/4/0**.
Method: customer journeys probed for defects rounds 1–7 missed
(instant/Jarvis grammar, temporary chat, Tune, continue, markdown
maths, speech cleaning both sides, dictation, voice approval, tool
selection, VAD, barge-in, chat search). Failing-first:
`tests/test_fix8_chat.py` 19 of 21 failed on baseline (2 weak pins
strengthened until they failed too), **21/21 pass after**. Owner
laptop/phone retest still pending — nothing here is claimed fixed
for Abhishek until he retests. The real mini local model was not
re-run this hunt (no Ollama running; parallel hunts saturating the
machine, as in FIX6/FIX7); FIX7-CUSTOMER qwen2.5:0.5b leg stands,
unclaimed for his laptop. Mock/pure legs are the tests below.

## Defects found and fixed (21 groups)

Instant commands / Jarvis grammar:
1. Stated reminder times the grammar cannot honour still saved
   no-time reminders that would never announce: "at 5" (no am/pm),
   "at noon/midnight", "next Monday", "this evening", "by Friday",
   "on 25 December", "before/around 5 pm", "at 6 in the morning",
   "in half an hour", "in a few minutes", "after lunch" — and
   recurring reminders ("every day at 9 am", "take medicine
   daily") silently lost their recurrence. All fall through to
   the model (the FIX6/FIX7 rule). Mentions stay plain reminders
   ("call the 5 pm train driver", "buy daily newspaper").
2. Natural polite forms fell to the model: "time please",
   "what time is it now", "can you tell me the time", "stop
   please", "undo please", "what needs me please", "what's the
   date today" (backend + frontend candidate mirror).
3. "note down buy milk" / "make a note of buy milk" saved the
   filler as the note text; "take note of …" was not a note at
   all. Colon-verbatim text stays verbatim.
4. "calculate -5 + 3" and "what is 2 x 3" were not instant
   arithmetic (leading minus / spoken times sign).
5. A 90-minute timer announced "5400 seconds"; 60 minutes stayed
   "60 minutes". Plain hours/minutes/seconds now.
6. Open-surface deterministic floor missed how people speak:
   "can/could you open…?", "hey Sangam, open…", "Sangam, please
   open…", "open image tab?", "open the image tab now", "switch
   to image tab", compound "open image tab & create a cat"
   (backend manifest + frontend mirror, drift-kept).

Chat journeys:
7. **Temporary chat wrote outside itself**: instant note/
   reminder/timer, spoken-replies setting, undo, what-needs-me
   (reads saved data into the transcript), /spec and open-surface
   all escaped the no-save promise. Refused plainly, draft kept;
   read-only instant commands (stop/time/date/calculate/help)
   still work.
8. Tune was silently ignored in temporary chat (backend default
   temperature 0.7, no reply limit) while the Tune controls
   stayed visible. Same temperature/limit as saved chat now.
9. Continue (truncated reply) dropped the original tool
   selection and reply format that regenerate restores — a
   continued reply could use tools the user had narrowed away.
10. Multi-word chat search required the exact phrase in one
    message ("cat budget" found nothing when the words sat in
    different messages). Every word must now match somewhere in
    the chat; a quoted search keeps exact-phrase semantics.
    FTS bindparams are per-clause so recursion cannot collide.

Markdown / speech:
11. Maths was injected where $ is not maths: inside link
    destinations (`[price](https://e.com/$a$b)` broke the link),
    indented code blocks, four-backtick fences containing ```
    lines, reference definitions, autolinks. Those spans are
    protected verbatim. `$$$y$$$` nested a broken inline span
    inside display maths; ```` ```mermaid title=Flow ```` (info
    string) rendered as plain code, not a diagram.
12. Frontend `cleanForSpeech`: reference-style links/definitions
    leaked brackets/URLs, table separators without outer pipes
    and setext underlines were spoken, entities beyond the XML
    five (`&mdash;`, `&copy;`, `&#8212;`) were read by name,
    link destinations with parentheses left a stray `)`, maths
    dollars were spoken, autolink emails vanished.
13. Server `_clean_for_tts` (voice answers, studio, lesson
    player) spoke raw markdown the frontend already handled:
    unclosed/tilde fences in full, URLs letter by letter, table
    pipes, footnote markers, entities, quotes, snake_case. Same
    floor as the frontend cleaner now.

Voice:
14. Dictation your-words cascaded: "automation" → "ai workflow"
    was then re-matched by "ai" → "artificial intelligence".
    One pass now; written forms are never re-matched.
15. Dictation: "uh-huh" lost its first half to filler removal;
    spoken quotes floated ("“ sangam ”"); "e.g. the" became
    "E.g. The"; pronoun "i" stayed lowercase mid-sentence.
16. Voice-approval sensitive check was spelling-sensitive again:
    `server__delete_file`, `file_delete`, `remove_note`,
    `email_send`, `delete-file`, `mcp:delete_file`, `run_shell`,
    `enable_automation`, `charge_card`, `git_push` all slipped
    past the prefix check. The sensitive verb anywhere in the
    name, under any separator, is tap-only now.
17. Clear spoken decisions decided nothing: "please approve",
    "approve please", "yes do it", "okay yes", "allow please",
    "go ahead please", "no don't", "don't do it", "never mind".
    Hedged/mixed still decides nothing.
18. Barge-in monitor: `createMediaStreamSource`/analyser setup
    throwing left the microphone stream open with no monitor
    (same leak FIX7 closed for the AudioContext constructor).

Jarvis executor floor:
19. Tool selection: a NaN/inf embedding component poisoned every
    score — sort order arbitrary and scores not even valid JSON
    on the run record. Non-finite is unknown (ranks last).
20. Tool selection verb forms: "creating a daily automation"
    did not force-include `create_automation`, so narrowing
    could drop the very tool the sentence asks for.
21. VAD: a truncated stereo/24-bit WAV raised a raw numpy
    reshape error; `frame_ms=0` divided by zero. Plain
    `ValueError`s now.

## Verification

- New `tests/test_fix8_chat.py`: **21 tests**, 19 failed on
  baseline as first written (2 weak pins strengthened to fail),
  **21/21 pass after** (isolated runner, `/dev/shm/f8chat`).
- Neighbours (isolated, `--cached-embeddings` where noted):
  fix8+fix7 chat/jarvis/customer + fix6 chat/jarvis **119 passed**
  after one stale shape pin updated in place (first `/spec`
  regex now sits in the temporary guard; intent preserved);
  p47 voice + p48/p49 wake + tool-selection + p13/p14 search
  perf **117 passed**; fix8+fix7+fix6+fix5+fix4 chat/voice/
  jarvis + voice/voice2 + p46 chat experience + behaviour
  cluster **293 passed, 3 stale shape pins** (same `/spec` pin,
  first-`isInstantCandidate` pin, temporary-block window) —
  updated in place preserving intent, rerun of the three files
  **78 passed**; fix8 + fix5 speed **28 passed**.
- First-load: source gz still inside the unchanged 455,000
  budget; wire pin re-based to measured truth (320,398 ≤
  320,550; temporary guard + maths protection code), as the
  FIX7 seam did.
- JS `node --check` on all touched frontend files: OK.
  Ruff clean on the new test file; backend ruff findings on
  touched files are the pre-existing pattern (relative imports,
  counter globals) plus one more counter in the same style.
- Tabs/smoke not run in this hunt (coordinator seam step).
- Real mini local model not re-run (above).

## Honest remaining

- Owner laptop/phone/Windows retest pending after a push he
  instructs; nothing post-Phase-50 is on his laptop, no push
  made. Cold local-model first reply still seconds-scale.
- Temporary-chat guard is a blocklist of write/read instant
  shapes plus open-surface and /spec; a future instant command
  that writes must be added there (noted in code comment class).
- Indented-code maths protection also covers list-continuation
  paragraphs indented 4+ spaces after a blank line — maths
  there renders as text; fenced code is the common shape.
- Multi-word search is AND-of-words (superset of phrase);
  quoted search is exact. Diacritic-insensitive find-in-chat
  and sidebar search remain as before (case variants only).
- Barge-in is level-based and can false-trigger on speakers;
  realtime spoken conversation still needs a live voice engine
  (SG-0676 Partial); wake word not shipped/faked. Spoken
  approval remains strict by design.
- The 4 Partials stay Partial: SG-0095, SG-0184, SG-0189,
  SG-0676. No zero-defect claim.
