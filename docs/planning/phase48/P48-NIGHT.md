# P48-NIGHT — overnight queue + morning report (REQ-I)

Branch `p48-night` from `f2efba2e`. Coordinator merges; not pushed.
Central docs untouched by design (see coordinator wording below).

## What was built

The SleepyToken pattern adapted inside Sangam's approval/budget
caps, never its no-questions autonomy: he pins tasks for tonight,
Sangam runs them while he sleeps, and in the morning Sangam *tells*
him (REQ-I-16 on the P47 telling queue). Pinned tasks only — no
idea mining/picking (REQ-I-04→08 stay later slices).

- **Queue** `night_items` + `night_reports`
  (`backend/night_models.py`, Alembic `p48night1a2b3` revising
  `p47tell1a2b3`): kind (`agent|briefing|backup|chat`), title/task,
  optional model, explicit `budget_usd_cap`, status
  (`queued|running|done|failed|needs_you|cancelled|interrupted`),
  `night_date` (evening date in the telling timezone), `run_after`,
  dedupe key, executing automation id, plain detail.
- **Envelope/caps** (`backend/night.py`, settings blob `night`
  key, strict validation, damaged value → calm defaults): enabled,
  max 6 items/night, per-item cap $1.00, per-night cap $2.00
  (defaults; his to change). Queueing is the approval: API = he
  queues it himself; chat tool `queue_for_night` is ask-tier +
  chat-approval-gated + voice tap-only. Agent items **require** an
  explicit positive cap inside both ceilings; deterministic kinds
  refuse a cap (no model call, no spend). Nightly item cap checked
  at queue time; caps re-checked at run time (a lowered cap parks
  the item as needs-you, model not called).
- **Runner** `run_due`: rides the existing opt-in scheduler tick
  (`SANGAM_RUN_TRIGGERS=1`, in `run_guardrails` loop beside
  automations) and `POST /night/run-due`. Default start = tonight's
  quiet-hours start (telling prefs); a default-timed item ticked in
  daytime is held for quiet hours (`force` from the present user
  overrides the hold, never the caps); an explicit `run_after` is
  honoured. Exactly-once conditional-UPDATE claim; a run whose
  process died (>2h running) becomes `interrupted` and is reported,
  never silently re-run (could spend twice).
- **Execution reuses automations, no duplicate engine**: each item
  runs as a disabled one-shot automation (`Night: <title>`,
  `max_runs=1`, `max_model_runs=1`, `budget_usd_per_run` = approved
  cap) through `execute_automation` — per-run worst-case budget
  gate, global budget reservation/settlement, run history,
  notifications→telling, and agent approval tiers all unchanged. A
  sensitive step at night waits in the approval tray and the item
  lands `needs_you` with the tool named; nothing is auto-approved,
  activated, published, sent or pushed. Budget-blocked/capped runs
  are needs-you; failures are plain (`failed` + detail, no fake
  done). The agent task text carries a night note (stop and say
  what needs him) as guidance — enforcement is the tiers/caps, not
  the prompt.
- **Morning report**: per night, done / failed+interrupted /
  needs-you / still-queued / cancelled with per-item detail, caps
  committed by started agent items, model-invoked count, and the
  honest note (caps are ceilings checked before the call, actual
  spend is in budget status; Sangam runs its own models inside the
  caps and does **not** use other apps' subscriptions/quotas —
  REQ-I-03). Stored in `night_reports`, told via the telling queue
  (new `night` source, toggle in telling settings; needs-you
  importance when anything needs him, else info; held until quiet
  hours end by the telling engine; signature dedupe so a changed
  report re-tells once, an unchanged one never nags). Finished
  nights are told automatically after a tick; `GET /night/report`
  reads/regenerates without telling.
- **Routes (+7**, eager notifications router): `POST|GET
  /night/queue`, `POST /night/queue/{id}/cancel`,
  `POST /night/run-due`, `GET /night/report`,
  `GET|PUT /night/settings`. Queue/report responses state plainly
  when the background scheduler is off.
- **Tools (+2 → 80)**: `queue_for_night` (ask, chat-gated, voice
  sensitive, undo = cancel the queued item) and `night_report`
  (allow read), registered in permission matrix/default approvals,
  capability manifest (`work.automations`/`core`), orchestration
  phrases ("do it tonight", "while i sleep", "morning report" —
  moved from `what_needs_me`), BUILTIN names, CHAT_AGENT_TOOLS,
  result schemas, tool audit, chat activity labels/result cards.
  Tool-count pins re-based 78→80 in the nine pinning test files.

## Honest status / leftovers

- **Not live-proven on his laptop/phone, and no real overnight run
  yet.** Verified by API/engine tests with a fake agent step; a
  real local-model night task and his morning retest are still owed.
- The runner needs Sangam open and `SANGAM_RUN_TRIGGERS=1` (existing
  scheduler opt-in, surfaced in API/tool replies) or a manual
  run-due. No keep-awake/battery handling (REQ-I-15), no parallel
  agents (sequential per tick), no mining/picker/spec/grill
  (REQ-I-04→08), no quota handoff (REQ-I-10 — caps park work as
  needs-you instead), no replay UI (REQ-I-17; run history +
  report are the audit), no keep/continue/discard actions yet
  (REQ-I-18; cancel + re-queue exist), no night settings UI section
  (API + telling source toggle only; queue visibility is the API,
  chat tools, automations history and the morning telling).
- Actual per-item spend is not ledgered per item (automation
  precedent): the report shows caps committed, not invented actuals.
- Coordinator consolidation: routes 1339→**1346**, tables
  185→**187**, Alembic 69→**70** (head `p48night1a2b3`), tools
  78→**80**, test files +1. `test_docs_routes_drift` fails only on
  the route pin (expected 1339, found 1346) until ARCHITECTURE §13.2
  rows + shape numbers land in consolidation; RESUME/CODEX/
  CHANGELOG untouched by design.
- Requirement status: REQ-I-01/02/06/09/11/12/16 move from Partial
  toward Implemented for the pinned-task slice; do not claim fully
  Implemented until his laptop overnight retest. 729/4/0 unchanged.

## Tests

- `tests/test_p48_night.py` — 6 tests: prefs/tonight rules, queue
  caps/dedupe/cancel/owner isolation over HTTP, deterministic
  exactly-once + quiet hold/force, agent per-night cap parking +
  approval needs-you + morning report telling held by quiet hours,
  plain failure + stale-run recovery, tool registration/gating/
  undo/live handlers/intent phrases. All pass.
- Neighbours: telling + permission matrix + tool schemas + Alembic
  chain + capability orchestration (68), agent-live p9/p10 +
  surface/workflow (49+1 pin fixed), p16/p17 capability, voice p47,
  programmable automations, budgets, scheduled notifications,
  p3-21/p3-59 layering (88 with the new file). Frontend modules
  160/160 parse+link. Ruff clean on new files.
