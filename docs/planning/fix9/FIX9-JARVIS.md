# FIX9-JARVIS — agent/Jarvis defect hunt (fix round 9)

Base `8f867a1d`, branch `fix9-jarvis`. Phases stopped, fix-only:
no new features, tools or settings; no push. Each group below was
reproduced first (probe), then fixed, with regression tests in
`tests/test_fix9_jarvis.py` (13 tests).

## Defect groups fixed

1. **Secret scrub — digit-suffixed keys leaked.** `password1`,
   `myPassword123`, `token2`, `cvv2`, `otp1`, `secret2`, `auth2`
   rode through the approval preview (and `auth2` through the undo
   journal). Segment matching now strips a trailing number;
   `author2`/`pinned` stay readable.
2. **Secret scrub — text forms leaked.** `password1=…`,
   `password is hunter2x`, `api key is …`, `X-Api-Key <value>`
   (space form), `Authorization: Digest …, response=…`, and a bare
   Luhn-valid card number (grouped or not) rode verbatim. Plain
   sentences (`password is required`, `token is expired`) and
   non-Luhn order ids stay readable.
3. **Journal scrub parity.** Journal strings used only the
   canonical redactor, so the forms in (2) were journaled and
   handed to the model by `get_workflow`. One scrubber now.
   A set/bytes payload also fell through to `json default=str`
   repr, secrets included; both are scrubbed/named by size.
4. **Telling words unscrubbed.** Telling title/body were stored
   verbatim, then shown on the strip, spoken aloud and sent to a
   paired phone — a job failure carrying `api_key=…` was told
   whole. The telling copy is scrubbed at `tell()` and on output
   (legacy rows); the source row keeps the user's words.
5. **Night/undo failure detail unscrubbed.** Night item `detail`
   (executor/provider error text) and undo label/error were stored
   and reported verbatim. Scrubbed at write and on output.
6. **Tool selection misalignment + duplicates.** A nameless
   candidate shifted every description vector one place (tools
   ranked by another tool's description); duplicate names were
   offered/selected repeatedly, one tool eating the whole cap.
   First occurrence wins, descriptions align with offered rows.
   Junk caps (nan/inf/str/None) crashed the turn; they fall back
   to the default cap.
7. **Instant reminder compound/buried times.** Two stated times
   (`call in 2 hours tomorrow`, `call at 5 pm in 2 hours`, leading
   forms too) kept one and buried the other in the title, firing
   at a time not asked for. A buried stated time (`call in 2
   hours and email mom`) and ordinal dates (`on 5th`, `on the
   1st`) saved no-time reminders. All fall through to the model.
   `note down: buy milk` saved `down: buy milk`; fixed.
8. **Shell guard bypasses.** `rm -rf //`, `rm -rf /./`,
   `rm -rf ~user/.*`, `rm -rf sub/..` were only ask-tier;
   `find / -delete` (also `~`, `/etc`) was **allow** — under the
   automatic policy it ran with no approval; `curl … | sudo bash`
   was ask; `docker volume prune` and `chmod 777 /etc/passwd`
   were allow. Now block/ask as appropriate; scoped work
   (`rm -rf ./build`, `find . -name …`) unchanged.
9. **Permission policy junk shapes crashed the gate.**
   Non-dict args / non-text policy raised instead of deciding;
   a bare-string `require_approval` matched by substring.
   Junk args ask; one name means that one tool.
10. **Circuit breaker invalid caps failed open.** NaN/negative/inf
    token or spend caps compared false against every spend, so
    the breaker never tripped. Invalid caps now trip plainly
    before spending (0/None still means no cap). Spend exactly
    at the cap now trips (token-axis/budget-row parity; it kept
    spending before). `worst_case_estimate` junk steps/output
    crashed the guarded run; they degrade to one step/default.
11. **Executor bounds honoured literally.** `max_retries=inf`
    retried a transient read forever; nan/zero timeout killed
    every call; negative result cap mangled content. Bounds
    clamp to sane values at construction.
12. **Workflow-from-prompt caps.** An overlong name was silently
    cut at storage; an unbounded description went to the drafting
    model whole (spend + context). Both refuse plainly
    (200 / 8000 chars, night-queue precedent). Draft-first/off
    and approval behaviour unchanged.

## Verification

- `tests/test_fix9_jarvis.py`: 13 passed (isolated runner).
- Related suites (fix6/fix7 jarvis, telling, night, undo,
  guardrails, permission matrix, tool selection, approval laws,
  redaction): 195 passed; 3 failures found and fixed in-round
  (`rm -rf ~/` regression from the new rm target, and a night
  dedupe-title change that broke the established key-is-identity
  contract — reverted), then guardrails + fix9 (115 passed) and
  the night queue test + fix9 re-run green.
- Counts unchanged (729/4/0); no new tools/settings; no push.
