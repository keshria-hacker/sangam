# FIX45-B — backend / features / length / code / analyze

Owner: replies stop at the length limit, analyze and other
features not working, code not proper; chat + research work.
Phases stopped, no new features, no push/ZIP. Base `00b29692`,
branch `fix45-b`, worktree `~/workspace/sangam-fix45-b`.
Method: twin-hunting probes over every B surface (analyze
grammar, instant forms, length detectors, finish reasons,
continuation join, code Run, scrubbers, voice tap-only, PAT
doors, bash tiers, wrong-shape payloads) on a small/no-model
footing. Real-model answer quality is NOT claimed here —
owner laptop retest is the proof.

## Defects found and fixed (8 groups)

1. **Analyze + instant twins.** Trailing median/mode/highest/
   lowest/graph/chart/trend and "analysis of 100 200 300"
   fell through while trailing average and "analyze …"
   worked. Instant now: "tip/discount on 1000 at 10%",
   "1000 par 20% discount", "1000 par 18% gst",
   "144 ka square root", "7 ka table", bare "gcd 12 18" /
   "lcm 12, 18", "max/min of 10 20 30",
   "10 20 30 ka total/average", "aaj ki date kya hai",
   "what is today date", unit-first "celsius to fahrenheit
   100" / "km to miles 5". Frontend candidate gate sends the
   new forms. Look-alikes ("analyze my life story",
   "analysis of my feelings") still fall through.

2. **Length detectors.** "chatbot banao" / "database design
   karo" kept the 512 tiny-model cap. Long-form: "email
   likho", "bhashan/nibandh/assignment likho", "notes/study
   plan/diet plan/business plan banao", bare
   "photosynthesis samjhao", "write an email …". Plain chat
   ("hi", "who won the game yesterday") keeps 512.

3. **Finish reasons + usage shape.** context_window/
   window_exceeded/budget_exceeded read UNKNOWN (a length-cut
   reply looked finished); timeout/timed_out/rate_limit/
   quota/overloaded now ERROR; refused/content_policy/
   harmful now CONTENT_FILTER; connection_lost CANCELLED.
   Bool token counts (prompt_tokens:true) read as 1 token —
   wrong shape is no usage now.

4. **Continuation partial-line restart.** A cut at "2. sec"
   continued as "2. second…" saved as "2. sec2. second";
   "- item" + "- item two" likewise. A ≥4-char overlap
   carrying space/punctuation drops; a bare shared number
   ("42" + "42…") is never eaten. Frontend joinContinuation
   mirror aligned, display == saved.

5. **Code Run refused ordinary Python.** super().__init__()
   (every textbook inheritance), custom decorators defined
   in the program, imported @contextmanager, @f.register,
   delattr with a plain literal name, dir()/memoryview(),
   descriptor __get__/__set_name__, __new__/__init_subclass__
   and operator dunders, f.__doc__, A().__str__() were
   refused; all run now (verified by executing). Escapes
   stay refused: __class__/__dict__/__bases__, computed/
   underscore getattr, os/open/eval, unknown decorator.

6. **Scrub parity.** saml_assertion and bluetooth_key leaked
   in text scrubbers; driver_license, ration_card,
   cin_number, bitcoin_address, presigned_url, signed_url,
   login_code and 2fa_code leaked in replay. All scrubbed
   in text (contracts + response_events), replay, undo
   journal and workflow export alike. Sort/cache/public/
   publishable keys and status codes stay readable.

7. **Voice tap-only + PAT door.** camera_on, location_on,
   firewall_off, antivirus_off, developer_mode,
   usb_debugging, sideload_app, release_version, update_app,
   airplane_mode, hotspot_on and vpn_off were voice-
   approvable while their open/share/disable/root/publish/
   update twins needed a tap. Lights/music/timers, ordinary
   note create and analyze_image stay voice-approvable.
   GET /models/llama-cpp/status probes the local llama
   server (wait_healthy) and was readable by any read-
   bearing PAT — session-only now; model catalogue reads
   unchanged.

8. **Bash tiers + wrong-shape 422s.** Block: declare -x /
   compgen -e / cat /proc/self/environ (bare-env dump
   twins), copying a credential directory, curl/wget
   uploading a .env file, tar-piping ~/.ssh. Ask: pip
   uninstall, service/systemctl restart, suspend/hibernate,
   journalctl --vacuum, outbound nc/ssh/ftp/telnet, nmap.
   Ordinary cat .env.example, curl upload of data.json, pip
   install and git push stay allowed. Wrong shape:
   approved/confirm/confirm_ask/budget_confirmed and
   automation enabled coerced "yes"/1 to True (a wrong-shape
   payload approved, committed, spent past a budget cap or
   activated an automation) — StrictBool plain 422 now.

## Verification

- `tests/test_fix45_backend.py` (11) + `test_fix44_backend.py`
  + `test_fix43_backend.py` + `test_data_analysis.py` +
  `test_p3_3_run_guardrails.py` + `test_p47_voice.py` +
  `test_response_events.py`: **209 passed, 1 failed**,
  isolated `--scratch-dir /dev/shm/sangam-fix45b`. The one
  failure is `test_run_agent_blocks_destructive_under_
  automatic`, the same pre-existing failure recorded in
  FIX44-B (verified failing identically on clean base then;
  executor is never invoked either way).
- JS `node --check` clean (chat, instant_commands); ruff
  clean on the new test file; `git diff --check` clean.
  `.venv-linux` never staged.

## Remaining honest gaps

- Real small-model quality (complete snake game, Analyze
  shape followed) needs the owner laptop retest; no
  zero-defect claim.
- Window games (pygame/tkinter/turtle), io/uuid/queue
  imports, metaclasses and vars()/locals() still cannot
  run in chat by design; plain reason given.
- Media engines, live providers, LAN phone pairing
  unexercised here.
