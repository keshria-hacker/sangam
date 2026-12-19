# FIX47-B — backend / features working perfect

Owner: replies stop at the length limit, analyze and other
features not working, code not proper, suggestions/thinking
confuse him; chat + research work. Phases stopped, no new
features, no push/ZIP. Base `f9cb3a04`, branch `fix47-b`,
worktree `~/workspace/sangam-fix47-b`.
Method: twin-hunting probes over every B surface (analyze
grammar, instant natural/Hinglish forms, length detectors,
finish reasons, usage shape, continuation join, code Run
execution, suggestion relevance, scrub parity, bash tiers,
wrong-shape payloads) on a small/no-model footing.
Real-model answer quality is NOT claimed here — owner
laptop retest is the proof.

## Defects found and fixed (9 groups)

1. **Analyze twins.** "analysis karo 10 20 30", "numbers
   analyze karo: …", "in numbers ka analysis karo …",
   "marks ka analysis karo …", "sales data analyze karo …",
   comma-list "10,20,30 ka analyze karo", "analize …" and
   trailing growth/percent-change fell through. All parse
   now; "analysis karo my life story" still falls through.
   Frontend candidate gate sends the new forms.

2. **Instant Hinglish twins.** "aaj kya date hai" / "date
   batao" / "kal kya date hogi" / "parso ki date" / "abhi
   time kya hai" / "time batao", "15% of 200 kitna hota
   hai", GST jodo/lagao/ke-saath, discount ka/off/baad-
   price, "emi calculate karo …", "age calculate karo
   2000-01-15" / "meri age kitni hai 15 jan 2000", bare
   BMI, "5km ko miles me", ghante/minute/din counts,
   "12 ka square" / "5 ka cube/factorial" / "square root
   of 144 kitna" / "2 ki power 10" / "7 ka pahada",
   "total karo …", "600 me se 450 kitne percent", baanto
   split, "tip calculate karo …", salary monthly-yearly
   kitni / mahina-saal, weight kg-in-pounds, decimal-feet
   height, "random number 1 to 100", coin toss / dice
   roll karo, "hello ko reverse karo", "kitne din bache
   hain 25 dec tak". Currency conversion stays model/
   honest — no live rate is faked. Frontend gate aligned.

3. **Length detectors.** "regex banao email ke liye" /
   "sql query likho" kept the 512 tiny-model cap (code);
   "blog post likho", "questions/mcq banao", verb-first
   "samjhao photosynthesis", "project report banao" and
   "homework karo" died at 512 (long-form). An explicit
   short ask ("short me samjhao", "ek line me batao")
   now keeps the small cap even with a long-form word.

4. **Finish reasons + usage shape.** Bare policy/pause/
   user_cancel read UNKNOWN — a safety/tool/cancel stop
   looked unknown. Usage counts sent as digit strings or
   integral floats ("10", 5.0) read as no usage at all;
   non-integral/absurd counts are wrong shape per field;
   a total smaller than input+output follows the parts.

5. **Continuation restarts.** Case-different partial-word
   restart ("HELLO WOR" + "world again" → "WORworld"),
   repeated punctuation tail ("Hello..." + "...world",
   "Wait," + " , then", "word-" + "-wrap"), apostrophe
   tail ("don't" + "'t stop") and single-letter multi-
   word repeat ("A B C" + "B C D") duplicated. A whole
   shared word ("very" + "very good") is still never
   eaten. Frontend joinContinuation mirror aligned,
   display == saved.

6. **Code Run refused ordinary Python / broke correct
   code.** hmac, keyword, graphlib, struct, binascii,
   zlib/gzip/bz2/lzma, ast and urllib.parse (pure text;
   urllib.request stays refused) were refused; all run
   now (verified by executing; gzip.open still hits the
   child audit hook). "from collections.abc import
   Iterable" validated but died at run — the child
   returned the root module for a submodule ask.
   Defining __getattr__/__setattr__/__delattr__/
   __missing__/__reversed__ is ordinary class code
   (accessing them stays banned — the escape shape).
   print(..., file=StringIO()) silently printed to the
   capture, so the buffer read back empty. pickle/
   marshal/shelve/sqlite3/importlib/inspect refusals now
   say plainly they are not allowed, not "install that
   library" (much of the refused set is stdlib).

7. **Suggestion relevance.** The plain-chip set stored
   "how do i run this code?" with its question mark while
   keys are compared stripped — the run chip was dropped
   after a code reply whose ask never said "code"
   ("snake game banao"). Code chips ("Explain this code
   simply") passed after a non-code reply; "Suggestion:
   …" meta text passed as a chip; Hinglish next steps
   ("Aur batao", "Example do", "Hindi me batao", "Code
   chalao", "Galti fix karo") were dropped while English
   twins passed; a long explanation with no headings
   earned no chips at all. All fixed; off-topic and
   greeting chips still dropped.

8. **Scrub parity.** Bare pan/licence/upi_id/retina,
   sessionid (replay), idempotency_key (text), cin, dna,
   health_record, diagnosis and prescription leaked in
   one or more of text (contracts + response_events),
   replay, undo journal and workflow export while their
   compounds (pan_number, driving_licence, iris_scan,
   session_id, medical_record) were scrubbed. All
   scrubbed alike now; pan/cin/dna are exact segments in
   replay so company/cinnamon stay readable. Sort/public
   keys and status codes stay readable by design.

9. **Bash tiers + wrong-shape 422s.** Block: declare -p /
   typeset -p (env dump), gcloud/az token-print, npm
   _authToken read, docker exec env, inline-interpreter
   env/.env reads (python os.environ/open('.env'), node
   process.env, ruby ENV, perl %ENV, php $_ENV, lua
   getenv), nc/scp/rsync sending a .env out. Ask: chown
   on a bare system dir (/etc), chroot/nsenter/unshare,
   LD_PRELOAD=, docker inspect, pip config list.
   Ordinary printenv PATH, kubectl get pods, docker ps,
   export FOO=bar, cat .env.example stay allowed.
   Wrong shape: telemetry enabled, embed enabled,
   revoke-all scope, feature toggle, agent mcp_enabled,
   project allow_model_tools/use_conversation_memory,
   chat web_search/allow_tools, notify deliver, notebook
   apply_default and browser-resume abandon coerced
   "yes"/1 to True — StrictBool plain 422 now.

## Verification

- `tests/test_fix47_b.py` (10) + `test_fix46_backend.py`
  + `test_fix45_backend.py` + `test_fix44_backend.py` +
  `test_fix43_backend.py` + `test_data_analysis.py` +
  `test_p3_3_run_guardrails.py` + `test_response_events.py`:
  **190 passed, 8 failed**, isolated
  `--scratch-dir /dev/shm/sangam-fix47b`. All 8 failures
  are `test_p3_3_run_guardrails.py` database tests dying
  with sqlite "database or disk is full" — parallel fix47
  batches filled the 800 MB `/dev/shm` tmpfs during the
  run (one of the 8 is also the pre-existing
  `test_run_agent_blocks_destructive_under_automatic`
  recorded in FIX44-B/45-B/46-B). A rerun of
  `test_p3_3_run_guardrails.py` + `test_fix47_b.py` in a
  fresh scratch: 102 passed (fix47_b 10/10), 10 failed,
  again all p3_3 disk-full. Not claimed green for p3_3;
  the seam should rerun it when `/dev/shm` has room.
- JS `node --check` clean (chat, instant_commands);
  `git diff --check` clean. `.venv-linux` never staged.

## Remaining honest gaps

- Real small-model quality (complete snake game, Analyze
  shape followed, thinking display) needs the owner
  laptop retest; no zero-defect claim.
- Currency conversion needs a live rate and password
  generation lives on its own surface — neither is faked
  as an instant answer.
- Window games (pygame/tkinter/turtle), pathlib,
  zoneinfo, pickle/marshal, metaclasses, __getattribute__
  and vars()/locals() still cannot run in chat by
  design; plain reason given.
- Bare "key"/"private" scrubbing stays credential-shape
  only in undo (setting-restore payloads legitimately
  carry {"key": "theme"}); email/phone/salary stay
  readable PII by the recorded design.
- Media engines, live providers, LAN phone pairing
  unexercised here.
