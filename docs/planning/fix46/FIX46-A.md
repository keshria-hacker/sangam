# FIX46-A — chat/K18: suggestion-chip long-ask drop

Phases stopped, no new features, no push/ZIP. Base `dd421af6`.
Branch `fix46-a`, worktree `~/workspace/sangam-fix46-a`.
DESIGN.md read before UI wording; no geometry/CSS change.

## K18 root cause (traced, reproduced)

FIX45-E evidence: long ask dropped pre-provider, no Ollama
`/api/chat`, "could not reach a model", draft kept + Retry, 401
console errors, `network_error`. Not payload size, timeout, or
suggestion generation:

1. The probe logged in via API for K16/K17. Sangam keeps ONE
   signed-in browser by design (F04: `_create_session` deletes
   prior sessions; phone device tokens are separate), so that
   login superseded the browser session. The K18 UI ask then
   died **401 before any provider call** — hence no Ollama log,
   short API asks with the fresh token still worked, and Retry
   (same dead session) could never work.
2. Real product defect: chat labelled **every** pre-provider
   HTTP status `network_error`, so a superseded sign-in told
   the owner "could not reach a model, check your internet".
   Same mislabel hit 403/413/422/429/5xx. `streamChatCompletion`
   also bypassed the 401 cleanup/device-auth signal, and
   `plainApiMessage` had no 401 wording.

Reproduced at API level in tests: second login → first token's
`/api/chat/stream` = 401 "Your session has expired…" plain,
pre-provider.

## Defects fixed (3 groups)

1. **Status-true chat errors.** ApiError → `session_expired`
   (401, not retryable, title "No reply — your sign-in has
   ended", guidance names the one-signed-in-browser rule,
   sign in again, message kept), `forbidden` (403 reload),
   `too_large` (413), `invalid_request` (422), `rate_limit`
   (429), `sangam_error` (5xx, "before the model was reached").
   Only status 0 (fetch itself failed) is `network_error`.
   Provider stream errors unchanged.
2. **http.js 401 parity.** Plain 401 message; stream path now
   clears the dead cross-origin token (only if still the sent
   one) and raises `sangam:device-auth` like other calls.
3. **Probe session reuse.** FIX45-E probe reuses the browser's
   own token for K16/K17/K19/K20 API legs instead of a fresh
   login that kills the UI session before K18.

## Verified held (no change needed)

Transparent output (`.msg.assistant`/`.msg-body`/
`.assistant-response` background transparent, no border/shadow;
FIX45-E computed `rgba(0,0,0,0)`), length-limit Continue
(auto-continue local+Auto+capped ×2, manual Continue otherwise,
chips hidden after truncated/short/unclosed-code replies),
suggestion relevance gates (≥80 chars, plain/specific filter,
backend clean/heuristic), composer geometry untouched this
round (788×100 desktop, 374×102 phone held from FIX45-A;
nothing random moved).

## Tests

`tests/test_fix46_a_chat.py` (7). Isolated scratch
`/dev/shm/sangam-fix46a`: fix46-a + fix45-a + fix45-e2e
**22 passed**; fix11 second-login **1 passed**; p39-chatfix +
fix41-a + fix41-b **31 passed**. JS `node --check` clean.

## Honest remaining

- K18 chip click itself still needs a live mini-model probe
  re-run (now unblocked) and the owner's laptop retest; not
  claimed proven here. Single-session design kept deliberately
  — signing in elsewhere still ends this browser, now told
  plainly instead of as a network failure.
- Continue button UI click and chip relevance on real replies
  remain owner-retest proof. No zero-defect claim.
