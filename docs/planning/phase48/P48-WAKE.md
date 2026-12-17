# P48-WAKE — wake-word feasibility (honest), instant no-model commands, egress honesty

**Date:** 2026-12-17 · **Base:** `f2efba2e` (Phase 47 complete) ·
**Requirements:** REQ-L-01/03/05/07/08, requirements README build
order #3 still-open items. SG-0676 (live realtime voice) stays
**Partial**. Gates honoured: no packaging, flagged decisions
untouched, language expansion held, no keys used or recorded,
no push.

## 1. Wake word — feasibility study and honest verdict

**Verdict: NOT shipped, because no real offline path exists
in-tree today, and shipping one now would mean a new dependency,
a model whose licence has not been cleared for Sangam, an
always-on microphone in a browser tab, and false-wake numbers
nobody has measured on the owner's laptop. Sangam does not fake
listening.** What shipped instead is the honest foundation:
push-to-talk (already present, now named as the wake path), a
clearly-labelled **disabled** Wake word setting in Voice
settings stating it is not available yet and why, and instant
commands so the moment you do speak/type, common things happen
with no model at all.

### What is actually in the tree (verified in code, 2026-12-17)

- No wake-word engine, model file, or microphone-capture code in
  the backend: `requirements.txt` has no openwakeword,
  pvporcupine, sherpa-onnx, vosk, pyaudio or sounddevice
  (pinned by `tests/test_p48_wake.py`). `onnxruntime` is present
  in the dev venv only as a transitive dependency (chromadb
  embeddings) — it is not a declared Sangam dependency and no
  wake model ships with it. kokoro / faster-whisper are optional
  lazy engines, not installed by default.
- The microphone exists only in the browser, only while
  dictating (`getUserMedia` in voice controller), plus a
  level-only barge-in monitor while Sangam speaks in a voice
  session (never records/sends, stream closed when speech
  ends). There is no always-listening stream to attach a wake
  detector to, and a browser tab that is closed listens to
  nothing — true wake word belongs with the desktop app /
  a native helper, which is gated until the owner says perfect.
- Browser `SpeechRecognition` continuous mode is **not** an
  offline wake word: it is not on-device in every browser and
  audio may go to the browser vendor (already recorded in
  `backend/voice/session.py` WAKE_WORD). Using it as "wake
  word" would be a privacy lie.

### Engines that exist outside the tree (web-checked 2026-12-17)

Search-verified this batch (vendor/project pages via search
results; nothing installed or run, no licence advice — each
must be re-checked at implementation time):

| Engine | Shape | Licence trap | Windows | Cost to Sangam |
|---|---|---|---|---|
| openWakeWord | Python, ONNX/TFLite, 80 ms frames, shared feature backbone; upstream claims 15–20 models real-time on one Raspberry Pi 3 core (author number, unmeasured here) | **Code Apache-2.0, but pretrained models CC BY-NC-SA 4.0 (non-commercial)** — shipping `hey_jarvis`-class weights in Sangam is not cleared; a Sangam phrase needs self-training, and the common negative-feature set is also NC-licensed, so training data provenance matters | onnxruntime path exists on Windows (tflite not); Speex noise suppression Linux-only per upstream | New dep + self-trained "Sangam" model + training pipeline + always-on mic design |
| Picovoice Porcupine | Proprietary on-device SDK, custom phrases via console | **Free tier discontinued 2026-06-30** (multiple independent reports; AccessKey validated at engine start, so even offline deployments stop without a paid key); enterprise pricing | Supported | Paid key + account + runtime authorisation — conflicts with no-money/offline law. Rejected. |
| sherpa-onnx keyword spotting | Apache-2.0 toolkit (k2-fsa), offline KWS/ASR/TTS/VAD/speaker tasks, Python API, CPU pip package | Code Apache-2.0; **each model keeps its own licence** — a KWS model must be chosen and cleared individually | Windows x64/x86/arm64 supported per project docs | New dep + model download/size + always-on mic design. **Most promising future path.** |
| Vosk / PocketSphinx-class | Older offline recognisers; keyword via grammar | Varies; accuracy/maintenance weaker | Varies | Not evaluated deeply; no advantage over sherpa-onnx found |

CPU/RAM: no Sangam measurement exists, so none is quoted.
Upstream claims (Pi-class real-time for openWakeWord; CPU-only
pip build for sherpa-onnx) suggest a wake detector itself is
cheap next to STT/TTS, but the honest number must come from the
owner's laptop with Sangam running: idle CPU %, RAM, battery,
false wakes per hour in a real room (TV, family, Sangam's own
speakers), and missed wakes at normal speaking distance.

### Privacy of always-listening (design requirements, REQ-L-01/12)

Before any wake word ships: explicit owner opt-in (never
default-on), a visible mic-live indicator that cannot be
hidden, one-tap mute that truly stops capture, audio processed
on-device in a rolling buffer that is never recorded/sent
before the phrase, single-listener arbitration with dictation
and the barge-in monitor (no double capture/answers), speaker
check only as a convenience gate (never authentication,
REQ-L-02), and sensitive actions still tap-approved
(REQ-L-04). A wake detection may only start the same voice
session the Voice button starts — never a separate command
path.

### What would be needed (sequenced)

1. Owner decision: always-on microphone at all, and in which
   form (desktop app phase vs browser-tab-only with its
   tab-must-stay-open limit stated plainly).
2. Engine spike: sherpa-onnx KWS first (Apache-2.0 code),
   model licence cleared in the adapted-code register,
   pinned version, model size/download measured.
3. "Sangam" phrase model: existing KWS phrase or self-trained;
   provenance of training data recorded.
4. Capture layer: mic stream ownership, indicator, mute,
   arbitration, Windows behaviour on the owner's laptop.
5. Measurement: false-wake/missed-wake, CPU/RAM/battery on the
   owner's hardware; only then a settings switch that can
   actually turn on.

Until then the disabled setting + push-to-talk is the truthful
product. Credit when mechanisms land: Open Ultron (Apache-2.0)
+ OpenJarvis for the voice-floor/egress mechanisms (REQ-L-20);
no upstream name/branding in product.

## 2. Instant no-model command router (REQ-L-05) — shipped

`backend/instant_commands.py` (strict grammar, owner-scoped
execution) + `POST /voice/instant-command` (authenticated;
deliberately **not** gated by FEATURE_VOICE — the no-model
floor must work when voice is off; the `/voice` prefix is that
module's lazy-route prefix) + frontend candidate check in
`features/chat/instant_commands.js`, wired into chat send
**before** the no-model refusal. A spoken turn is transcribed
into the same chat send, so voice and text share the router.
Candidate shapes only reach the backend; the backend grammar
is authoritative and declines (`handled: false`) to the normal
model pipeline. Compound asks ("open image tab and create a
cat") still open visibly first, then the model does the rest
(P47 path unchanged).

Commands: open any Sangam surface · time · date · what needs
me (telling queue) · `note: …` / make a note saying … ·
remind me to … [in N minutes/hours/days | today/tomorrow
[at H am/pm] | at H:MM am/pm] · calculate / what is
\<arithmetic\> (exact calculator) · speak replies aloud /
stop speaking replies · stop (speaking) · undo · wake word
(honest not-available answer) · volume/media/brightness/lock
(honest desktop-phase answer) · instant help.

Honesty details: reminder with no time is saved **without** a
due time and says Sangam will not announce it — no time is
invented. Times are "on this computer" (server local time).
Undo is real but narrow: the last instant note/reminder/
spoken-replies change in this session, via the owner-scoped
delete/setting paths; anything else gets the plain
no-general-undo answer (the P48 undo-journal batch owns the
general case). The instant exchange is shown in the transcript
marked "Instant command, no model used" and spoken when a
voice session or spoken-by-default is on; the exchange itself
is local-only (not saved to chat history), while a saved
note/reminder persists. Writes are the signed-in user's own
explicit command — same consent as creating them in the UI.

## 3. Per-mode egress table (REQ-L-07) — shipped

`backend/voice/egress.py` + `GET /voice/egress` (authenticated,
names configured hosts, never keys) + included in
`/voice/manifest`; rendered in Voice settings under "What
leaves this computer" from the live response, never hardcoded
in JS. Twelve modes: instant commands (stays) · local model
Ollama (stays **only if** the configured address is local —
a non-local `OLLAMA_BASE_URL` flips the row) · local gateway
(conditional: endpoint user-configured, onward routing
unknowable, Sangam's "local" provider flag is not a promise) ·
cloud provider (leaves: message/context/attachments/tool
results + key to that provider) · local voice engines
faster-whisper+kokoro (stays; first-use model downloads named,
~75 MB / ~300 MB from engine docstrings) · OpenAI-compatible
voice server (row flips on the configured host being
local/private or not) · local speech engine (loopback/private
enforced) · browser voice typing (conditional, browser vendor
may process; only when no server STT **and** user opted in) ·
browser read-aloud fallback (conditional) · web search tool
(query leaves) · phone pairing LAN (local network) · wake
word (nothing; not always listening, barge-in level check
explained). Current TTS/STT recipients come from the same
`describe_recipient` resolution synthesize/transcribe use.

Verified offline voice (REQ-L-08) is **not** claimed: the
pieces (local STT + local model + local TTS + instant floor)
exist and the table says how to combine them, but no
disconnect test on the owner's laptop has been run. That
remains open, honestly.

## 4. Spoken-by-default replies (REQ-L-03) — shipped on existing TTS

Voice conversation already spoke by default in-session. Typed
chat now has the plainly-labelled **"Speak replies aloud by
default"** switch (existing `voiceAutoSpeak` setting — no new
setting key, schema count unchanged) in Voice settings and
settings schema, with the hint naming the engine/browser
fallback; saying/typing "speak replies aloud" flips it
instantly. Playback goes through the existing controller
(server TTS, browser read-aloud fallback, stop/barge-in
unchanged).

## 5. Verification

- `tests/test_p48_wake.py` — **37 passed**: strict grammar
  match/decline, reminder time parsing exactness, end-to-end
  no-model commands (note/reminder persisted + undo-delete
  real, what-needs-me, spoken-replies action, honest wake/
  undo/OS answers, decline shape), auth required, egress
  truthfulness flips (remote/local voice server, non-local
  Ollama) + key never shown, manifest capabilities, no wake
  dependency/import in tree, frontend wiring pins.
- Neighbours: test_p47_voice + test_voice + test_voice2 +
  test_p3_9_voice_engine + test_p47_surface_settings +
  test_p47_telling + test_p5_a_interface — 109 passed, 1
  failed with `database or disk is full` in the shared
  /dev/shm scratch (environment artifact); that single test
  re-run alone: **passed**. No genuine failure.
- JS: `node --check` clean on chat.js, instant_commands.js,
  voice.js.
- First-load: chat.js (+468 B gz), style.css (+67 B gz),
  settings_schema.js (+37 B gz) are first-load; voice.js and
  instant_commands.js are dynamic imports. Estimated
  first-load 448,426 + ~572 ≈ **448,998 B gz**, inside the
  455,000 B budget (delta method; coordinator re-measures
  the full walk at merge).
- DESIGN.md law: plain language first, existing switch/hint
  patterns reused, egress rows are a hairline list (no cards,
  no gradients/glow/emoji), disabled control carries its
  reason beside it.

## 6. Still open (not claimed)

Offline wake word (above) · speaker check (REQ-L-02) ·
verified fully-offline voice disconnect test on owner's
laptop (REQ-L-08) · live speech-to-speech SG-0676 Partial ·
general undo journal (sibling batch) · owner laptop/phone
retest of everything here. Central docs (RESUME/CODEX/
traceability/ARCHITECTURE/CHANGELOG) deliberately untouched
per batch instruction — coordinator updates at merge,
including route/test-file counts (+2 routes, +1 test file).
