# FIX10-CHAT — chat / voice / Jarvis defects (round 10, worker A)

Base `c4c26455`, branch `fix10-chat`. Phases stopped; no new
features/tools/settings, no push. Counts unchanged (729/4/0).

## Defects fixed

1. **Instant reminders**: a stated time with >4 digits
   (`in 10000 days`, `in 100000 minutes`, leading or trailing)
   slipped past every time pattern and saved a no-time reminder
   that would never announce. Now falls to the model (FIX6 rule).
2. **Instant notes/reminders**: filler-only `note that` /
   `note down` / `note saying` saved the filler word as the note;
   `remind me tomorrow` saved a no-time reminder titled
   "tomorrow". Both now fall through.
3. **Instant arithmetic**: `calculate (2+3)*4` fell to the model
   (nothing offline); bracketed expressions parse in backend and
   the frontend candidate check.
4. **Instant undo**: `undo please` / `please undo` / `undo now`
   bypassed the frontend undo intercept, so the backend honestly
   said nothing to undo while the instant note/reminder stayed
   saved. Intent-key session map is now bounded (64).
5. **Speech cleaning**: `5 < 6 and 7 > 4` was spoken as `5 4` —
   the HTML strip ate the comparison as a tag. Only tag-shaped
   spans strip now, server and browser cleaners alike.
6. **Chunked TTS**: engine exceptions escaped raw, empty chunks
   joined into silent audio, and only the last chunk's mime was
   checked (mixed formats joined). Same plain-failure floor as
   single `synthesize()`.
7. **Streaming**: a malformed frame after `message_end` turned a
   complete, saved reply into a failure (the FIX5 error-frame
   rule now covers malformed frames; `terminalKind` set).
8. **Composer draft / temporary**: New chat or Temporary-on from
   a fresh unsaved chat silently dropped the typed draft and
   queued follow-ups (only saved chats were remembered, and the
   stored new-chat draft was discarded). Fresh drafts are
   remembered, the stored draft survives Temporary and returns
   when it turns off, and the debounced snapshot no longer
   overwrites a stored draft with the cleared box.
9. **Tool selection**: doubled-letter past tense (`stopped`,
   `cancelled`) stemmed to `stopp`/`cancell`, never matching the
   tool-name verb, so narrowing could drop the asked tool.
10. **Dictation your-words**: duplicate heard forms differing by
    case/padding (`AI`/`ai`) silently picked one written form by
    dict order. Refused plainly (422) like other bad maps.
11. **Local model context**: image turns sized `num_ctx` from the
    caption alone (media parts counted nothing), while list
    content str()'d its base64 into a max-tier reload. Text parts
    plus a fixed per-media allowance now size the tier.
12. **Undo/telling**: an offset-aware journal datetime dropped its
    offset instead of converting to UTC (hours of shift on
    restore); non-string telling source keys crashed validation
    with TypeError, escaping corrupt-prefs salvage.
13. **Voice approval**: egress/access/install verbs on external
    tools (`transfer`, `share`, `export`, `grant`, `revoke`,
    `install`, `restore`, `clear`, …) were voice-approvable; now
    tap-only. Clear spoken forms `approve it please`,
    `yes thanks`, `cancel that` decide like their siblings.

## Evidence

- `tests/test_fix10_chat.py`: 13 regression tests, all pass
  (isolated runner, `--cached-embeddings`,
  scratch `/dev/shm/sangam-fix10a`).
- Related suites pass: fix6–fix9 chat, p47 voice/telling, p48
  undo, p3-34 tool selection, p38 local model, p7-1 temporary,
  p4-g6 draft (189 passed); fix9-jarvis + p50/p51 jarvis +
  voice (30 passed).
- First-load pin still holds (`test_first_load_excludes_
  analytics_metrics`, source gz ≤ 453,500 of 455,000 budget);
  JS comments trimmed to fit rather than re-basing the pin.
- Ruff clean on the new test file; backend files carry only
  pre-existing function-level findings.

## Honest remaining

- Draft preservation across Temporary is in-memory + snapshot;
  a reload mid-Temporary still discards temporary text by design,
  and the kept saved draft returns via recovery, not instantly.
- `hello period drama` dictation still reads "period" as spoken
  punctuation (recorded deterministic limit; raw text stays).
- Cold first local-model reply is still seconds-scale without a
  warm trigger; no live Ollama/voice-engine run was available
  here, so warm/speed is proven by unit behaviour, not timing.
- Wake word, live voice engine (SG-0676) unchanged.
