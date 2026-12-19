# FIX21 backend (worker, base 5efb76b0, phases stopped, no push/ZIP)

Probes (synthetic DB, mock provider): pagination fuzz across every
list route (limit/offset negative/huge — clean, clamped), corrupt
rows (garbage dates/status/pinned degrade to epoch, clean),
calendar/budget/life/everyday edges, chat lock + unknown/no-key
model draft paths, deletes with children, telling/undo/night
(clean after FIX20), gateway idempotency, blank-text creates.
5 defect groups fixed:

1. **Gateway Idempotency-Key** — was check-then-act: concurrent
   twins both missed the replay lookup and both spent; a streaming
   retry bypassed the lookup and spent again; the key was not
   scoped by endpoint, so /v1/responses replayed a
   chat.completion body; /v1/messages ignored the key entirely.
   Now one in-flight claim per (user, endpoint, key): same-body
   twins wait then replay (or run themselves if the first attempt
   failed and stored nothing), different body is a plain 409 even
   mid-run, and a streamed run leaves a tombstone so a retry is
   told plainly to use a new key instead of re-spending.
2. **Blank-text saves** — whitespace-only chat-create title
   (now defaults to "New chat"), artifact title on create (now
   "Untitled") and rename (plain 422), prompt title/body on
   create + update (plain 422), notebook-note title on create +
   rename (plain 422; a blank rename also rewrote every [[link]]
   to the blank title).
3. **Goal/task description bounds** — description was unbounded:
   a 2 MB goal description saved whole and rode every goals-list
   response. Capped at 10,000 chars (assignee/work-ref/status/
   priority bounded too), plain 422, nothing half-saved.
4. **Split-expenses correctness** — a string "among" split
   character-by-character ("AB" silently split between A and B),
   True read as 1.00, a sub-paise amount rounded to zero and
   vanished while the answer said ok, and a long-named payer was
   told they were not in the people list. All plain refusals /
   consistent truncation now.
5. **Prompt use_count race** — read-modify-write lost concurrent
   increments; one atomic UPDATE now.

Tests: `tests/test_fix21_backend.py` (6 passed) plus fix20
backend, fix19 gateway byte-bound, p8 gateway idempotency +
responses (9 passed), via `run_isolated_tests.py
--cached-embeddings --scratch-dir /dev/shm/sangam-fix21-backend`.
Neighbour everyday/fix16 reruns hit /dev/shm ENOSPC from parallel
workers (and the embeddings fixture without --cached-embeddings);
no code failure seen in them.

Honest remaining: a streamed gateway answer still cannot be
replayed (tombstone + plain 409 is the truthful answer); goal/task
descriptions already stored over the cap still ride lists until
edited; voice engines absent here. No zero-defect claim.
Counts 729/4/0.
