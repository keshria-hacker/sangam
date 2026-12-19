# FIX46-B — backend / features / length / code / analyze

Owner: replies stop at the length limit, analyze and other
features not working, code not proper; chat + research work.
Phases stopped, no new features, no push/ZIP. Base `dd421af6`,
branch `fix46-b`, worktree `~/workspace/sangam-fix46-b`.
Method: twin-hunting probes over every B surface (analyze
grammar, instant forms, length detectors, finish reasons,
continuation join, code Run, scrubbers, voice tap-only, PAT
doors, bash tiers, wrong-shape payloads) on a small/no-model
footing. Real-model answer quality is NOT claimed here —
owner laptop retest is the proof.

## K18 traced (backend side): probe ordering, not a provider drop

FIX45-E: the long ask dropped pre-provider, 401 console
errors, no `/api/chat` in the ollama log. Root cause found in
the probe itself: `tests/e2e/probe_fix45_e2e.py` signs in via
the UI, then before K18 does an API `POST /api/auth/login`
(tok3, for K16/K17). `_create_session` deletes all previous
sessions — deliberate single-session design (FIX11 F04: a
second browser login supersedes the first plainly, 401; the
phone uses its own paired-device token and is unaffected).
So the UI session was already dead when K18 asked: every UI
fetch 401'd (`Your session has expired. Please sign in
again.`), the stream never reached the provider, draft was
kept + Retry offered (correct behaviour), and the guidance
copy misnamed it a model/network failure. Short API asks
before/after worked because tok3 was the surviving session.

Fix for the seam/E probe (not done here, E owns the probe):
re-login the UI after the API login, or move K18 before the
API login, or reuse the UI session token for K16/K17. Fix
for chat/A: a 401 whose detail is the session-expired line
should say "sign in again", not API-key/network guidance.
Backend design unchanged: reversing single-session would
contradict the recorded FIX11 decision; PAT and paired-device
tokens are unaffected by a browser login either way.

## Defects found and fixed (8 groups)

1. **Analyze + instant twins.** Trailing percentage/variance/
   standard deviation and numbers-first "100 200 300 analyze
   karo" / "ka analysis karo" fell through. Instant now:
   "144 square root", "5 cube", "2^10", "5!", "1000 with 18%
   gst", "kal ki date", "10 20 30 average", "percentage
   450/600", "marks percentage 450 600", "bill split 1000 4",
   "monthly to yearly salary 50000" (+ reverse), bare
   "profit 1000 1200", "loss percent cp 1000 sp 800",
   "attendance percentage 80 100", "unit conversion …",
   "height 5 feet 6 inches in cm". Frontend candidate gate
   sends the new forms. Look-alikes ("profit in business
   essay", "percentage in my story") still fall through.

2. **Length detectors.** "webpage design karo" / "fix this
   bug" kept the 512 tiny-model cap (code); "presentation/
   ppt/slides banao", "letter to principal", "dialogue
   likho", "interview questions / ki taiyari", "exam notes"
   and bare "explain quantum physics" died at 512
   (long-form). "explain in one line …" and plain chat keep
   512.

3. **Finish reasons + usage shape.** Gemini/Anthropic
   spellings (prohibited_content/blocklist/spii/image_safety,
   pause_turn), max_new_tokens/context_limit/input_too_long
   and enum/dotted forms ("FinishReason.LENGTH",
   "finish_reason.length", "STOP.") read UNKNOWN — a
   length-cut or safety-cut reply looked finished. Negative
   token counts and bool cached/reasoning detail counts read
   verbatim; Anthropic cache_read_input_tokens was dropped.

4. **Continuation partial-word restart.** A cut at "Hello
   wor" continued as "world again" saved as "worworld";
   "ret"+"return", "pri"+"print" likewise (code too). A
   ≥3-letter overlap that is a proper prefix of the
   continuation's first word at a word boundary drops; a
   whole shared word ("very"+"very good") and a bare number
   are never eaten. Frontend joinContinuation mirror
   aligned, display == saved.

5. **Code Run refused ordinary Python.** uuid, queue,
   io.StringIO, unicodedata, difflib, shlex, numbers, cmath,
   secrets imports, `type Vector = …` alias, generic
   `class Box[T]` and `__match_args__` were refused; all run
   now (verified by executing; io.open still hits the child
   audit hook and is blocked). zoneinfo deliberately not
   added: it opens tzdata files the sandbox blocks, so it
   would validate then fail misleadingly. Escapes stay
   refused: os/urllib, __class__, eval/globals.

6. **Scrub parity.** Bare aadhar (the common spelling;
   aadhaar was known) and bare biometric leaked in text,
   undo and workflow export; voiceprint, social_security
   and pwd leaked in replay. All scrubbed in text
   (contracts + response_events), replay, undo journal and
   workflow export alike. Sort/public keys and status codes
   stay readable. (public_key/swift/email/phone etc. remain
   readable by design — public/PII, not secrets.)

7. **Voice tap-only + PAT doors.** add_fingerprint,
   call_number, download/open_attachment, stop_car,
   open_window, copy_file and allow_notifications were
   voice-approvable while their remove/dial/download/start/
   close/move/grant twins needed a tap. (mute_user stays
   voice-approvable — deliberate, FIX44 pin.) An admin-lite
   PAT could execute a hunt dry-run plan by self-supplying
   execute=true (destructive ops) and probe/queue an
   arbitrary graph-server URL (workflows/external/test +
   submit) — session-only now; reads, job poll and ordinary
   admin-lite writes unchanged.

8. **Bash tiers + wrong-shape 422s.** Block: bare
   declare/typeset -x/compgen -v/readonly -p/export/set
   (env-dump twins), cat ~/.npmrc/.pypirc, gh auth token,
   kubectl config view, grep/sed/awk on .env, cp/mv of .env,
   wget --body-file=.env, bash -c env. Ask: inline
   interpreter system/exec (python3 -c os.system, node -e
   child_process, awk system()), doas/pkexec. Ordinary
   export FOO=bar, set -o, cat .env.example, grep README,
   python3 -c print stay allowed. Wrong shape: egress/
   download/execute/bulk-forget/ops-apply/note-apply/
   approved/browser-approved/lookout/elevated/private-host
   confirmations and workflow/integration/trigger enabled
   coerced "yes"/1 to True — StrictBool plain 422 now.

## Verification

- `tests/test_fix46_backend.py` (11) + `test_fix45_backend.py`
  + `test_fix44_backend.py` + `test_fix43_backend.py` +
  `test_data_analysis.py` + `test_p3_3_run_guardrails.py` +
  `test_p47_voice.py` + `test_response_events.py`:
  **220 passed, 1 failed**, isolated
  `--scratch-dir /dev/shm/sangam-fix46b`. The one failure is
  `test_run_agent_blocks_destructive_under_automatic`, the
  same pre-existing failure recorded in FIX44-B/FIX45-B
  (executor is never invoked either way).
- Neighbours `test_fix45_e2e.py` + `test_fix44_e2e.py`:
  12 passed in the same isolated scratch (the wider
  auth/LAN leg timed out at the 280 s cap mid-run with no
  failures shown — not claimed).
- JS `node --check` clean (chat, instant_commands);
  `git diff --check` clean. `.venv-linux` never staged.

## Remaining honest gaps

- K18 itself needs the E probe reorder + A guidance copy
  above; not fixed in B (probe/chat ownership), root cause
  proven from code + probe order.
- Real small-model quality (complete snake game, Analyze
  shape followed) needs the owner laptop retest; no
  zero-defect claim.
- Window games (pygame/tkinter/turtle), urllib/pathlib,
  zoneinfo, metaclasses and vars()/locals() still cannot
  run in chat by design; plain reason given.
- Media engines, live providers, LAN phone pairing
  unexercised here.
