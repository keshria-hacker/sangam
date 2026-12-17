# P50-JARVIS — Jarvis depth: night queue + telling preferences (2026-12-17)

Base `5949e1fd` (Phase 49 complete), branch `p50-jarvis`. Owner
vision: tell Sangam anything, it does everything anywhere inside,
two-way telling; no bias/lies. Gates held: no push, no packaging,
flagged items untouched, language held, no keys asked/recorded, no
reference branding (nothing adapted from a reference this batch —
existing Sangam services only).

## Honest re-audit (86 tools / 37 manifest surfaces / 30 tabs)

Read first: RESUME head + Phase 49 section, requirements README +
REQ-C. Several example gaps in the batch brief were **already
closed** and were not re-done: navigation/open-tab
(`open_surface` + deterministic open routing, P47), settings
read/change with approval on sensitive keys (`get_setting`/
`set_setting`/`switch_model`, P47), undo from chat
(`list_undoable`/`undo_action` + journal, P48/P49), queue + morning
report for night work (P48/P49), `what_needs_me` digest (P47).

Per-surface verdicts at base (Have = operate core object from a
prompt, visibly, approval where sensitive, undo or honest no-undo;
from `capability_manifest.TOOL_SURFACE`, 86 tools):

| Surface | Tools | Verdict | Gap |
|---|---|---|---|
| chat | search_chats | Partial | cannot create/rename/branch/delete a chat by prompt |
| home | tasks/goals/life x7 | Have | home layout/customise not operable |
| work/create/library (destinations) | — | Have (open) | destinations open visibly; sections below carry the tools |
| knowledge | memory recall/save | Partial | no correct/forget memory by prompt |
| settings | get/set setting, budget | Have | allowlist only by design; secrets/prompts/language refused |
| work.agents | list/delegate/diary | Have | create/edit agent, compare run not tools |
| work.code | files/bash/git x11 | Have | shell/code/commit honestly no-undo |
| work.workflows | graph x7 | Have | — |
| work.activity | delegation get/cancel | Partial | no list/inspect/cancel/retry of runs & jobs generally |
| work.artifacts | list/get/delete/publish | Have | export/download by prompt missing |
| work.security | — | **Missing** | browser/security agent not a tool |
| work.engineering | — | **Missing** | pipeline stages not tools (spec artifact only) |
| work.calendar | CRUD x4 | Have | feed import/subscribe not a tool |
| work.email | list/read/draft | Partial | no approve-to-send tool (never auto-send stands), no triage actions |
| work.automations | create/list/enable/delete | Partial | edit + run-now + run history not tools |
| work.night | queue/report | **Partial → closed here** | could queue and read the report, but not list or cancel tonight's queue |
| work.devqa | eval list/create | Partial | run evals/checks not tools |
| create.documents | artifact/note x6 | Have | export PDF/Word/Excel by prompt missing |
| create.diagrams/design/poster | — (via create_artifact types) | Partial | operate via artifact tools mapped to Documents; no dedicated diagram/design/poster tool, no export |
| create.image | generate/edit_photo | Partial | vary/upscale/inpaint not tools; generate absent in agent mode (pinned exclusion) |
| create.voice | speak_text | Partial | transcribe tool missing; live speech-to-speech SG-0676 Partial |
| create.media | render_motion_scene | Partial | video/music generation jobs not tools |
| create.studio | — | **Missing** | multi-step media chain not a tool |
| create.data | charts x2 | Partial | Data workbench session not operable |
| knowledge.files | search/extract | Partial | ingest/crawl/sync/reindex not tools |
| knowledge.research | web_search | Partial | deep-research job start/check not tools |
| knowledge.projects | list/create | Partial | add file/chat/instruction, update/delete not tools |
| settings.models | switch/list status | Partial | load/unload/download local model not tools (download = spend, approval design needed) |
| library.skills | — (list via list_agents_skills) | Partial | run/install/pin/create skill not tools |
| library.mcp | list_connectors_status | Partial | connect/test/enable/disable not tools |
| library.extensions | — | **Missing** | not even status by prompt |
| library.templates | — | **Missing** | prompt templates not listable/usable/creatable by prompt |
| library.reference | — | **Missing** | reference catalogue not searchable by prompt |
| core (telling) | what_needs_me, undo x2, open/list actions | **Partial → closed here** | digest existed; telling preferences (quiet hours/sources/speak-urgent/on-off) not readable/changeable by prompt |

Counts at base: of 29 feature sections, Have 9 / Partial 14 /
Missing 6 (security, engineering, studio, extensions, templates,
reference) — better than REQ-C's Phase 45 audit (6/17/6) because
P47–P49 landed, still honestly not "everything".

## What landed (86 → 90 tools)

Highest-value closable gaps with existing backends, no new routes,
no new tables:

1. `list_night_queue(night_date?, status?, limit?)` — read tonight's
   queue with caps/status, plain summary, visible action opens
   Night work. Allow-tier.
2. `cancel_night_item(item_id? | title?)` — cancel queued night
   work by id or unique (partial) title; ambiguous/unknown/running/
   finished refuse in plain words and change nothing; idempotent
   re-cancel. Ask-tier in the agent loop, deliberately **not**
   chat-gated (stopping queued spend never waits —
   `cancel_delegation` precedent) and voice-approvable. Journaled:
   Undo re-queues it while its start time is still ahead; past
   start refuses plainly instead of running it straight away.
3. `get_telling_preferences()` — telling rules read back in plain
   words (on/off, quiet hours + timezone, per-source switches,
   speak-urgent). Allow-tier.
4. `set_telling_preferences(enabled?, quiet_start?, quiet_end?,
   timezone?, speak_urgent?, sources?)` — partial change merged
   onto current prefs, validated by the same `telling.validate_prefs`
   as the settings route; bad shapes refuse and change nothing;
   no-op journals nothing. Ask-tier + **chat approval gate** +
   voice tap-only (silencing Sangam or letting it speak urgent
   things is the user's tap). Journaled: Undo restores the previous
   rules (`telling_restore`, re-validated on restore).

Undo journal gains two inverse kinds (`telling_restore`,
`night_requeue`), both owner-scoped, exactly-once, conflict-guarded.
Full wiring, same as every tool batch: capability manifest,
permission matrix + approval list, chat gate, voice sensitive set,
agent-mode tool list, capability orchestration (phrases, builtin
names, explicit list, id companions), result schemas, undo specs
(journal-only restore), tool audit, frontend activity labels +
result cards (Open → Night work), deterministic routing phrases so
a weak local model lands on them ("what is queued tonight",
"cancel tonight's…", "don't tell me after…"). Count pins rolled
86 → 90 (11 test files + candidates 94 → 98 + chat-gated set).

## Tests

- `tests/test_p50_jarvis.py` (new, 4 tests): wiring/approval/voice/
  undo-descriptor/routing pins; night list/filter/cancel-by-title/
  idempotent/undo-requeue + owner isolation (other account sees
  empty queue, cannot cancel by id); running-cancel and
  past-start-undo refusals; telling get/partial-set/no-op/bad-shape
  refusals/undo-restore/quiet-off + owner isolation; no-owner
  refusals throughout.
- New tests: **4 passed**. Neighbours: night/telling/surface/voice/
  permission-matrix/result-schemas/undo-journal/capability
  **119 passed**; p9/p10/p16/p17/delegate/p3_34 batch 72 passed +
  7 failed — 1 genuine (chat-gated set pin, fixed), 6 environment
  (real-embedding/memory tests need `--cached-embeddings`; without
  it external connections are disabled in the fixture). Re-run of
  the fixed pin + p3_34 + p16 memory test + new tests with
  `--cached-embeddings`: **25 passed**; docs-drift + workflow +
  layering pins **57 passed**. No single green full run
  claimed. Isolated runner, scratch `/dev/shm/p50j`.
- Ruff: new test file clean after import fix; pre-existing findings
  in touched files unchanged (not this batch's to churn).

## Honest leftovers

- Missing surfaces above stay missing: security/browser-task tool,
  engineering pipeline, media studio chain, extensions, prompt
  templates, reference search. Next-highest P1s from the audit:
  activity list/cancel/retry, export_artifact, research/ingest/
  notebook tools, email approve-to-send, automation edit/run-now.
- Night caps themselves (`night` prefs: enabled, per-item/per-night
  budget ceilings) are still settings-surface only — raising a
  spend cap by prompt needs its own approval design; not smuggled
  into this batch.
- Landed in code only; owner laptop/phone retest pending, not
  claimed fixed for him. Counts 729/4/0 unchanged (no SG row
  flipped). RESUME/CODEX heads untouched for the coordinator.
