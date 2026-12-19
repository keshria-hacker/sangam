# FIX50-B — backend / features / security

Owner: replies stop at the length limit, analyze and other
features not working, code not proper, suggestions/thinking
confuse him; chat + research work. Phases stopped, no new
features, no push/ZIP. Base `03470c59`, branch `fix50-b`,
worktree `~/workspace/sangam-fix50-b`.
Method: twin-hunting probes over every B surface (analyze/
instant Hinglish grammar, length detectors + short guards,
finish-reason spellings, continuation join, code Run
execution, scrub parity across all five scrubbers, voice
tap-only, PAT doors from the real route inventory, bash
tiers, wrong-shape payloads) on a small/no-model footing,
repro tests first (all 8 groups failed before the fix).
Real-model answer quality is NOT claimed here — owner
laptop retest is the proof.

## Defects found and fixed (8 groups, 8 tests)

1. **Analyze + instant Hinglish twins.** "vishleshan karo /
   kar do …", "ankdon/data ka vishleshan …" fell through
   while analyze worked. Instant now: yog/antar/gunanphal/
   shesh nikalo-karo, varg/ghan nikalo, bahulak (mode) /
   parasar (range) nikalo, pratishat nikalo, ausat karo,
   "5 ka factorial nikalo", bade/chhote akshar + capital/
   small me likho (essay/story/code text still falls
   through), ulta likh do / reverse likho, shabd ginna hai
   / words gin do, akshar gin do / kitne akshar hain,
   tarikh/dinank/samaya forms, parso konsa din, table
   sunao (bare), bill baant do, random number batao
   (bare range), umr with a numeric date (dd-mm-yyyy /
   dd/mm/yyyy). Frontend candidate gate aligned.
   Look-alikes ("vishleshan karo is kahani ka", "yog ke
   fayde", "bade akshar me essay likho") still fall
   through.

2. **Length detectors.** nibandh/patra/saransh batao-likho,
   timetable/chart/flowchart/mind-map banao, vistar se
   batao, paribhasha/derivation/proof/formula
   batao, udaharan/examples do, important topics, question
   paper banao, solution/hal batao, solve karo … question,
   diet chart, project/practical file, experiment likho
   died at the 512 tiny-model cap; dashboard/form banao
   were verb-first only in the code detector. Explicit
   short asks now keep the small cap: "2-3 lines me…"
   (plural), ek/one paragraph, "50 words / 100 shabdon
   me…", chhoti si kahani.

3. **Finish reasons + continuation.** max_output_tokens_
   reached / output_tokens_exceeded / token_budget /
   context_limit_exceeded / context_overflow / generation_
   limit_reached / response_too_long / max_seq_len /
   input_limit / request_too_large read UNKNOWN (a
   length-cut reply looked finished); eos_token_id /
   endoftext / "<|endoftext|>", tool_choice / function_
   calling / invoke_tool, user_abort / request_cancelled,
   safety/content/policy-blocked / toxicity / profanity /
   sexual_content / hateful_content / spam, and
   overloaded/rate-limit/quota/model/upstream/generation/
   inference *_error, insufficient_balance, oom /
   out_of_memory read UNKNOWN. Continuation: number/letter
   sequence restart ("10 20 30" + "30 40", "1, 2, 3" +
   "3, 4", "A B C" + "C, D") and a repeated "..." after a
   trailing space duplicated; a bare shared number/word
   ("42" + "42…", "very" + "very good") is still never
   eaten. Frontend joinContinuation mirror aligned,
   display == saved.

4. **Code Run pure imports + submodule drift.** tomllib /
   configparser / plistlib / quopri and the pure submodules
   html.parser / http.cookies / email.utils /
   xml.etree.ElementTree were refused, so ordinary correct
   code would not Run; html.parser also validated (html
   root allowed) then failed in the child, and a plain
   "import urllib.parse / http.cookies /
   xml.etree.ElementTree as ET" validated then died
   (the submodule was returned where the package belongs).
   All run now (verified by executing). Escapes
   (os/socket/http.client/smtplib/xml.sax/__class__/eval)
   stay refused, plainly.

5. **Scrub parity.** vin/mac (replay segments), pran/
   abha/tin (+ _number forms; uan/tan/health-id twins)
   and voice_id (face_id twin) leaked in text (contracts
   + response_events, incl. the plain-scrub trigger),
   undo journal and workflow export while chassis/
   mac_address/uan/tan/health_id/face_id were scrubbed.
   All scrubbed alike now; sort/public keys, status codes,
   customer/account ids and company/cinnamon/dinner stay
   readable by design.

6. **Voice tap-only + PAT doors.** dm/ping/nudge/text/
   whatsapp/telegram/imessage a user (message twins),
   repost (post twin), invest_stock, return_item (refund
   twin), port_number, backup_phone, set/change_status
   (update_status twin), edit_profile, change/set_avatar,
   print_file and report_card_lost were voice-approvable;
   follow/mute/pin/timers stay approvable by design. A
   read PAT could probe runtime drivers (GET
   /agent/runtime/drivers and the caller-named
   /{name}/detect PATH oracle) and build the baseline
   code graph (GET /knowledge/graph/check); an admin-lite
   PAT could record a run-verify verdict with a default
   CI fetch for a caller repo/commit (POST
   /runs/{id}/verify) — session-only now; motion
   templates and ordinary reads/writes unchanged.

7. **Bash credential fetch.** aws configure get (secret/
   access-key/session-token), aws sts get-session-token,
   gcloud auth application-default print-access-token,
   gh auth status --show-token, git credential fill/
   approve, kubectl get secret -o jsonpath, cat
   ~/.git-credentials / ~/.azure/msal_token_cache.json,
   curl -T uploading a credential file, tar-ing one up,
   and an inline interpreter opening one
   (python open('credentials.json'), node readFileSync
   ('key.pem')) were allow-tier. Ordinary aws s3 ls,
   gh auth status, kubectl get pods, tar README,
   curl -d @data.json, python3 -c "print(1)" stay allowed.

8. **Wrong-shape 422s.** Chat locked/favourite/archived,
   message pinned/favorite, code-agent tdd_mode/lifecycle/
   preflight/fresh_review + plan_first, ledger preflight
   include_memory (its tools/web_search twins were fixed
   in round 49), project archived/membership include +
   expected_include, auto-title force, package-export all,
   browser replay_strict, run-verify check_ci, pipeline
   persistent, creator model_invocation, hive
   reply_expected/broadcast, seed include_external,
   compare blind, password-generator options, follow-ups
   refresh, chat require_image_input and provider-key
   enabled/reset_health coerced "yes"/1 to True —
   StrictBool plain 422 now.

## Verification

- Repro first: `tests/test_fix50_b.py` — failed before the
  fix (first group), **8 passed** after (direct run).
- Isolated runner, scratch `/dev/shm/s50b`:
  `scripts/run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/s50b -- tests/test_fix50_b.py
  tests/test_fix49_b.py tests/test_fix48_b_backend.py
  tests/test_fix47_b.py tests/test_data_analysis.py
  tests/test_response_events.py tests/test_p47_voice.py
  tests/test_security_redaction.py` — **122 passed**.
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
  as an instant answer. Age from a bare year ("umr nikalo
  2000") still falls through rather than guessing a
  birthday.
- Window games (pygame/tkinter/turtle), pathlib, zoneinfo,
  codecs, pickle/marshal, unittest/doctest, metaclasses
  and vars()/locals() still cannot run in chat by design;
  plain reason given up front.
- Bare "key"/"private" scrubbing stays credential-shape
  only in undo; email/phone/salary and generic
  customer/account/employee/student ids stay readable by
  the recorded design.
- Media engines, live providers, LAN phone pairing
  unexercised here.
