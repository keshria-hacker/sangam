# FIX50-E — customer E2E journeys + defect found

Phases stopped, fix-only, no push/ZIP. Base `03470c59`.
Branch `fix50-e`, worktree `~/workspace/sangam-fix50-e`.

Probe: `tests/e2e/probe_fix50_e2e.py` — real backend +
Chromium, REAL qwen2.5:0.5b via ollama on 127.0.0.1:11499,
plus a second no-model backend. Three runs: run 1 (shared-box
load avg ~11) 10/13, run 2 13/14, final run after the fix
12/14. Failures below are recorded honestly per run; the
draft failure was the defect fixed here.

## Journey table (final run, after fix)

| Check | Journey | Result |
|---|---|---|
| J01 | cold start healthy, no Traceback | PASS (8.2 s) |
| J02 | welcome (Namaste) → create account in UI → composer | PASS |
| J03 | chat answers (real 0.5b); output transparent measured | PASS (`rgba(0,0,0,0)` ×2, border 0, shadow none) |
| J04 | suggestion chip shown, click sends it, reply | FAIL final run (reply 163 chars — under the 240-char heuristic gate, model chips cleaned away, none shown by design); PASS run 2 (chip "Give me a simple example" sent + answered) |
| J05 | draft preserved across reload; chat restored | PASS after fix (FAIL run 2 — the defect below) |
| J06 | analyze / research / code streams (real 0.5b) | PASS (200, no stream error ×3) |
| J07 | code ask in UI + Run button | FAIL final run (0.5b wrote `6*7` without `print`, Run honestly showed "(no output)"); PASS run 2 (output `42`) |
| J07b | stop generating mid-reply | PASS (generation stopped, plain state) |
| J08 | length-limited reply → Continue reply click grows text | PASS (truncated persisted, button shown, text grew) |
| J09 | customization preset applies + persists reload | PASS |
| J10 | logout; wrong password plain 401; login again | PASS |
| J11 | no-model: honest "Connect a model first", draft kept, instant command answers | PASS |
| J12/J13 | backend logs: no Traceback | PASS |

Exploratory diagnostics also covered: catalogue timing on a
no-model backend (~9–12 s to "No model yet" in UI under load;
send during that window queues with "Loading your model"
instead of refusing — FIX49-E behaviour, then honest refusal
once the catalogue lands empty), draft snapshot contents in
localStorage before/after reload (seeded chat, no model).

## Defect fixed (1 group)

**Draft in a saved chat invisible after reload.** Typing a
draft in an existing chat, then reloading, landed on a new
chat with an empty composer; the draft was still stored in
localStorage and only reappeared if the customer reopened
that chat by hand (reproduced seeded + in probe run 2, where
the first sent prompt resurfaced in the composer instead).
That broke the Settings → Privacy promise "Recover Chat
drafts on reload … so a failed reply or reload does not lose
your prompt". Boot now reopens the chat holding the newest
recoverable draft (`readRecoverableDraftChatId` in
draft_recovery.js, wired in app.js) — only when that chat is
still in the chat list (deleted/archived falls back to a new
chat), remembered-workspace chat still wins, and the draft
recovery opt-out still wins. Verified: seeded diagnostic
composer holds the draft after reload; probe J05 PASS.

## Tests

Regression pins `tests/test_fix50_e.py` (3). Isolated scratch
`/dev/shm/s50e`: fix50-e + fix49-e **11 passed**. JS
`node --check` clean on both touched files.

## Honest remaining

- Chip visibility depends on reply length/model output: a
  163-char reply earned no chips (heuristic gate 240 chars,
  model chips cleaned to <2). Hidden-beats-irrelevant is the
  recorded design, but a customer will often see no chips
  after short local-model replies.
- 0.5b code quality is 0.5b-class: asked for `print(6*7)`
  exactly, it twice wrote bare `6*7`; Run reported
  "(no output)" honestly. Bigger model on the owner's laptop
  is the proof.
- J07b stop was clicked before much text arrived; partial-
  reply Continue after a long partial was covered by J08's
  length path, not by a long stopped partial.
- Draft-chat reopen: an old draft in another chat will reopen
  that chat on boot until the draft is sent or cleared; a
  draft in an archived chat stays stored but does not reopen.
- Media engines, live providers, LAN QR pairing with a real
  phone unexercised. No zero-defect claim; owner laptop
  retest is the real proof.
