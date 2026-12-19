# FIX49-B — backend / features working perfect

Owner: replies stop at the length limit, analyze and other
features not working, code not proper, suggestions/thinking
confuse him; chat + research work. Phases stopped, no new
features, no push/ZIP. Base `93a89fbb`, branch `fix49-b`,
worktree `~/workspace/sangam-fix49-b`.
Method: twin-hunting probes over every B surface (analyze
grammar, instant natural/Hinglish forms, length detectors,
finish reasons, usage shape, continuation join, code Run
execution, suggestion relevance, scrub parity, voice
tap-only, PAT doors from the real route inventory, bash
tiers, wrong-shape payloads) on a small/no-model footing,
repro tests first (all 10 failed before the fix). Real-model
answer quality is NOT claimed here — owner laptop retest is
the proof.

## Defects found and fixed (8 groups, 10 tests)

1. **Analyze + instant twins.** "analyze these numbers …"
   and "analyze karna hai …" showed "these" / "karna hai"
   as the topic; "marks analyze kar do …", "numbers analyze
   kar …" and "analysis kar do …" fell through. Instant
   now: batao twins of every nikalo form (gst incl.
   "gst kitna hoga 1000 par 18%" / "1000 par gst 18%",
   discount/chhoot, emi, byaj + sadharan/chakravriddhi,
   tip, sqrt/vargmul, average, mera-bmi-batao, factorial
   batao / ka-factorial-kitna), jod/guna/bhag nikalo,
   ghata karo/ghatao, "10 aur 20 ka jod", "10 me se 4
   ghatao", kul jod, percent nikalo / out-of-percent-kitna,
   ausat batao/nikalo, sabse bada/chhota + max/min nikalo
   (extreme), mode/range/madhyika nikalo, words-count-karo
   / shabd gin do / shabd gino / kitne-shabd-hain, ulta
   karo / ulta likho / reverse karo, uppercase/lowercase
   karo no longer transforms the verb, aaj ka din/samaya
   batao, time batao abhi ka, sikka/dice phenko, random
   batao / ke-beech, pahada batao / table sunao, bill
   baanto, meri umr kitni hai, kitne din bache hain,
   new year tak kitne din. Frontend candidate gate aligned.
   Look-alikes ("batao kahani", "ausat income india me",
   "analysis my life") still fall through.

2. **Length detectors.** "step-by-step solution do",
   "story batao", "test banao chapter 3 ka", "elaborate on
   climate change" and sikhao/padhao (teach-me twins, both
   word orders) died at the 512 tiny-model cap. An explicit
   short ask ("2-3 line me essay likho", "3 line me batao")
   now keeps the small cap even with a long-form word.

3. **Finish reasons + usage + continuation.** model_not_found
   / model_unavailable / not_found / permission_denied /
   authentication_error / billing_error read UNKNOWN (a
   failed reply looked unfinished); copyright/plagiarism/
   hate_speech/violent_content read UNKNOWN instead of
   content-filter. Nested usage ({"usage": {...}} and
   Gemini usageMetadata) read as no usage at all.
   Continuation: single-digit restart ("1 2 3" + "3 4 5",
   the single-letter twin) and double-dot/double-dash
   repeats duplicated; a bare number ("42" + "42…") and a
   whole shared word are still never eaten. Frontend
   joinContinuation mirror aligned, display == saved.

4. **Code Run plain-vs-validate drift + missing builtins.**
   plain_code_run_problem said runnable while validate_code
   refused after Run for eval/exec/compile/vars/globals/
   locals/help/breakpoint/exit/__import__, dunder access
   ((1).__class__) and __getattribute__/__del__ definitions
   — the FIX48-B metaclass drift in every other shape. The
   explanation and validator now agree by construction.
   issubclass and the remaining ordinary exception/warning
   names (IOError, ModuleNotFoundError, UnicodeError,
   SystemError, TabError, BaseException, GeneratorExit,
   KeyboardInterrupt, SystemExit, Warning family, OSError
   family, EnvironmentError) validated but were not defined
   in the child, so correct code died with a misleading
   NameError; all run now (verified by executing).
   Escapes (os/socket/__class__) stay refused, plainly.

5. **Suggestion relevance.** English plain next steps were
   dropped for lack of a topic word while their Hinglish
   twins passed ("Make a table" vs "Table banao",
   "Summarize this" vs "Summary do", "Tell me more" vs
   "Aur batao", "Explain simply/in Hindi/in English",
   "Give/More examples", "Make notes"), and so were study
   next steps (MCQ do, Important questions do, Exam ke
   liye batao, Points/Bullet points, Flowchart/Mind map
   banao, Fark/Comparison/Tulna, Fayde/Nuksan/
   Disadvantages, History/Applications, Translate/Anuvaad,
   Rewrite/Short/Expand/Next/Repeat karo). Debug/Optimize
   karo, Explain the code, Output/Result batao and Code
   likho now pass only after a code reply, like their
   twins. Off-topic chips still dropped.

6. **Scrub parity.** Bare epf/pf/gst/din/voter and
   registration_number/chassis/device_id/ip_address leaked
   in text (contracts + response_events), replay, undo
   journal and workflow export while pf_number/gstin/cin/
   voter_id/vehicle_number/mac_address were scrubbed. All
   scrubbed alike now; sort/public keys, status codes and
   company/cinnamon/dinner stay readable by design.

7. **Voice tap-only + PAT doors + bash tiers.** allowlist
   (whitelist twin) and warn (kick/ban twin) were
   voice-approvable; agree_to_terms / accept_the_terms
   tokenised with the filler word inside so the agreeterms
   compound never matched; update_status is the post_status
   twin (follow/mute stay approvable by design). A read PAT
   could trigger GET /voice/engine (live local-engine
   probe), POST /voice/engine/test (caller-supplied
   loopback/LAN probe) and GET /motion/engines
   (interpreter subprocess probes) — session-only now;
   /motion/templates and ordinary reads/writes unchanged.
   Bash block: curl/wget uploading credentials.json /
   key.pem / private.key / SSH keys (-F file=@…,
   --data-binary @…, --upload-file, --post-file), openssl
   enc/pkcs8/pkcs12 reading a private key, grep on
   credentials.json. Ordinary cat README.md, cat cert.pem,
   openssl x509, git status, docker ps, cat .env.example
   stay allowed.

8. **Wrong-shape 422s.** Pack fail_on_secrets, ledger
   preflight tools/web_search, research use_llm_planner/
   pixel_read, hunt resume/pause, memory-sweep and
   stack-suggest dry_run, code-agent isolate/remember,
   crew keep_worktrees, night force and design-import save
   coerced "yes"/1 to True — StrictBool plain 422 now.

## Verification

- Repro first: `tests/test_fix49_b.py` — 10 failed before
  the fix, 10 passed after (direct run).
- Isolated runner, scratch `/dev/shm/s49b`:
  `scripts/run_isolated_tests.py --scratch-dir /dev/shm/s49b
  -- tests/test_fix49_b.py tests/test_fix48_b_backend.py
  tests/test_fix47_b.py tests/test_fix46_backend.py
  tests/test_fix45_backend.py tests/test_fix44_backend.py
  tests/test_fix43_backend.py tests/test_data_analysis.py
  tests/test_response_events.py tests/test_p47_voice.py`
  — **149 passed**.
- `tests/test_p3_3_run_guardrails.py` isolated, same
  scratch — **101 passed, 1 failed**:
  `test_run_agent_blocks_destructive_under_automatic`, the
  known pre-existing failure (policy blocks `shutdown`
  earlier with "Denied by policy" wording where the test
  expects "Blocked by shell guard" wording; this batch did
  not touch that pattern). Not claimed green.
- `node --check` on chat.js + instant_commands.js: OK.
  `git diff --check`: clean. `.venv-linux` never staged;
  explicit paths only.

## Remaining honest gaps

- Real small-model quality (complete snake game, Analyze
  shape followed, thinking display) needs the owner
  laptop retest; no zero-defect claim.
- Currency conversion needs a live rate and password
  generation lives on its own surface — neither is faked
  as an instant answer. "bade/chhote akshar me likho" and
  "yog nikalo" still fall through to the model.
- Window games (pygame/tkinter/turtle), pathlib,
  zoneinfo, codecs, pickle/marshal, metaclasses,
  __getattribute__/__del__ definitions and vars()/locals()
  still cannot run in chat by design; plain reason given
  up front now.
- Bare "key"/"private" scrubbing stays credential-shape
  only in undo (setting-restore payloads legitimately
  carry {"key": "theme"}); email/phone/salary stay
  readable PII by the recorded design.
- Media engines, live providers, LAN phone pairing
  unexercised here.
