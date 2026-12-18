# FIX7-CUSTOMER — customer requirements, tested end-to-end as a customer

Owner order (2026-12-18 16:21 IST): find the customer requirements,
apply them in Sangam, test END-TO-END as a customer — everything
working according to the customer or it is broken; fix it. Phases
stopped, no new features beyond making requirements work, no push,
submission-grade. Base `bdca7191` (fix7 + UI/UX + submit).

## Customer checklist (where each requirement comes from)

Sources: `docs/planning/requirements/REQ-A…REQ-L` + README (Jarvis
vision, two-way telling, any-brain/no-money/weak-laptop, acceptance =
one prompt opens the surface, operates it, shows activity + result,
undoes it, proves approval where sensitive),
`FEATURE_TRACEABILITY.json` (733 rows: **729 Implemented / 4 Partially
implemented / 0 Not implemented**; the 4 Partials SG-0095, SG-0184,
SG-0189, SG-0676 stay Partial honestly), and the owner's orders
(Jarvis two-way, Thinking expands with real steps, real streaming,
UI/UX/a11y every screen desktop+mobile, submission first-open/demo,
never lose the typed prompt, email never auto-sends, AI automations
never auto-activate, approval on delete/publish/spend).

Sampled comprehensively as customer journeys J01–J34 (probe
`tests/e2e/probe_fix7_customer.py`, real backend + Chromium,
fresh+filled, desktop 1280 + mobile 390, no-model / mock-provider /
local Ollama `qwen2.5:0.5b` legs). A plain-words refusal counts as
PASS only where the requirement itself is honesty (no engine/key);
core no-AI work must actually work.

| Journey | Customer requirement | Result |
|---|---|---|
| J01 start | Opens healthy, one calm banner, no warning flood | PASS |
| J02 welcome→account→composer | Pure welcome (Namaste), create account, land in chat | PASS |
| J03 all 21 tabs desktop | Every surface opens clean, no overflow/raw errors | PASS |
| J04–J05 no-model chat | Plain words, no raw error, no page errors | PASS |
| J06 mobile 390 | Sign-in + key tabs, no overflow/errors | PASS |
| J07 api login | Account works after UI create | PASS |
| J08 no-AI doc/sheet/slides/code/diagram/html/chart | Create + export with no model (weak laptop) | PASS |
| J09 doc export docx/pdf | Real office bytes | PASS |
| J10 broken poster | Refused plainly, not 500 | PASS |
| J11 automation | Create paused, run-now plain result | PASS |
| J12 workflow | n8n-class builder object create + run | PASS |
| J13 calendar | Event create + list | PASS |
| J14 email honesty | No account, draft saves, send needs confirmation (never auto/fake-sent) | PASS |
| J15 search | Find my quick-note by its text | PASS after fix (below) |
| J16 briefing | Today briefing answers with no model | PASS |
| J17 telling | What-needs-me + collect (two-way floor) | PASS |
| J18 instant commands | Time / open surface / what-needs-me, no model | PASS |
| J19 voice honesty | Status honest, TTS plain refusal, no fake audio | PASS |
| J20 image honesty | No engine → plain refusal, not 500/fake | PASS |
| J21 media/video status | Honest configured/not-configured | PASS |
| J22 settings | Customize persists (theme) | PASS |
| J23 QR pairing LAN off | Safe default refuses plainly | PASS |
| J24 QR pairing lifecycle | Start→request→approve→claim; this VM has only virtual adapters, so the plain 409 "a phone cannot reach those addresses" is the honest answer here — full lifecycle owner-proved on his real phone 2026-12-16, not re-proved here | PASS (honest refusal; lifecycle not exercisable in VM) |
| J25 restart filled DB | Account + work intact | PASS |
| J26 streaming | Reply streams into UI | PASS |
| J27 Thinking | Chip expands with real steps | PASS |
| J28 agent from prompt | Note (instant floor, undo offered), sheet, slides, automation, open surface — visibly done | PASS after fix (below) |
| J29 agent leg errors | No page errors | PASS |
| J30 agent objects stored | Sheet + slides really in artifacts | PASS |
| J31 automation paused | AI-drafted automation never auto-on | PASS after fix |
| J32 undo | Journal lists, undo-last works | PASS |
| J33 telling + chat search | Telling answers; chat history searchable | PASS |
| J34 local mini model | qwen2.5:0.5b through Sangam stream, first + warm | PASS (slow here: first ~26 s total, warm ~26 s total under shared-CPU load — total generation time, not first-token; not claimed fast) |

Final probe run: **48/48 checks passed** (exit 0).
Regression pins `tests/test_fix7_customer.py` (3) + neighbours
`test_fix7_jarvis`, `test_p3_34_tool_selection_memories_routing`,
`test_p8_gap2_deferred` green isolated (`/dev/shm/f7e`,
`--cached-embeddings`, pytest after `--`).

## Defects found by the customer probe and FIXED

1. **Jarvis could not create an automation from a normal sentence**
   (J28/J31): per-turn tool narrowing (embedding rank, cap 5 of ~90)
   dropped `create_automation` for "Please create a daily
   automation…", so the assistant literally could not do the asked
   thing. Fix (`agent_runtime/tool_selection.py`): a tool whose
   every name token appears in the request is force-included in the
   selection. Pin: `test_exact_name_tool_never_narrowed_away`.
2. **Quick note silently saved empty** (J15): `POST /quick-notes`
   with the natural field `content` (the word the create_note tool
   uses) was silently dropped — only `body` was read — so the
   customer's text vanished and search found nothing. Fix
   (`api_routes/deferred_routes.py`): `content` accepted as alias
   for `body`. Pin: `test_quick_note_content_alias_not_silently_dropped`.

Probe-side corrections (not product defects, recorded honestly):
workflow node types are `trigger`/`text` (not `manual_trigger`);
agent directives need customer-realistic sentences (tool offering is
intent-narrowed) and a fresh chat per directive; J28's first run
false-passed on the prompt echo — the check now requires visible
completion; knowledge chat search only finds persisted (successful)
chats, so it is checked in the mock leg.

## Honest remaining

- The 4 Partials stay Partial: SG-0095 (by re-decision), SG-0184 +
  SG-0189 (live-provider runs), SG-0676 (live realtime voice).
  Wake word not shipped/faked. Voice/image/video generation need a
  real engine/key — plain refusals verified, generation not.
- QR pairing full lifecycle not exercisable in this VM (virtual
  adapters only); owner phone proof stands from 2026-12-16.
- Local mini model total reply time here was seconds-to-tens-of-
  seconds under load; warm first-token speed on the owner's laptop
  is his retest, not claimed here. Windows/laptop retest still owed
  after a push he instructs. No push made.
- 733 traceability rows were sampled by journey, not each re-run
  individually; journey coverage is the customer surface, not proof
  of every row.
