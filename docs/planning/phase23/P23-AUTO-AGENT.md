# P23-AUTO-AGENT — automation + agent reliability hunt (Phase 23)

Branch `phase23/auto`, base `cfbe1150`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging/
white-box/black-box. No new routes/tools/tables/Alembic (head stays
66); no frontend change, so the first-load budget is untouched.
Email still has NO agent send tool (pinned in the new suite);
AI-drafted automations still never auto-activate; delete / publish /
spend still wait for approval. P22/P21 records were read first;
nothing below repeats their fixes (lease, approval race, plan-first,
idempotency already done).

Failing-first: `tests/test_p23_auto_agent.py` (7 tests; 6 failed
pre-fix, the email guard passed).

## Findings fixed

- **Approval tray preview leaked bare and odd-shaped secrets.** The
  preview scrubbed labelled values (`token=…`, `Authorization: …`)
  but a bare provider-shaped key in a plain string
  (`deploy sk-…`), key-material field names with no secret/token
  word (`encryption_key`, `signing_key`, `ssh_key`), a set value, a
  bytes value, and a secret used as a dict key all rode into the
  tray — and to a paired device — verbatim. Preview text now also
  passes the canonical redactor set; segment matching covers the
  key-material names while keeping `monkey`/`author` readable;
  sets scrub like lists, bytes show as a size, dict keys scrub.
- **Workflow history/bundle scrubbing missed nested credentials.**
  `credentials: {pass: …}` recursed past the secret-name check
  (`pass` matches nothing) and `session_id` / `private_key` /
  `signing_key` were not secret names at all, so a shared bundle
  could carry a live secret while its readme claimed none were
  included. Nested objects/lists under a secret-named key now
  redact/blank whole (named in `scrubbed`, so the importer knows
  to refill); the name set covers session/private/signing/
  encryption/master keys, with `pin`/`otp` segment-bounded so
  `pinned_output` stays readable.
- **Template references could not address hyphenated ids or list
  items.** Node ids and input keys like `my-step`/`user-name` are
  valid — and what an AI draft commonly emits — but the template
  pattern never matched a hyphen, so the literal `{{...}}` text
  reached the step; `{{nodes.a.items.1}}` likewise resolved to "".
  Hyphen is now part of a segment, a numeric segment indexes a
  list (dict keys keep priority), and the unresolved-refs history
  note and the save-time refs check use the same lookup, so they
  neither miss nor falsely flag these refs.
- **Code node silently dropped kwargs and `**` unpacking.**
  `sorted(xs, reverse=True)` returned ascending and
  `{**x, 'b': 2}` dropped `x` — wrong results presented as
  success. Keyword arguments are honoured (a bad keyword fails
  honestly), `**` merges, and a result history cannot store as
  JSON (bytes, complex, non-finite) fails the step with a plain
  reason instead of crashing at run finalize. A skill node
  declaring `number` likewise rejects `nan`/`inf`/`1e999` instead
  of coercing them into silent comparisons and un-storable
  history.
- **Automation check history stored observed secrets verbatim.**
  The excerpt, diff and detail of a URL/file check were persisted
  as observed, secret-bearing page/file content included. They
  now pass the canonical redactor plus URL-userinfo scrubbing at
  the record boundary (an older unscrubbed stored excerpt cannot
  re-publish through a new diff either); the change hash still
  covers the raw value, so detection is unaffected.
- **Email/chat event trigger missed same-instant replacements.**
  The fingerprint was newest-stamp + count: one row deleted and a
  genuinely new one arriving with the same creation stamp and
  count never moved it, so the new mail/message was missed. The
  fingerprint now carries the newest row's id hash as a
  tie-break; the fire rule fires on a same-stamp/same-count
  replacement, stays silent on a deletion (count fell), and
  re-baselines silently when the stored fingerprint predates the
  id segment (format change, like P12).

## Evidence

- New file: 7 passed. Pre-fix: 6 failed / 1 passed (email guard).
- Isolated (`run_isolated_tests.py --scratch-dir /dev/shm/s23auto`):
  new + P17–P22 auto/agent **76 passed**; P10-auto + P11 +
  P13-stress + P7-10 programmable automations + phase3 workflows +
  workflow task controls + security redaction **94 passed + 1 fingerprint-format pin delta-verified**.
- Ruff: new test file clean; touched backend files at the
  pre-existing backlog count (216 before and after).

## Honest leftovers

- A bundle step whose whole `auth`/`credentials` object held only
  a template reference is now blanked whole (named in `scrubbed`)
  rather than preserving the template inside it — safe and
  honest, one refill for the importer.
- Template segments still cannot contain spaces or other
  punctuation; node ids with those characters remain unaddressable
  by template (they validate and run, downstream reads them via
  wires/merge).
- Live legs unexercised (no keys/devices): real mailbox/chat
  trigger polling, a paired device reading the tray.
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22).
