# FIX44-B — backend / features / length / code / analyze

Owner: replies stop at the length limit, analyze and other
features not working, code not proper; chat + research work.
Phases stopped, no new features, no push/ZIP. Base `a40aee6c`,
branch `fix44-b`, worktree `~/workspace/sangam-fix44-b`.
Method: twin-hunting probes over every B surface (analyze
grammar, instant forms, length detectors, finish reasons,
continuation join, code Run, CSV analyze, scrubbers, voice
tap-only, PAT doors, bash tiers, wrong-shape payloads) on a
small/no-model footing. Real-model answer quality is NOT
claimed here — owner laptop retest is the proof.

## Defects found and fixed (8 groups)

1. **Analyze read wrong arithmetic, not just fell through.**
   "analyze Q1 100 Q2 150" split labels into q=1, 100…;
   "1e3 2e3" into 1, e=3…; "2023 100 2024 150" treated years
   as values; "100,200,300" as one giant thousands number.
   Now Q1/year/scientific labels and comma lists read as
   stated (space-separated thousands grouping unchanged).
   Also instant now: "80/100 90/100" and repeated
   "80 out of 100, 90 out of 100" (out-of kept), "10k 20k",
   "1.5 lakh 2 lakh", "jan 100/-", "60kg", "30°C",
   "170 175 180 cm", ".5 .75", "jan|100", trailing
   "average", "following data" topic filler. Look-alikes
   ("analyze my life story", trailing bare label) still fall
   through to the model. CSV analyze: a tab/semicolon
   spreadsheet paste read as one text column — delimiter is
   sniffed from the header line; comma CSV unchanged.

2. **Instant twins.** "todo buy milk" / "add todo…",
   "split bill 1000 between 4" / "1000 split by 4",
   "interest on 10000 at 10% for 2 years" / "simple interest
   10000 10% 2 years" (bare interest = simple), and
   "remind me please to call home" no longer saves the title
   "please to call home". Frontend candidate gate sends the
   new forms.

3. **Length.** Code detector: "website/app bana do",
   "make a stopwatch", "quiz banao", "make tic tac toe",
   timer/clock/chat-app forms kept the 512 tiny-model cap.
   Long-form: "application likho", "resume banao", "kahani/
   story sunao", "gravity samjhao detail me", "detail
   answer", "pros and cons", "advantages and
   disadvantages", "make a table of planets", compare forms.
   Finish reasons: camelCase "maxTokens", "*_reached",
   "truncated"/"incomplete"/"max_length" read UNKNOWN (a
   length-cut reply looked finished); eos/end_of_turn/
   stop_sequence, tool_call, safety_filter,
   cancelled_by_user now normalise. Continuation: a repeated
   SHORT code line ("y=2") and a whole repeated block after a
   reopened fence were duplicated into the saved reply;
   trailing space before the cut doubled. Frontend
   joinContinuation mirror was behind the backend (fence
   close rules, lowercase glue) — aligned, display == saved.

4. **Code Run refused ordinary Python.** match statements,
   with-blocks over a user class, functools.lru_cache/cache
   and pure stdlib (operator/copy/pprint/hashlib/base64/csv/
   html/array/contextlib), getattr/setattr with a plain
   literal name, __slots__/__all__, and any "__" in text
   ("____", printed "__init__") were refused; ascii/
   Ellipsis/NotImplemented/TimeoutError etc. validated but
   were undefined in the child (misleading NameError). All
   run now (verified by executing). Escapes stay refused:
   format-string dunder traversal, computed/underscore
   getattr names, os/open. Run button now shows for
   python3/py3 fences (backend already accepted them).

5. **Scrub parity.** Labels one scrubber knew and another
   leaked — fingerprint, medical_record, pem_file,
   iccid_number, face_template, vehicle_number,
   credit/debit_card, door *_code (gate/safe/vault/alarm/
   garage/access/security/confirmation/invite/coupon/
   voucher/one_time/backup), magic_link, tax_id, vat_number,
   security_question, gcp_service_account, amqp_url,
   deploy/anon/payment keys, bare pat, signing_certificate —
   now scrubbed in text (contracts + response_events),
   replay, undo journal and workflow export alike.
   publishable_key (public by design) stays readable in
   replay; sort/cache/public keys, status/promo codes,
   order/customer ids unchanged.

6. **Voice tap-only twins.** create/make image, edit/enhance
   photo, create audio, synthesize/dub/translate audio,
   open_camera, find_my_phone, sleep_computer, log_out,
   update_system, call_taxi, accept_friend_request and bare
   hire were voice-approvable while their generate/edit/
   locate/shutdown/sign-out twins needed a tap. Follow/mute,
   play/pause, volume, open app, ordinary note create/edit
   stay voice-approvable.

7. **PAT fetch doors session-only.** GET /search (focused
   web search, /websearch twin) and connector
   search/item/health GETs (stored OAuth tokens) were
   readable by any read-bearing PAT. Session-only now;
   /search/focus-presets, /connectors list and
   /connectors/{name}/audit stored reads unchanged.

8. **Bash tiers + wrong-shape 422s.** Block: bare
   env/printenv/export -p dump, cat .env* (template
   .env.example stays allowed), cat shell history. Ask:
   scp/rsync to a remote host, terraform/kubectl apply,
   xargs rm, truncate -s 0, wipe/srm, mv to /dev/null,
   recursive rm, su, aa-disable, history, nc -l, git tag -d,
   chmod 777/666, chown root. Ordinary local cp/mv, git
   push, pip install, chmod 600, terraform plan stay
   allowed. Wrong shape: data-analysis confirmed:"yes"/1
   coerced to True (bypassed over-threshold confirmation) —
   StrictBool now; op value:true became 1.0 — plain 422;
   unknown fields on code-run/instant-command were silently
   ignored — extra=forbid plain 422.

## Verification

- `tests/test_fix44_backend.py` (12) + `test_fix43_backend.py`
  (14): **26 passed**, isolated
  `--scratch-dir /dev/shm/sangam-fix44b`.
- Neighbouring: fix42-B, fix41-B code, data_analysis,
  p3-3 guardrails, p47 voice, fix40 backend: **176 passed,
  1 failed** — `test_run_agent_blocks_destructive_under_
  automatic` (shutdown wording pin: policy denies before the
  shell-guard wording). Verified failing identically on
  clean base `a40aee6c` in a separate worktree — pre-existing,
  not this branch; executor is never invoked either way.
- JS `node --check` clean (chat, instant_commands,
  message_view); ruff clean on the new test file;
  `git diff --check` clean. `.venv-linux` never staged.

## Remaining honest gaps

- Real small-model quality (complete snake game, Analyze
  shape followed) needs the owner laptop retest; no
  zero-defect claim.
- Window games (pygame/tkinter/turtle), io/uuid/queue imports
  still cannot run in chat by design; plain reason given.
- Media engines, live providers, LAN phone pairing
  unexercised here.
