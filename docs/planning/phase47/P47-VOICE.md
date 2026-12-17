# P47-VOICE — voice = Jarvis (REQ-C P0)

Branch `p47-voice` from `db5f70f8`. Coordinator merges; no push, no
packaging. Traceability stays **729 / 4 / 0**; **SG-0676 stays
Partial** (no live real-time voice engine — never faked). Voice
cloning (flagged) not built. Language expansion held. No API keys.

## What shipped

- **Voice tools = text tools, by construction.** A voice session
  (chat composer → More → **Voice conversation**) transcribes the
  spoken turn and sends it through the *same* chat send a typed
  turn uses: same model, same tool registry (65 tools at base),
  same capability narrowing, same approval gate, same transcript.
  There is no voice-only allowlist to drift. `GET /voice/manifest`
  derives the set from the live registry; the parity pin in
  `tests/test_p47_voice.py` fails if voice ≠ chat beyond the one
  recorded exception: the chart pair (`create_bar_chart`,
  `create_line_chart`) is conditional in **both** modes (offered
  when the turn asks for a chart).
  The old `/voice/ask` stays a small read-only utility
  (`web_search`, `calculate_arithmetic`, no model) and the manifest
  says plainly it is not the voice conversation.
- **Spoken replies by default in session.** Reply completion speaks
  (server TTS → browser `speechSynthesis` fallback, markdown/code
  cleaned for speech) whatever the standing auto-speak setting
  says; ending the session restores the user's settings untouched
  (session flag is never persisted). **Captions**: a calm caption
  bar (`aria-live`) mirrors hearing / you-said / reply, and the
  full text is in the chat transcript as always.
- **Dictation anywhere (inside Sangam).** Ctrl+Shift+Space dictates
  into the focused field/composer, now inserted **at the caret**
  (selection replaced, spacing fixed); password/secret fields and
  `data-no-dictation` opt-outs are never dictated into. When no
  server STT engine exists and the user turned on **Browser voice
  typing**, dictation/session use the browser recogniser with
  interim captions (the setting already warns the browser may
  process audio with its vendor; never enabled silently).
  Typing into *other apps* is not possible from a web app — that
  waits for the desktop app, and the UI/manifest say so.
- **Barge-in.** Tap **Interrupt** or the microphone to stop Sangam
  talking and listen instead; or speak loudly while it talks
  (microphone level monitor, sustained-loud threshold, grace
  period, stream closed when speech/session ends). Honest limit:
  speakers can be mistaken for your voice — headphones work best;
  tap always works. Cancel is clean in every state (fetch abort,
  audio release, `speechSynthesis.cancel`, late replies ignored;
  Escape ends the session; a cancelled utterance inserts/sends/
  decides nothing).
- **Voice approval = spoken yes/no + on-screen card.** Approval
  cards gain **Answer by voice**; a clear short yes/no decides an
  ordinary approval exactly once via
  `POST /voice/approval-decision` (tool read from the pending
  tray/durable approval, owner-scoped — never trusted from the
  client). **Sensitive actions** (delete / publish / spend / send /
  activate / run bash / execute code / git commit — a superset of
  the chat approval gate, pinned) and unclear speech decide
  **nothing**: the response and card say a tap on Allow/Deny is
  required. An approval arriving mid-session is announced in the
  caption and spoken once, with the tap rule stated for sensitive
  ones.

## Honest gaps (not faked)

- **Wake word: not shipped.** No on-device wake-word engine is
  bundled; browser speech recognition is not on-device in every
  browser (audio may go to the browser vendor), so an
  always-listening phrase would be neither private nor honest.
  Design recorded in `backend/voice/session.py` (`WAKE_WORD`) and
  `/voice/manifest`: a future owner-approved on-device keyword
  model with a visible listening indicator should only start the
  same voice session — never a separate command path. Adding one
  now would mean a new heavy dependency/model plus an always-on
  microphone decision that is the owner's to make.
- **Live speech-to-speech: no.** Turn-based voice over the
  configured STT/TTS engines or browser fallback. SG-0676 Partial.
- **Speak-to-interrupt** is level-based, not echo-cancelled VAD;
  false triggers on loud speakers are possible (tap is the
  reliable path). A real AEC/VAD engine is future work.
- **Not proven on the owner's laptop/phone.** Tests use fake
  STT/TTS and static frontend pins; real microphone, browser
  voice typing, and speaker behaviour need his retest after merge
  + push/pull. No claim of "perfect" voice is made.
- Voice session lives in the pinned chat composer; workspace chat
  tabs get dictation/auto-speak settings as before, not the
  session toggle.

## Files

- `mainfiles/backend/voice/session.py` (new) — manifest, sensitive
  classification, strict spoken-decision parser, wake-word record.
- `mainfiles/backend/api_routes/voice_routes.py` —
  `GET /voice/manifest`, `POST /voice/approval-decision`.
- `mainfiles/backend/api_routes/ambient_routes.py` — strip items
  carry `voice_sensitive` (single source of truth).
- `mainfiles/frontend/js/features/voice/session.js` (new) — session
  state, caption bar, barge-in monitor, approval announcement.
- `mainfiles/frontend/js/features/voice/controller.js` —
  dictate-once, caret dictation, browser-STT fallback, clean cancel.
- `mainfiles/frontend/js/features/voice/voice.js` — session wiring,
  spoken-by-default, settings explanation.
- `mainfiles/frontend/js/features/approvals/strip.js` — Answer by
  voice + `sangam:approval-pending`.
- `mainfiles/frontend/index.html`, `css/style.css` — caption bar,
  Voice conversation toggle (composer More, not the crowded row).
- `ARCHITECTURE.md` route rows + drift pins (routes 1329→1331,
  frontend JS 157→158) — coordinator reconciles counts across
  Phase 47 branches at consolidation.
- `tests/test_p47_voice.py` (new, 33 tests).

## Tests (isolated, scratch `/dev/shm/p47voice`)

- `test_p47_voice.py` — 32 passed, then 33 with frontend pins.
- `test_p47_voice + test_voice + test_voice2` — **64 passed**.
- `test_p3_72_ambient + test_docs_routes_drift +
  test_opt8_frontend_perf + test_design_tokens` — 39 passed,
  2 drift failures (new routes/JS file) fixed by the pin/row
  updates above; `test_docs_routes_drift` then **3 passed**.
- `node --check` clean on all touched JS.
