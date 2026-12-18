# FIX11-CHAT — chat / voice / Jarvis defects (round 11, worker A)

Base `a5f4c3d7`, branch `fix11-chat`. Phases stopped; no new
features/tools/settings, no push. Counts unchanged (729/4/0).

## Defects fixed

1. **Instant reminders**: spelled-out times (`in two hours`,
   `at five pm`), month-first dates (`on Dec 12`), recurrences
   (`each day`, `every 2 days`, `twice a day`), an incomplete
   `in 2`, and `next day` / `day after tomorrow` saved no-time
   reminders that would never announce. Compound stated times
   (`by 5 pm tomorrow`, `at 5 in the evening tomorrow`,
   `this evening at 5 pm`) fired at one time with the other
   buried in the title. All now fall to the model (FIX6 rule).
2. **Instant notes**: `note down that buy milk` /
   `make a note saying that …` saved the conjunction as note
   text. Verbatim colon text and demonstrative "that cat" keep.
3. **Candidate parity**: backend accepted `time is it`,
   `today is it`, `today please` and `please Sangam, note: …`,
   but the frontend candidate check never sent them (model or
   nothing offline). Candidate, undo intercept, open-surface
   prefix (JS + backend manifest) and the Temporary-chat block
   all recognise the same `please Sangam` prefix — the block
   first, so a temporary note cannot save outside the chat.
4. **Voice approval**: destructive/egress verbs on external
   tools (`disable`, `deactivate`, `drop`, `truncate`,
   `overwrite`, `deploy`, `merge`, `commit`, `reset`, `kill`,
   `terminate`, `shutdown`, `email`, `message`, `notify`) were
   voice-approvable; now tap-only. Clear spoken forms
   (`yes thank you`, `do it please`, `confirm it`,
   `no thank you`, `deny it please`, `don't approve`, …)
   decide like their siblings; hedged forms still decide
   nothing.
5. **Dictation**: `hello i.e. this` became `Hello I.e. this` —
   the abbreviation's i was capitalised as the pronoun.
6. **Speech cleaning** (server + browser alike): `a_b_c` was
   spoken `a bc`, a URL ate its sentence-ending full stop
   (`see link Next`), `##Title` and nested `>>` quotes were
   spoken raw.
7. **Dictation target**: cancelling a dictation (or a recorder
   error) left the target field set, so the next plain mic
   dictation landed in the old field instead of the composer.
8. **Tool selection**: irregular/ied/using verb forms
   (`copied`, `sent`, `wrote`, `made`, `built`, `ran`,
   `using`, `used`, `studies`) never matched the tool-name
   verb, so narrowing could drop the asked tool.
9. **Tiny local model**: `booking a flight`, `scheduling a
   meeting`, `reminding me at 5`, `is it raining`, `who won`
   skipped the tool/live-info loop on verb form alone and the
   tiny model answered from memory. Intent matching now stems
   verb forms; plain `hi` / `explain gravity` stay direct.
10. **Night prefs**: non-string setting keys crashed
    `sorted()` with TypeError, escaping the fail-closed
    corrupt-prefs salvage (telling FIX10 parity).
11. **Draft recovery**: opting out (or signing out) in another
    browser tab removed the snapshot there, but this tab kept
    saving and resurrected recoverable text after the opt-out.
    The storage event now disables this tab too.
12. **Temporary chat**: attachment parts sent to the no-save
    endpoint were silently dropped from the wire, so the model
    answered about an image it never saw. Refused plainly
    (422, text-only) instead.
13. **Streaming**: a named SSE notice frame
    (`citation_grounding`, `output_validation`, …) on a legacy
    stream landed its JSON in the reply text. Only plain
    message frames carry legacy tokens now.

## Evidence

- `tests/test_fix11_chat.py`: 13 regression tests, all failed
  before the fix, all pass after (isolated runner,
  `--cached-embeddings`, scratch `/dev/shm/sangam-fix11chat`).
- Related suites (fix6–fix10 chat/jarvis, p47 voice/telling,
  p48 night/undo, p7-1 temporary, p4-g6 draft, p3-34 tool
  selection, p38 local model): 233 passed before /dev/shm
  filled (ENOSPC from parallel batches); the two files cut
  off by ENOSPC were re-run green — p38 in the same scratch,
  p3-34 (19 passed) with a disk scratch dir. First-load pin
  (`test_first_load_excludes_surface_layer`) still holds.
- Ruff clean on the new test file; JS modules parse
  (`node --check`).

## Honest remaining

- Spelled-out reminder times fall to the model rather than
  being parsed instantly — honest, but a no-model user still
  cannot set `in two hours` instantly.
- Cold first local-model reply is still seconds-scale without
  a warm trigger; no live Ollama/voice-engine run was
  available here, so warm/speed is proven by unit behaviour,
  not timing.
- Wake word, live voice engine (SG-0676) unchanged.
- Owner laptop/phone retest still pending a push he instructs.
