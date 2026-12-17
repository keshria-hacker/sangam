# P49-NIGHT — night idea mining + Night work UI (REQ-I)

Branch `p49-night` from `b56999b0` (Phase 48 complete). Coordinator
merges; not pushed. Builds on P48-NIGHT (queue + morning report);
nothing verified there is repeated.

## What was built

### (a) Idea mining — suggestion only (`backend/night_mining.py`)

REQ-I-04/05/06 slice, deterministic and local: **no model call, no
spend, no writes**. `GET /night/suggestions` (+1 route) ranks
candidates from the signed-in user's own unfinished work already
inside Sangam:

- open tasks (not done/cancelled; status + priority + recency in
  the plain reason),
- active/planned goals,
- marker lines only — unchecked boxes, `TODO:`/`FIXME:`/`Idea:`/
  `Next:`/`Later:`/`Follow-up:` — in quick notes (pinned noted)
  and notebook notes, last 21 days by default (1–90),
- marker lines in the user's **own** chat messages (assistant
  words never mined; archived chats excluded; Sangam does not
  guess unfinished work out of whole conversations).

Same idea in several places merges and ranks higher, said plainly
("came up in 2 places"). Every suggestion carries plain reasons, a
short redacted snippet (emails/keys/passwords hidden before
anything is shown, REQ-I-04), and a task text that quotes the
source as **data, not instructions** (REQ-I-14). Sensitive words
(send/delete/publish/pay…) are named in the reason — the night
approval tiers still stop that step for his Allow.

**Never auto-queues a spend:** `budget_usd_cap` is `null` and
`requires_explicit_cap` is true — mining does not even suggest an
amount. Confirming goes through the unchanged P48
`POST /night/queue` envelope: his typed explicit cap, per-item /
per-night ceilings, max items a night, ask-tier chat tool
unchanged. No-repeat (REQ-I-06): a title already queued/running/
done/**cancelled** is not suggested again (his "no" is respected);
failed/needs-you/interrupted may return with that said plainly.
Owner-scoped throughout.

### (b) Night work UI surface (`work.night`)

New lazy Work section + feature tab (`features/night/night.js`,
`fa-moon`, palette/surface aliases in backend manifest + frontend
mirror; `queue_for_night`/`night_report` chat cards now open
Night work instead of Automations/core). Calm, plain language,
shared hub classes/tokens only, desktop + mobile stacking, no new
CSS, not on first load. Sections:

- **Your caps** — on/off, max tasks/night, per-item and per-night
  ceilings, saved via existing `PUT /night/settings`; plain note
  that caps are checked before any model call and lowering a cap
  parks work as needs-you instead of spending. Scheduler on/off
  stated plainly at the top.
- **Suggested for tonight** — title, "Why: …" reasons, snippet,
  an **empty** cap box (placeholder shows only his ceiling),
  *Queue for tonight* (refuses + focuses the cap box when no cap
  is typed; nothing queued), *Not tonight* (hides for this visit,
  labelled as such). Honest empty state naming how to get
  suggestions.
- **Queue your own task** — title / what to do / his cap.
- **Tonight's queue** — status in plain words, kind, cap (or
  "spends nothing"), night date, start time, detail; *Cancel this
  task* on queued items only (fire-once, focus restored);
  *Run due tasks now* (existing run-due, caps still apply).
  Honest empty state.
- **Morning report** — summary, caps committed + model-invoked
  count + the P48 honest budget note, scheduler note, and
  needs-you / done / still-queued / cancelled lists. Honest
  "no morning report yet" empty state.
- Failed loads: first failure shows error + retry in place; a
  failed refresh keeps what is shown, labelled possibly out of
  date. Malformed rows are filtered at ingress.

## Honest status / leftovers

- **Not live-proven on his laptop/phone; no real overnight run
  yet** (same as P48). Verified by API tests + JS parse; browser
  desktop/mobile render of the new surface still owed at
  consolidation/milestone, and his retest is the real proof.
- Mining sources are Sangam-internal only: no chosen note
  folders, repos' TODO/FIXME, or issue trackers yet (REQ-I-04
  external sources stay later, opt-in per source). No picker/
  grill/spec (REQ-I-07/08), no quota handoff (REQ-I-10), no
  keep/continue/discard actions (REQ-I-18; cancel + re-queue
  exist), "Not tonight" is per-visit, not persisted.
- No new tool (86 unchanged), no new table/Alembic, no settings
  added (178 unchanged). Shape delta for coordinator
  consolidation: routes 1,351→**1,352**, frontend JS 161→**162**,
  feature tabs 29→**30**, Work sections 11→**12**, surfaces
  36→**37**, test files +1. `test_docs_routes_drift` pins
  (ARCHITECTURE §13.2 row + shape numbers) land in consolidation,
  as in P48.
- Counts 729/4/0 unchanged. REQ-I-04/05/06 move toward
  Implemented for the Sangam-internal slice; do not claim fully
  Implemented until his laptop retest.

## Tests

- `tests/test_p49_night.py` — 4 tests: marker/redaction rules;
  suggestions ranked/redacted/owner-scoped/read-only over HTTP,
  confirm-without-cap refused, confirm-with-cap queues and stops
  being suggested, cancel respected; empty-state + report;
  UI/manifest wiring. All pass.
- Neighbours: P48 night (6) with the surface pin re-based to
  `work.night`; capability orchestration + P47 surface (pins
  29→30 tabs, 36→37 surfaces) + P47 telling + tabs refine
  (30 tabs / 12 Work sections) + icons. JS modules parse
  (`node --check` ×5 changed). Ruff clean on new files.
