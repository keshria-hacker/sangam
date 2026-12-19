# FIX20 backend (worker, base 1ef1161f, phases stopped, no push/ZIP)

Probes (synthetic DB, mock provider, two accounts): chat
stream/temporary/drafts/side/multi/append-exchange/message-pair/
append-messages edges, voice instant/TTS/STT/VAD/summarize/
approval edges, Jarvis undo/telling/night owner-scope and corrupt
rows, races (8-thread night dedupe exactly-once, undo-last,
concurrent streams). Clean: unauth 401s, owner 404s, stream
validation, instant maths/reminders/idempotency, night caps and
dedupe, telling settings validation. 6 defect groups fixed:

1. **Append-messages save** — non-text content 500'd; unknown-role
   or blank messages were silently dropped while the answer said
   ok (Agent mode believed an unsaved turn had landed); count,
   content and evidence were unbounded. Now plain 422 before
   history advances, nothing half-saves, stream-aligned bounds
   (200 messages, 100k chars), oversized evidence degrades to
   NULL while the message text saves.
2. **Blank text** — whitespace-only edit blanked an assistant
   reply, a blank side/multi question spent a model call, and
   blank append-exchange/message-pair turns were saved into
   history. All plain 422 now. Drafts also loaded the whole chat
   to use its last 12 messages; newest 13 rows only now.
3. **Undo error words** — a damaged journal row surfaced the raw
   JSON parser message; other restore failures surfaced raw
   exception text to the person and the stored error. Plain
   words now; the entry stays pending for retry.
4. **Night cancel truth** — cancelling a just-started or finished
   task answered ok, so the screen toasted "Cancelled — it will
   not run tonight" for work that still ran/spent. Plain 409
   matching the Jarvis cancel tool; already-cancelled stays
   idempotent.
5. **Circuit-breaker jargon** — reached the person verbatim on
   the temporary stream and side/multi/draft/rewrite failures.
   Plain pause-and-retry words now.
6. **Telling spoken cap** — mark-spoken silently capped at 50
   ids, so a spoken batch past fifty was said again next poll.
   All ids marked in bounded chunks; the route list is bounded
   at 1,000 with a plain 422 past it.

Tests: `tests/test_fix20_backend.py` (6) plus fix19/fix18
backend, p48 night/undo, p47 telling/voice (75 passed) and
fix15 backend + p13/p14 capability (23 passed), all via
`run_isolated_tests.py --cached-embeddings --scratch-dir
/dev/shm/sangam-fix20-be`.

Honest remaining: an Agent-mode turn whose reply is blank or over
100k chars now fails the save plainly (draft-restore path) rather
than half-saving; voice engines absent here, so live TTS/STT legs
unexercised; wake word still not shipped. No zero-defect claim.
Counts 729/4/0.
