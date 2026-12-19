# FIX49-E — customer E2E journeys + defects found

Phases stopped, fix-only, no push/ZIP. Base `93a89fbb`.
Branch `fix49-e`, worktree `~/workspace/sangam-fix49-e`.

Probe: `tests/e2e/probe_fix49_e2e.py` — real backend +
Chromium, REAL qwen2.5:0.5b via ollama on 127.0.0.1:11499
(started from `~/workspace/local-models/ollama`, models in
`~/workspace/local-models/models`), browser session token
reused for API legs. Final run: **10/10 PASS**. Earlier runs
in this slice failed J03/J04/J10 — those failures were the
defects below, reproduced before fixing.

## Journey table (final run)

| Check | Journey | Result |
|---|---|---|
| J01 | cold start healthy | PASS (13.0 s) |
| J03 | FIRST model send right after sign-in, no re-send | PASS (10 s) |
| J02 | welcome, Shift+Enter newline, instant words-count, transparent output | PASS (`rgba(0,0,0,0)` ×2) |
| J04 | rename unicode, search Hindi + literal `%`, export, archive hides, delete, re-delete 404 | PASS |
| J05 | upload txt ok, no-extension plain, exe plain 415 | PASS |
| J06 | instant count/currency/lakh-crore forms, look-alikes fall | PASS |
| J07 | settings invalid plain 422; Design your Sangam preset applies + persists reload | PASS |
| J08 | analyze/research/code streams (real 0.5b), code-run unicode + div0 plain | PASS |
| J09 | logout, old token plain 401 | PASS |
| J10 | backend log: no Traceback | PASS |

Exploratory passes also covered: Enter sends, draft kept on
whitespace-only send, wrong-password/logout, code-run empty/
bad-language/input() plain refusals, settings bogus theme/
fontSize 422, search no-results wording, empty .txt accepted
(deliberate), chat-create requires a known model id
(`ollama::qwen2.5:0.5b`).

## Defects fixed (5 groups)

1. **First send refused / silently cancelled while models
   load.** Sending right after sign-in (catalogue still
   loading) got "Connect a model first" with Ollama
   connected; draft kept, manual re-send needed. The
   composer now waits for the catalogue (toast "Loading
   your model — your message will send…", Escape/edit
   cancels, 120 s cap then plain "Still loading"). Waiting
   exposed a second silent cancel: startup loads replace
   the history object (and empty attachments array), so
   `isCurrentSend()` identity checks killed the send with
   no message. Same chat + history ready now counts as the
   same send; switching chats still cancels.
2. **Instant forms fell through** to the model / connect-
   model refusal: "words count …", "count the words …",
   "how many words are in …", "letters count …", "count
   characters …", "characters in …", "2 crore kitna hota
   hai", "100 usd to inr" / "100 dollars in rupees".
   Currency answers honestly that a live rate is needed —
   never a guessed rate. Frontend candidate patterns added
   to match. Look-alikes ("currency in india essay",
   "crore story") still fall through.
3. **Upload with no extension** read "Unsupported file
   type: .." — now "This file has no extension, so Sangam
   cannot tell its type… Rename it with one of those
   extensions and try again."
4. **422 shown generically in the UI** ("Check the fields")
   even though the server named the field and limit (e.g.
   rename title over 200 characters). `plainApiMessage`
   now maps the first field error to plain words ("Title
   is too long — use at most 200 characters.").
5. **Auto-title race 500.** Deleting a chat while its
   auto-title model call was still running made the commit
   raise `StaleDataError` (500 + Traceback, reproduced in
   J10). Now plain 404 "Chat not found".

## Tests

Regression pins `tests/test_fix49_e.py` (8). Isolated
scratch `/dev/shm/s49e`: fix49-e + fix48-e + fix47-e +
fix46-e2e **26 passed**. JS `node --check` clean on all
touched files.

Pre-existing, not this slice: `tests/test_p18_ui11.py::
test_everyday_tools_truthful_states` fails at base
`93a89fbb` too (stale wording pin in calendar/life.js,
untouched here).

## Honest remaining

- J03 is timing-sensitive: it passed the final run and a
  diagnostic run, and failed earlier runs before the
  history-identity fix; one green run under shared-box load
  does not prove every cold start. Owner laptop retest is
  the real proof.
- 0.5b reply quality is 0.5b-class (preamble/thinking-style
  text in replies seen in diagnostics; "SangamFix49, what
  can I assist you with" instead of the exact reply once).
  Journey completed; bigger model on owner's laptop is the
  proof.
- "characters in my story essay" is counted as characters
  of that text (handled) — same semantics as the existing
  "word count …" prefix; recorded, not claimed a defect.
- Media engines, live providers, LAN QR pairing with a
  real phone unexercised. No zero-defect claim.
