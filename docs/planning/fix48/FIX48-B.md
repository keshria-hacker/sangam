# FIX48-B — backend / features working perfect

Owner: replies stop at the length limit, analyze and other
features not working, code not proper, suggestions/thinking
confuse him; chat + research work. Phases stopped, no new
features, no push/ZIP. Base `aad45942`, branch `fix48-b`,
worktree `~/workspace/sangam-fix48-b`.
Method: twin-hunting probes over every B surface (analyze
grammar, instant natural/Hinglish forms, length detectors,
finish reasons, usage shape, continuation join, code Run
execution, suggestion relevance, scrub parity, voice
tap-only, PAT doors, bash tiers, wrong-shape payloads) on a
small/no-model footing, repro tests first (all 10 failed
before the fix). Real-model answer quality is NOT claimed
here — owner laptop retest is the proof.

## Defects found and fixed (10 groups)

1. **Analyze + instant twins.** "analyze karo 10 20 30"
   showed the verb as the topic ("for karo") and "word
   count karo hello world" counted "karo"; "in marks ko
   analyze karo …", "ye numbers analyze karo …", "numbers
   ka analysis …" and bare "analysis 10 20 30" fell
   through. Instant now: nikalo forms (average/mean/
   median/sum, gst, discount, emi, byaj/simple-interest,
   umr/age with slash dates, bmi, sqrt, factorial, tip),
   chhoot discount, "1000 rupees par 18% gst kitna hoga",
   "calculate gst …", varg/ghan/ghaat, pahada sunao /
   ki table, jod/guna/bhag karo, ko ulta karo, random
   "do 1 se 100", doston-me baanto, bill split karo,
   "200 me 15% kitna", kal konsa din / waqt batao / aaj
   ki tareekh / beeta kal / yesterday-date, and
   days-until stated the other way round ("25 december
   me kitne din bache", "christmas tak kitne din",
   "days until 25 dec"). Frontend candidate gate aligned.
   Look-alikes ("analysis my life", "chhoot par kahani",
   currency conversion) still fall through — no live rate
   is faked.

2. **Length detectors.** "exam ke liye important
   questions", "mcq do history ke 20", "project banao",
   "teach me algebra" and trailing-"explain" asks ("how
   does photosynthesis work explain", "difference
   between … explain") died at the 512 tiny-model cap.
   An explicit short ask ("sirf 2 line me essay likho",
   "chhota sa paragraph likho") now keeps the small cap
   even with a long-form word.

3. **Finish reasons + usage shape.** harm/self_harm and
   Gemini image-safety spellings, user_stop/manual_stop/
   interrupt/client_disconnect, and provider/api/auth/
   gateway error spellings plus MALFORMED_RESPONSE /
   TOO_MANY_TOOL_CALLS read UNKNOWN — a safety/cancel/
   error stop looked unknown. Gemini camelCase usage
   (promptTokenCount/candidatesTokenCount/totalTokenCount/
   cachedContentTokenCount/thoughtsTokenCount) read as no
   usage at all; flat cached_tokens/reasoning_tokens were
   dropped while their detail shapes were kept.

4. **Continuation restarts.** Dash repeats ("Wait—" +
   "—then"), sentence-mark repeats ("Hello?" + "? world",
   "Hello." + ". World"), a space before the comma
   ("Hello" + " , world") and a single-letter restart
   ("A B C" + "C D E") duplicated. A whole shared word
   ("very" + "very good") is still never eaten. Frontend
   joinContinuation mirror aligned, display == saved.

5. **Code Run refused ordinary Python / plain-vs-validate
   drift.** colorsys, fnmatch, ipaddress, traceback,
   warnings, types (SimpleNamespace), weakref, reprlib,
   contextvars and `from __future__ import annotations`
   were refused; all run now (verified by executing).
   codecs deliberately not added: decode() hits the child
   audit hook, so it would validate then fail (the
   zoneinfo precedent). The plain explanation said a
   metaclass class was runnable while validate_code
   refused it after Run — both refuse up front now.
   Escapes (os/socket/__class__) stay refused.

6. **Suggestion relevance.** plain_followup_chip accepted
   Hinglish next steps ("Summary do", "Table banao",
   "Notes banao", "English me batao", "Step by step
   batao", "Dobara batao", "Phir se samjhao", "Quiz lo",
   "Samajh nahi aaya") but the relevance gate dropped
   them for lack of a topic word, while English twins
   passed. "Quiz me" / "Pros and cons" were not plain
   chips at all. Hinglish code chips ("Code chalao",
   "Galti fix karo", "Error fix karo", "Run karke
   dikhao") now pass only after a code reply, like their
   English twins. Off-topic chips still dropped.

7. **Scrub parity.** license (US spelling), bare upi,
   iris, tan, uan, esic, pf_number and blood_group leaked
   in one or more of text (contracts + response_events),
   replay, undo journal and workflow export while their
   compounds (licence, upi_id, iris_scan, pan) were
   scrubbed. All scrubbed alike now; sort/public keys,
   status codes and company/cinnamon stay readable by
   design.

8. **Voice tap-only + PAT doors.** tweet, whitelist,
   unmount, eject and mine were voice-approvable while
   their publish/blacklist/mount/mining twins needed a
   tap (examine_document stays voice-approvable). A read
   PAT could trigger GET /models/advisor/providers (live
   provider list with stored keys + Ollama probe) and
   GET /decisions/engines (local-engine probe); an
   admin-lite PAT could apply an approved eval/ledger
   proposal, rewriting prompt/state. All session-only
   now; reads and ordinary admin-lite writes unchanged.

9. **Bash tiers.** Block: cat credentials.json / key.pem
   / private.key, openssl printing a private key,
   nc/scp/rsync sending an SSH key (or credentials) out,
   and gh repo delete. Ordinary cat README.md, cat
   cert.pem, git status, docker ps, cat .env.example
   stay allowed.

10. **Wrong-shape 422s.** Share-link rotate, background-
    turn use_tools, background-command resume_with_model,
    crew review rerun, personalization geolocation/
    browser-voice/custom-CSS, project source_trusted,
    run-budget hard_stop, TTS save and chat regenerate
    coerced "yes"/1 to True — StrictBool plain 422 now.

## Verification

- Repro first: `tests/test_fix48_b_backend.py` — 10 failed
  before the fix, 10 passed after (direct run).
- Isolated runner, scratch `/dev/shm/s48b`:
  `scripts/run_isolated_tests.py --scratch-dir /dev/shm/s48b
  -- tests/test_fix48_b_backend.py tests/test_fix47_b.py
  tests/test_fix46_backend.py tests/test_fix45_backend.py
  tests/test_fix44_backend.py tests/test_fix43_backend.py
  tests/test_data_analysis.py tests/test_response_events.py
  tests/test_p47_voice.py` — **139 passed, 8 subtests
  passed**.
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
  as an instant answer.
- Window games (pygame/tkinter/turtle), pathlib,
  zoneinfo, codecs, pickle/marshal, metaclasses,
  __getattribute__ and vars()/locals() still cannot run
  in chat by design; plain reason given.
- Bare "key"/"private" scrubbing stays credential-shape
  only in undo (setting-restore payloads legitimately
  carry {"key": "theme"}); email/phone/salary stay
  readable PII by the recorded design.
- Media engines, live providers, LAN phone pairing
  unexercised here.
