# P47-TELLING — proactive telling engine (REQ-C-V5 / REQ-I-16)

Branch `p47-telling` from `db5f70f8`. Coordinator merges; not pushed.

## What was built

Sangam tells him, two-way: *"Sangam also telling us. I am also
telling Sangam. Sangam also telling me."* One deterministic engine
(no model call anywhere — works with no model / no money / weak
laptop) decides what is worth telling, when, how loudly, and whether
he acknowledged it.

- **Queue** `telling_events` (`backend/telling_models.py`, Alembic
  `p47tell1a2b3`): source (`job|approval|reminder|calendar|
  automation|budget`), importance (`info|needs-you|urgent`), title/
  body, surface, status, `deliver_after`, repeat/shown counts,
  spoken flag, escalation + acknowledgement stamps.
- **Engine** `backend/telling.py`:
  - Prefs in the settings blob's backend-owned `telling` key
    (survives `PUT /user/settings` via `INTERNAL_SETTINGS_KEYS`):
    enabled, quiet hours (default 22:00–07:00, timezone-aware,
    overnight + same-day windows, both-null = off), `speak_urgent`
    (default off), per-source toggles (default all on). Strict
    validation; a damaged stored value falls back to calm defaults.
  - Quiet hours hold info/needs-you until quiet ends (next-open
    digest); urgent is shown at once and spoken in quiet hours only
    if he enabled spoken urgent.
  - Dedupe forever per key: repeats bump `repeat_count`, higher
    importance upgrades in place, an acknowledged telling is never
    re-created by a later scan.
  - Acknowledgement tracked (when + via strip/digest/resolved).
    Unacknowledged needs-you re-told **once** after 4h, urgent after
    1h — counted from when he could first see it, outside quiet
    hours, spoken flag reset for that one re-tell — then left alone
    (REQ-I-16 "re-told once, never nagging").
  - Spoken rules decided server-side: needs-you/urgent spoken when a
    voice session is active (`voiceAutoSpeak` on) outside quiet
    hours; urgent also when `speak_urgent` enabled. One calm
    sentence + event ids; frontend speaks via the existing voice
    controller TTS and marks spoken, so nothing is said twice.
    Info is never spoken.
- **Sources**:
  - Producer hook: every genuinely new notification
    (`notifications.record_notification`, live recordings only —
    reconciliation backfills do not nag) forwards into the queue in
    the same transaction: workflow/background/backup job done+failed,
    automation result, life reminder, system alert (urgent).
    Best-effort: a telling failure is logged, never breaks recording.
  - Deterministic collector (`collect_sources`, next-open /
    `what_needs_me` / briefing): pending approvals from the tray
    (decided approvals' tellings auto-resolve — denial and approval
    both close the telling), unread notifications from the last 7
    days (pre-batch backfill), due reminders (overdue ≥1 day =
    urgent), calendar starting within 60 minutes, budget warnings
    (soft crossed / 80% of hard = needs-you, hard reached = urgent,
    deduped per window/day/level).
- **Delivery**: calm strip under the approval strip (max 3
  needs-you/urgent rows + "Got it", one quiet updates line with
  View/Dismiss, held-count hint, nothing when nothing to say;
  approval tellings not duplicated — the approval strip is their
  action surface), 60s poll, next-open `POST /telling/collect`
  digest, 44px touch targets on phones. Settings → General →
  "Telling you things": quiet hours, timezone, spoken-urgent,
  per-source switches.
- **`what_needs_me()`** agent tool (allow-tier, read-only,
  deterministic intent phrases for weak models) + `GET
  /telling/what-needs-me`: approvals + failures + reminders +
  deadlines + updates in plain words.
- **Briefing fed from the same queue**: `telling` is a briefing
  section and in the default include ("What needs you:" first);
  `compose_daily_brief` carries a `telling` summary/counts block.
- Routes (+8, in the eager notifications router): `GET /telling`,
  `POST /telling/collect`, `GET /telling/what-needs-me`,
  `POST /telling/{id}/ack`, `POST /telling/ack-all`,
  `POST /telling/spoken`, `GET|PUT /telling/settings`.

## Honest status / leftovers

- **Not live-proven on his laptop/phone.** Strip rendering, spoken
  TTS and the settings section are verified by module parse/link
  (158 JS modules) and API tests, not by a browser session or his
  retest. Voice-session detection is the `voiceAutoSpeak` setting
  (he is in a spoken conversation), not a live wake-word session —
  that arrives with the voice batch; the server contract
  (`speak.text` + `event_ids`) is ready for it.
- Approval tellings come from the in-memory tray collector, not a
  producer hook at defer time (the tray has no DB session); they
  appear on next collect/poll (≤60s) — the approval strip itself is
  still instant. Durable approval rows in `hooks.py` are not scanned.
- Email is not a telling source (REQ-C §7 listed "important email";
  no importance signal exists yet — unread count stays in the daily
  brief). Night-work/morning-report content beyond the queue
  (spend per agent, guesses/questions, answer-back actions) is
  REQ-I-16's remaining slice, not this batch.
- No push to phone from the telling engine itself; existing
  Gotify/channel dispatch on notifications is unchanged.
- Coordinator consolidation: test-file counts in docs (655/649 →
  656/650 on this branch) and any cross-batch pin re-basing
  (routes 1337, JS 158, settings sections 34, tools 66 re-based
  here). `RESUME.md`/`CODEX_PROGRESS.md` untouched by design.
- Requirement status: REQ-C-V5 and REQ-I-16 move from Partial
  toward Implemented for the telling engine itself; do not claim
  fully Implemented until his laptop/phone retest (spoken + strip)
  and the night-report slice land. 729/4/0 unchanged by this batch.

## Tests

- `tests/test_p47_telling.py` — 9 tests: quiet windows (overnight/
  same-day/null, Asia/Kolkata), prefs validation, dedupe/ack/
  escalation-once, source toggle + engine off, collectors
  (reminder/calendar/job/automation) + what-needs-me + ack/dismiss/
  spoken over HTTP, approval denial+approval resolution, budget
  urgent + notification hook + daily brief + briefing section +
  tool registration/owner scope, spoken voice-session rules, owner
  isolation. All pass.
- Adjacent: scheduled notifications + permission matrix + P8
  briefing (24), P9 agent-live + docs/routes drift (15), Alembic
  chain + whitebox (10), capability orchestration + budgets (in the
  55-pass run). Frontend: `check_frontend_modules.mjs` — all 158
  modules parse + link.
