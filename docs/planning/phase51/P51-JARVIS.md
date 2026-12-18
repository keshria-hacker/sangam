# P51-JARVIS — automation depth + extensions status (2026-12-17)

Base `9e82c9ae` (Phase 50 complete), branch `p51-jarvis`. Owner
vision: tell Sangam anything, it does everything anywhere inside,
two-way telling; no bias/lies. Gates held: no push, no packaging,
flagged items untouched (voice cloning / FaceSwap / own-app
analytics / OS tweaking), language held, no keys asked/recorded,
no reference branding (existing Sangam services only).

## Honest re-audit (90 tools at base)

Read first: REQ-C (Phase 45 audit 6 Have / 17 Partial / 6 Missing
of 29 feature sections), REQ-B Jarvis core, and the P50-JARVIS
record (9 / 14 / 6 at its base; night queue + telling preferences
closed there). P50's own next-P1 list named: activity
list/cancel/retry, export_artifact, research/ingest/notebook
tools, email approve-to-send, automation edit/run-now. This batch
closes the automation item whole and turns one Missing surface
Partial, because both have complete existing backends and can be
made safe under the standing rules (approval on spend/activate,
AI-drafted automations never auto-activate, email never
auto-sends — untouched here).

Verdict movement: work.automations Partial → **Have** (create
draft / list / edit / run-now / history / on-off / delete, all by
prompt, visible, approval where sensitive, journaled undo or
honest no-undo). library.extensions Missing → **Partial**
(status by prompt; enable/disable stays a Library tap — toggling
capabilities by prompt needs its own approval design and was not
smuggled in). Counts of 29 sections: **Have 10 / Partial 14 /
Missing 5** (security, engineering, studio, templates,
reference). Still honestly not "everything".

## What landed (90 → 94 tools)

No new routes, no new tables:

1. `update_automation(automation_id, name?, trigger?, task?)` —
   partial edit; validates with the same validators as the route,
   preserves action/config/other keys/expiry, CAS-guarded against
   a concurrent change, and **never flips on/off** (editing a
   draft keeps it off, editing a live one keeps it on;
   `set_automation_enabled` stays the separately approved
   activation path). No-op / bad trigger / task on a non-task
   action refuse in plain words and change nothing. Ask-tier +
   chat approval gate + voice tap-only. Journaled
   (`automation_restore` mode `edit`, fingerprint-guarded over
   name/trigger/action/config/expiry): Undo restores the previous
   name/schedule/task without touching on/off, and refuses if a
   newer edit landed since. If the config holds a secret, no undo
   copy is kept (secrets are never journaled) and the result says
   so plainly instead of offering a broken Undo.
2. `run_automation_now(automation_id, idempotency_key?)` — run
   once, now; running does not turn it on or off. Ask-tier + chat
   gate + voice tap-only (it can spend). Exactly-once via the
   route's run-idempotency claim: a retry with the same key
   returns the original run's result, never a second spend;
   already-running releases the key; recorded failures return the
   plain reason, secret-scrubbed. Honest no-undo ("a run that has
   happened cannot be undone; its record is in the automation
   history").
3. `list_automation_runs(automation_id, limit?)` — run history
   newest first, owner-scoped, detail/diff secret-scrubbed,
   check-state never returned to the model. Allow-tier.
4. `list_extensions(kind?, query?, limit?)` — extensions status
   (tool/skill/provider/capability/mcp_server) with on/off state,
   filtered and capped, plain summary. Allow-tier, read-only.

Visible activity with **zero eager JS growth**: instead of
per-tool entries in the eager chat message view (first-load
headroom was 490 B), the activity label now falls back to plain
words from the tool name and the result card falls back to the
result's `summary` + `visible_action` Open target + server undo
descriptor — so these and future tools are visible, openable and
undo-labelled with no eager entry. Section comments trimmed to
offset; measured first-load **454,475 B gz** (base 454,510;
−35 B, budget 455,000 unchanged, headroom 525 B).

Full wiring, same as every tool batch: capability manifest,
permission matrix + approval list, chat gate, voice sensitive
set, agent-mode tool list, capability orchestration (phrases,
verb+noun routing, builtin names, explicit list, id companions),
result schemas, undo specs (journal-only restore for the edit,
honest none for the run), tool audit. Count pins rolled 90 → 94
(12 test files, candidates 98 → 102, audit counts 94/91,
chat-gated set).

## Tests

- `tests/test_p51_jarvis.py` (new, 4 tests): wiring/approval/
  voice/undo-descriptor/routing/eager-fallback pins; edit
  (never flips on/off, no-op/bad refusals, journaled undo,
  newer-edit conflict refusal, live edit stays on) + owner
  isolation; run-now exactly-once replay (one history row),
  history secret scrub + no check-state, owner isolation;
  extensions list/filter/bad-kind/no-match. **4 passed**.
- Neighbours (p50-jarvis, undo journal/coverage, permission
  matrix, result schemas, capability orchestration, voice,
  surface settings, extensions, first-load perf): **149 passed**.
- Automation/agent neighbours: 82 passed + 7 failed — 2 genuine
  count pins (audit counts, chat-gated set; fixed), 5 environment
  (real-embedding tests need `--cached-embeddings`). Re-run of
  the fixed pins + p3_34 with `--cached-embeddings`: **21
  passed**. No single green full run claimed. Isolated runner,
  scratch `/dev/shm/p51j`.
- Ruff: new test file clean; pre-existing findings in touched
  files unchanged.

## Honest leftovers

- Missing surfaces stay missing: security/browser-task tool,
  engineering pipeline, media studio chain, prompt templates,
  reference search. Extensions enable/disable by prompt not
  built (approval design owed). Next P1s from the audit:
  activity list/cancel/retry generally, export_artifact,
  research/ingest/notebook tools, email approve-to-send (needs
  the approval card to show recipient/subject/body before any
  send tool exists — email still never auto-sends, and there is
  still no send tool), memory correct/forget, chat
  create/rename/branch/delete by prompt.
- README/RESUME/CODEX heads untouched for the coordinator seam
  (README still says 90 tools until then). Counts 729/4/0
  unchanged (no SG row flipped).
- Landed in code only; owner laptop/phone retest pending, not
  claimed fixed for him.
