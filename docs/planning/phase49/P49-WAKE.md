# P49-WAKE — sherpa-onnx keyword spotting: detector proven in lab, product wake word still honestly not shipped

**Date:** 2026-12-17 · **Base:** `b56999b0` (Phase 48 complete) ·
**Requirements:** REQ-L-01/05/12, P48-WAKE sequenced steps 2–5.
SG-0676 (live realtime voice) stays **Partial**; counts stay
729/4/0. Gates honoured: no push, no packaging, flagged
decisions untouched, language expansion held, no keys, no
downloaded model/binary staged in git (scratch venv in `/tmp`
only), no always-on microphone switched on anywhere.

## 1. Verdict in one line

**The detector is real and cheap; the product wake word is
still blocked — by capture architecture, by the absence of a
human "hey Sangam" measurement on the owner's laptop, and by
the owner's pending always-on-microphone decision — so Sangam
ships the tested detector core behind a fail-closed readiness
gate, keeps the settings switch disabled with the precise
reasons, and deepens the push-to-talk/instant floor instead.
Never fake wake word.**

## 2. Real evidence (scratch venv, this VM, 2026-12-17)

Installed outside git (`/tmp/p49wake/venv`, Python 3.12.3,
Linux x86_64, 4 shared vCPU — CPU numbers are build-VM
numbers, not owner-laptop numbers):

- `pip install sherpa-onnx` → **2.0.4** (+ `sherpa-onnx-core`
  2.0.4), wheels 5.2 MB + 11.8 MB, **~49 MB installed**.
  Licence metadata: Apache. Windows: PyPI lists
  `sherpa_onnx_core-2.0.4-py3-none-win_amd64.whl` (18.3 MB)
  and win_amd64 wheels for the Python package; upstream
  platform table claims Windows x64/x86/arm64. **Not run on
  Windows here** — wheel existence is not a Windows test.
  PyPI files carry no provenance metadata (search-visible).
- Model `sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01`
  from the upstream `kws-models` release: archive
  **17,626,723 B**, SHA-256
  `f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a`,
  20 MB unpacked (fp32 + int8). The int8 runtime set Sangam
  would use is **5,498,367 B** (encoder 4,807,159 + decoder
  277,985 + joiner 163,380 + tokens 5,006 + bpe.model
  244,837). Model README in the archive states
  **Apache License 2.0**.
- Licence caveat, recorded not hidden: the model was trained
  on GigaSpeech XL; the GigaSpeech dataset terms are
  non-commercial research/education for the *audio*, while
  the dataset card states a trained model's licence is
  independent of the dataset's. Sangam records the model's
  stated Apache-2.0 plus this caveat; that is not legal
  advice and not a clearance claim. Credit at ship time:
  k2-fsa/sherpa-onnx + icefall Zipformer recipe, in the
  adapted-code register (coordinator seam; no register row
  added by this batch because nothing is bundled yet).
- Phrase tokenisation: "HEY SANGAM" → `▁HE Y ▁SA NG A M`
  (6 BPE tokens) with the model's own `bpe.model`; the same
  method reproduces the archive's `test_keywords.txt` lines
  exactly, validating it. Trap found: sherpa-onnx's
  `text2token` helper imports **sentencepiece and pypinyin**
  (both absent from a bare install; sentencepiece wheel
  1.7 MB / ~5.5 MB installed). Sangam therefore precomputes
  the fixed phrase's tokens — runtime needs neither package.
  A custom phrase would need that dependency decision made
  explicitly.
- Positive control (model's own test audio, 1 thread):
  int8 detected `LIGHT UP` in 0.wav (6.62 s) and
  `LOVELY CHILD` + `FOREVER` in 1.wav (16.71 s), wall
  0.185 s / 0.511 s → **RTF 0.028 / 0.031** (~3% of one
  core in this VM). fp32 same hits, RTF 0.038 / 0.050.
  Spotter load ~1.1–1.9 s first time; process RSS ~66 MB
  after int8 load (whole Python process, not detector-only).
- False-accept, "HEY SANGAM" keyword: **0 hits** on
  466.8 s of looped negative English speech (2 unique clips,
  23.3 s unique — looped, so diversity is low), 60 s silence,
  60 s white noise, 30 s 440 Hz tone, at thresholds 0.25
  (upstream default) and 0.10. Through the shipped
  `WakeDetector` wrapper itself: 233.4 s negative speech,
  0 hits, RTF ~0.06 under shared-CPU load.
- **Not measured, and not claimed:** a human saying
  "hey Sangam" (detection rate, Indian-English pronunciation
  of "Sangam" vs the model's `SA-NG-A-M`, speaking distance,
  laptop mic, room echo), false wakes per hour with TV /
  family / Sangam's own speakers, Hindi or mixed speech,
  Windows behaviour, battery. Lab zero on looped clips is
  encouraging and nothing more.

## 3. Why the switch still cannot turn on (precise blockers)

1. **Capture architecture.** Sangam's microphone lives in a
   browser tab (`getUserMedia`, only while dictating, plus
   the level-only barge-in monitor). The backend has no mic.
   Options, none shippable unproven in this batch:
   (a) stream tab audio continuously to the local backend —
   tab must stay open, "no audio leaves the device" becomes
   false for the paired-phone/LAN case, and it needs a
   streaming endpoint, 48→16 kHz resampling, arbitration
   with dictation/barge-in, indicator and mute, all
   untested on the owner's Windows laptop/browser;
   (b) WASM detector in the tab — sherpa-onnx WASM builds
   exist upstream but were not built/vendored/measured here
   (size, threading headers, browser support unverified);
   (c) desktop app / native helper — the honest home for
   always-on listening, gated until the owner says perfect.
2. **No owner-hardware measurement** (§2, last bullet).
3. **Owner decision pending** on an always-on microphone at
   all (P48 sequenced step 1), including consent copy,
   mic-live indicator that cannot be hidden, one-tap mute
   that truly stops capture, single-listener arbitration
   (REQ-L-12), and sensitive actions still tap-approved
   (REQ-L-04). A wake detection may only start the same
   voice session the Voice button starts.
4. **Dependency/download cost if bundled for everyone:**
   ~17 MB wheels + ~49 MB installed engine and a 17.6 MB
   model archive, for a default-off feature, on weak/no-money
   laptops. Correct shape is the existing optional-engine
   pattern (kokoro / faster-whisper): install/download only
   after explicit consent, pinned version + SHA-256 above,
   stored on this computer, licence notice shown. This batch
   adds **nothing** to `requirements.txt` and downloads
   nothing in product code.

## 4. What shipped in this batch

- `mainfiles/backend/voice/wake.py` — the real detector core
  the future capture layer will feed: evaluated pin + model
  constants (archive size/SHA-256, int8 file set), precomputed
  phrase tokens, `wake_readiness()` (engine/model presence via
  `SANGAM_WAKE_MODEL_DIR`, blockers, plain consent copy, lab
  summary; `available`/`listening` always False today),
  `can_enable()` fail-closed gate (consent required, still
  False), and `WakeDetector` (16 kHz mono float in, keyword
  event out, reset on hit, **no audio retained/stored/sent**,
  lazy optional `sherpa_onnx` import only inside the factory,
  injectable factory for tests). Stdlib-only at import time.
  Proven end-to-end against the real engine+model in the
  scratch venv (§2); unit-tested with a fake spotter so CI
  needs no engine.
- Manifest/egress/settings/instant copy updated to the
  measured truth: detector proven in lab, not bundled, not
  listening, switch still disabled, consent/indicator/mute
  promises stated before any future enable. Egress wake row
  still "stays / nowhere".
- Instant-command depth (the floor the owner can use today):
  `are you listening? / can you hear me / mic status` →
  honest microphone-status answer; `wake word status` →
  updated wake answer; `set a timer for N seconds/minutes/
  hours` → real timer via the owner-scoped reminder path
  with undo (bounded 1 s–24 h, strict grammar, frontend
  candidate shapes in step, help text updated).
- P48 pin seam, stated plainly: `tests/test_p48_wake.py`
  previously forbade `import sherpa_onnx` anywhere; it now
  allows exactly the lazy import inside `voice/wake.py`'s
  factory and still forbids it in `requirements.txt` and
  everywhere else. That is the intended P49 truth, not a
  weakened test.

## 5. Verification

- `tests/test_p49_wake.py` (new) + `tests/test_p48_wake.py` +
  `tests/test_p47_voice.py`: **86 passed** via
  `scripts/run_isolated_tests.py` (scratch `/dev/shm/p49wake`).
  One initial failure was my own test expecting "off by
  default" in consent copy that did not say it yet; copy
  fixed (it should say it), re-run green. No genuine product
  failure.
- Real-engine proof in scratch venv (§2): positive control,
  false-accept runs, and the shipped wrapper path.
- `node --check` clean on both touched JS files; ruff clean
  on touched Python (one `PLR0915` noqa added to the instant
  router's existing one-branch-per-command noqa).
- First-load: `voice.js` copy is in the lazy voice surface;
  `instant_commands.js` candidate regex +~200 B source
  (dynamic import). No new JS module, no new route, no new
  setting, no schema change. Coordinator re-measures shape
  at merge.

## 6. Sequenced next steps (unchanged owner gates)

1. Owner decision: always-on microphone, and in which form
   (desktop/helper vs tab-only with its limits stated).
2. Capture layer with indicator/mute/arbitration, then
   measurement on the owner's laptop: his voice saying
   "hey Sangam" at normal distance (detection rate),
   false wakes/hour in a real room, idle CPU/RAM/battery,
   Windows behaviour. Tune threshold/score on that data.
3. Optional-engine install + model download flow with
   consent, pinned SHA-256, licence notice + register credit.
4. Only then a switch that can actually turn on, starting
   the same voice session as the Voice button.

Still open, not claimed: product wake word (REQ-L-01),
speaker check (REQ-L-02), verified fully-offline voice
disconnect test (REQ-L-08), live speech-to-speech SG-0676
Partial, owner laptop/phone retest. Central docs
(RESUME/CODEX/traceability/ARCHITECTURE) untouched per batch
instruction — coordinator updates at merge (+1 test file,
+1 backend module, no routes/settings).
