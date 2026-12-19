# FIX13-CHAT — chat / voice / Jarvis defects (round 13, worker B)

Base `d51b414f`, branch `fix13-chat`. Phases stopped; no new
features/tools/settings, no push. Counts unchanged (729/4/0).

## Defects fixed (9 groups)

1. **Instant reminders**: stated times still saved no-time
   reminders that would never announce (`at 5.30 pm`, bare/this
   weekday, `in the morning/evening`, `after 5 pm`, `around 5`,
   `in 2 years`, `on 25/12`, ISO date, `in half hour`, leading
   `tomorrow call home`, `tomorrow 5 pm`) or fired at a wrong
   time with the stated one buried in the title (`on monday at
   5 pm`, `tonight at 9 pm`, `next week at 9 am`, `later today`,
   `5 pm tomorrow`). All now fall to the model (FIX6 rule).
   Recurrences `hourly` / `every hour` / `every 30 minutes`
   likewise. Comma amounts (`in 1,000 minutes`) and
   `by tomorrow` now parse with clean title (was no-time /
   title "… by").
2. **Candidate parity**: FIX12 backend date forms (`date`,
   `what day is today`, `which day is today`, `tell me the
   date`) and spoken arithmetic (`15 percent of 200`,
   `7 times 8`, `100 divided by 4`) were never sent by the
   frontend candidate check, so they fell to the model (or
   nothing offline). Backend plain arithmetic also accepts
   comma amounts (`calculate 1,000 + 500`).
3. **Voice approval**: inflected/concatenated sensitive verbs
   (`deletes_file`, `file_deletion`, `publishing_post`,
   `deletefile`, `sendemail`, `paid_invoice`, `dropped_table`,
   `notified_user`) and execute/spend/destructive siblings
   (`run_script`, `book_flight`, `order_food`, `format_disk`,
   `restart_service`, `lock/unlock`, `post`, `reply`,
   `forward`) were voice-approvable; now tap-only. Ordinary
   creates/reads (`write_file`, `create_note`,
   `cancel_delegation`, `runtime_status`, `list_agents_skills`,
   `get_clock`, `list_notebooks`) stay voice-approvable.
4. **Spoken decisions**: clear forms (`yup`, `okay do it`,
   `please do it`, `yes go ahead please`, `sure go ahead`,
   `yes approve it`, `do not do it`, `please don't`,
   `stop please`, `deny/reject please`, `never`, …) decided
   nothing; hedged forms (`sounds good`, `fine`, `not now`)
   still decide nothing.
5. **Tool selection**: `-es` plurals stemmed to
   `watche/fixe/classe/statuse`, never the tool-name word;
   irregular pasts/plurals (`chose`, `drew`, `gave`, `got`,
   `saw`, `spoke`, `forgot`, `spent`, `went`, `children`, …)
   never matched, so narrowing could drop the asked tool.
   `ss/us/is` endings (`status`, `analysis`, `class`) are no
   longer stemmed as plurals.
6. **Tiny local model**: `message/call/buy/order/pay/transfer`,
   `set a timer/alarm`, `paint`, `transcribe`, `merge`,
   live `snow/temperature/traffic`, `reminders` (stemmed to
   reminder, never the listed remind), `songs/videos/record/
   lock/text` stripped the tool/live-info loop and the tiny
   model answered from memory. Plain `hi` / `explain gravity`
   stay direct (warm/speed path protected).
7. **Speech cleaning** (server + browser alike): table edge
   pipes were spoken as leading/trailing commas
   (", Name , City ,"), empty cells as double commas, and
   emoji by name. Tables now read "Name, City Ana, Pune".
8. **Telling ack-all**: telling/source switched off hides
   tellings in the digest, but ack-all still dismissed them
   unseen (FIX4 principle). Ack-all now only dismisses what
   he can see.
9. **What needs me**: an info reminder/calendar/approval
   listed in its own section and again under Updates,
   double-counted in the summary/counts.

## Evidence

- `tests/test_fix13_chat.py`: 9 regression tests, all failed
  before the fix, all pass after (isolated runner,
  `--cached-embeddings`, scratch `/dev/shm/sangam-f13b`).
- Related suites fix6–fix11 chat/Jarvis + fix13: 166 passed.
- p47 voice/telling, p48 undo, p50 Jarvis, streaming,
  p3-34 tool selection: 71 passed + 1 ENOSPC (/dev/shm full
  from parallel batches) re-run green alone. First-load pin
  (`test_fix12_chatbox.py::test_first_load_budget`) passes.
- Ruff clean on the new test file (backend findings are
  pre-existing); JS modules parse (`node --check`).

## Honest remaining

- Spelled-out/unsupported reminder times fall to the model
  rather than being parsed instantly — honest, but a no-model
  user still cannot set them instantly.
- Cold first local-model reply is still seconds-scale without
  a warm trigger; no live Ollama/voice-engine run was
  available here, so warm/speed is proven by unit behaviour,
  not timing.
- Wake word, live voice engine (SG-0676) unchanged.
- Owner laptop/phone retest still pending a push he instructs.
