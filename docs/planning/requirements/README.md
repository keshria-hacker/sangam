# Sangam requirements programme — Jarvis vision (2026-12-17)

This folder is the durable requirements programme behind the next
phases. It does not replace `FEATURE_TRACEABILITY.json`
(733 SG requirements, **729 Implemented / 4 Partially / 0 Not
implemented** — the 4 Partials SG-0095, SG-0184, SG-0189, SG-0676
stay Partial honestly); it sits above it and says what "perfect"
means from the customer's side. Current delivery state (batch 126):
Phase 51 batches 1–126 merged at `16f541900` (4,078 commits; batches 1–125 merged at `5ae14d9fd`; batches 1–124 merged at `68c250f0c`; batches 1–123 merged at `55aff7c1b`; batches 1–122 merged at `73f413649`; batches 1–121 merged at `ea1e623db`; batches 1–120 merged at `4faeaf439`; batches 1–119 merged at `d797f086e`; batches 1–118 merged at `c5b8ae14f`; batches 1–117 merged at `d3df27855`; batches 1–116 merged at `0efc799ff`; batches 1–115 merged at `d0a0b1e8a`; batches 1–114 merged at `fd73398f0`; batches 1–113 merged at `31bcd7742`; batches 1–112 merged at `d0802e031`; batches 1–111 merged at `e97b911ed`; batches 1–110 merged at `96ac47f66`; batches 1–109 merged at `6193601a6`; batches 1–108 merged at `1a7f1dbab`; batches 1–107 at `d3372a47f`; batches 1–106 at `2224be789`; batches 1–105 at `f4a91e535`, batches 1–104 at `43819186e`, batches 1–103 at `44af66385`, batches 1–102 at `5d4e4e79c`, batches 1–101 at `80409d213`, batches 1–100 at `dca1e77e6`, batches 1–99 at `24bbb36f0`, batches 1–98 at `bec27168b`, batches 1–97 at `756aa264e`, batches 1–96 at `643df4018`, batches 1–95 at `94b454ebd`, batches 1–94 at `682ce6525`, batches 1–93 at `bf549b207`, batches 1–92 at `2375ee9b1`, batches 1–91 at `b1324c4f4`, batches 1–90 at `5d52a232d`, batches 1–89 at `393004369`, batches 1–88 at `ebcfc118a`, batches 1–87 at `ea9e06d54`, batches 1–86 at `281b83d12`, batches 1–85 at `37adf5bd9`, batches 1–84 at `fcf347155`, batches 1–83 at `51935757c`, batches 1–82 at `63fd6ed5e`, batches 1–81 at `9cde139c5`, batches 1–80 at `435923be9`, batches 1–79 at `b7c8160eb`, batches 1–78 at `650770afb`, batches 1–77 at `3c5d73002`, batches 1–76 at `c1747cf43`), ZIP delivered, owner testing until
2026-12-21 22:00 IST, then extra time offered — see [`../HANDOVER.md`](../HANDOVER.md) and
[`../CURRENT_STATE.md`](../CURRENT_STATE.md) (RESUME.md was retired in the
clean `development-one` tree; CURRENT_STATE is the live pointer);
this programme's requirement
text itself is unchanged by that delivery.

## The vision (owner, 2026-12-17 11:13–11:15 IST)

**Jarvis: he tells it everything, it does everything.** Sangam is
everything in one place — AI + non-AI, personal + non-personal,
image / video / audio / text / code / documents. One assistant
(voice + text, same brain, memory and tools) operates the whole
workspace visibly — one calm expandable Thinking/activity line
showing what it is actually doing, real streaming, never fake
reasoning — and asks approval on sensitive actions (delete /
publish / spend / send; email never auto-sends; AI-drafted
automations never auto-activate).

**Two-way telling, not one-way commands:** "Sangam also telling
us. I am also telling Sangam. Sangam also telling me." Spoken
replies, proactive telling (task done, reminder due, approval
waiting, failure, "this needs you") with importance/quiet-hours
rules so it never nags, and conversation continuity across voice,
text, days and surfaces ("that poster from yesterday" resolves;
an interrupted task resumes).

Any brain, his choice: frontier model when available, a very
mini local model when there is no money/no net, and full non-AI
use (documents, diagrams, posters, automations, everyday tools)
on a weak laptop with no model at all. If the user must know
which tab to open, the vision has failed — the tabs are the
workshop, the assistant is the one who works in it; tabs remain
for hands-on work.

## The documents (125 given links; REQ-A…REQ-L cover 116)

The owner has given **125 links/projects in total** — the complete
numbered record is [`../ALL_GIVEN_LINKS.md`](../ALL_GIVEN_LINKS.md)
(#1–#116 numbered links, #117–#122 UI-reference posts given
2026-12-19 adapted in fix round 46, #123 given 2026-12-27
adapted into Muse's builder method — credit A137, #124
defensive-only — A139, #125 legitimate browser mechanisms
only — A140). The REQ-A…REQ-L programme
below covers the first **116 links Abhishek has given**: the
105 projects in REQ-A plus 11 more verified 2026-12-17 — the 8
references in REQ-D…REQ-K below, with DeskDive's comparison
target (OpenAI Skydive, REQ-D) counted as the ninth, Open
Ultron (REQ-L) as the tenth, and the 2026-12-17 Diagram Design
reel as the eleventh **link** — a re-send of REQ-A #36 (already
adapted A16/A41/A127), recorded in REQ-L §8, so unique new
projects rise by one, not two, and no REQ-M was created. Each
was verified live from primary sources (repo/licence/vendor
pages, not the reel/post that carried it), extracted as
customer requirements at the same priority, and none is skipped
silently; upstream names/branding stay out of Sangam, credit is
recorded in each doc. Dated Phase 46 records elsewhere still
say 114 — that was true at Phase 46 close; 116 is the current
count from Phase 47 (REQ-L) onward.

Status counts in REQ-A…REQ-L are audit-date facts (Phase 45/46/47, as dated in each doc — e.g. REQ-C audited 65 tools / 1,329 routes at Phase 45); current landed status is the build order below (Phase 51: 94 tools / 1,352 routes / 30 feature tabs; dated (Phase 50: 90 tools / 1,352 routes / 1,352 routes / 37 surfaces / 180 settings, owner retest pending; Phase 44 pushed `805c5ee4`, Phase 45–51 local only). Do not read an audit-date Have/Partial/Missing count as today's state.

| Doc | What it covers | Counts |
| --- | --- | --- |
| [REQ-A-GIVEN-PROJECTS.md](REQ-A-GIVEN-PROJECTS.md) | Every project/link Abhishek gave, extracted as customer requirements, same priority (P1), none skipped silently | **105 projects / 183 requirements**; by project: have 18, partial 65, missing 13, flagged 7, not-required 2; 18 UNVERIFIED rows still owe upstream feature extraction |
| [REQ-B-BIG-APPS.md](REQ-B-BIG-APPS.md) | ChatGPT, Claude, Muse, Grok, Gemini, DeepSeek, Copilot, Codex benchmarked feature by feature, unbiased | **59 requirements** (P0: 11, P1: 32, P2: 16); mostly Partial; Missing: live social pulse (H3), desktop app (J1, gated by the owner), plus realtime voice / code-agent legs |
| [REQ-C-AGENTS-AUDIT.md](REQ-C-AGENTS-AUDIT.md) | AI-agent software categories + "agent does everything" audit of Sangam itself: can the assistant operate every surface from a prompt? | **29 surfaces audited: 6 Have / 17 Partial / 6 Missing**; 65 agent tools vs 1,329 API routes at audit (Phase 45; 86 tools at Phase 49, 90 tools / 1,352 routes at Phase 50, build order below) — mostly an exposure + visibility gap, not a missing-engine gap |
| [REQ-D-DESKDIVE.md](REQ-D-DESKDIVE.md) | DeskDive local computer-use + OpenAI Skydive comparison: live capture, MCP control, risky-click approval | **Verdict:** real project, headline claims mostly true but speed/platform framing qualified and every performance number author-measured on high-end Linux X11 (2-day-old v0.2.0) — adapt its safety mechanisms now, evaluate a native helper later, do not vendor/ship its binaries on this evidence (18 requirements) |
| [REQ-E-IDEOGRAM.md](REQ-E-IDEOGRAM.md) | Ideogram 4.6 Dev precise image editing (targeted edit, face identical) | **Verdict:** real model, real Apache-2.0 code repo, real licence — with three marketing caveats (gated weights, size/compute, licence terms) to read before adapting |
| [REQ-F-CLI-ANYTHING.md](REQ-F-CLI-ANYTHING.md) | CLI-Anything agent-native CLI patterns (make any software operable by an agent; Blender demo) | **Verdict:** real Apache-2.0 repo, real Blender demo — marketing caveats recorded; the agent-native surface pattern is directly Jarvis-core |
| [REQ-G-RUST-ANYTHING.md](REQ-G-RUST-ANYTHING.md) | rust-anything record/replay-verified porting (Record → Port → Check → Lift) | **Verdict:** real MIT repo, real technique — headline speed number needs its caveats; toolkit verification technique only, Sangam's Python/JS base is not reopened |
| [REQ-H-FFRAMES.md](REQ-H-FFRAMES.md) | FFrames prompt → preview → iterate motion graphics ("video vibe coding") | **Verdict:** real MIT repo, speed claim real but narrower than marketed (codec caveat recorded) — adapt the preview/iterate loop, not the headline |
| [REQ-I-SLEEPYTOKEN.md](REQ-I-SLEEPYTOKEN.md) | SleepyToken overnight/background agents, quota-aware handoff, morning report | **Verdict:** real MIT project and the overnight pattern is genuinely valuable, but "spends only unused quota / costs nothing / never pushes or spends" is conditional, not guaranteed — adapt the pattern inside Sangam's approval/budget caps, never its no-questions autonomy (20 requirements) |
| [REQ-J-VISUALIZE.md](REQ-J-VISUALIZE.md) | Visualize one-line prompt → interactive voice-guided 3D cutaway / tactile explainer | **Verdict:** real MIT project, strongest interactive-teaching pattern given so far, but "an explainer you can actually trust" is qualified, not proven — adapt the teaching studio, never present its checks as proof the science is right (20 requirements) |
| [REQ-K-UNSLOP.md](REQ-K-UNSLOP.md) | unslop-anything friction-first AI-slop detection/treatment for Sangam's design law + slop gate | **Verdict:** real MIT project directly on Sangam's design law, but the post's numbers are already stale (33 → 57 rules) and the value is the ordering — user friction first, looks second — a rule catalogue/workflow to mine, not a missing capability to import (18 requirements) |
| [REQ-L-OPEN-ULTRON.md](REQ-L-OPEN-ULTRON.md) | Open Ultron free local voice assistant (wake word, voice ID, spoken replies, PC pilot control) + Diagram Design re-send identification | **Verdict:** real Apache-2.0 project (19 days old, 62 commits, built on Stanford OpenJarvis — not PersonalJarvis), closest Jarvis picture yet, but "free / local / only listens to you / under 10 minutes" all qualified and safety documented-not-audited — adapt voice-floor + egress-honesty mechanisms, desktop pilot gated behind REQ-D safety design (20 requirements); second reel = Diagram Design re-send (REQ-A #36, 52→54 types), no new requirements, no REQ-M |

## Design pointers (in REQ-C)

- **HLD** — REQ-C §7: one Jarvis orchestrator (intent → plan →
  delegate, approval policy, budgets) over a **surface action
  registry** (every surface declares typed actions + undo +
  approval + open-target in one capability manifest that chat,
  voice, agent mode, MCP and workflow nodes all read), specialist
  agents, and deterministic no-AI tools; a visible execution
  layer (open surface → highlight → step cards → result card with
  Open/Undo/Approve → spoken + written telling); undo journal +
  run history + memory/continuity store.
- **LLD** — REQ-C §8: concrete proposed pieces (`open_surface`,
  `get_setting`/`set_setting`, `create_workflow`/`run_workflow`,
  `run_research`, `ingest_source`, media job tools, `what_needs_me`,
  `tell_user`, the `undo_journal` table, voice pipeline
  wake-word → VAD → STT → same orchestrator → streaming TTS with
  barge-in, continuity store, proactive `telling_events` queue).
- **Feasibility** — REQ-C §8, local/weak/no-money: typed surface
  actions, open/highlight, settings/model switch, workflow
  create/run, research/ingest tools, undo journal, proactive
  telling and local dictation/TTS are feasible now (backend routes
  already exist for most); a small local model (0.5–4B) as Jarvis
  brain is feasible with care (narrowed tool set, strict schemas,
  argument repair, deterministic pre-routing); frontier-quality
  realtime speech-to-speech, high-quality video/music generation
  and pixel computer-use with a tiny vision model are **not**
  honestly feasible locally — they degrade to queued/background
  work, smaller local engines, or an optional provider key, never
  faked, never blocking the rest.
- **Acceptance** — REQ-C §9: per surface, one scripted prompt must
  open the surface visibly, operate the core object, show activity
  + result card, undo it, and prove approval where sensitive —
  run with a frontier model, a mini local model, and no model.

## Build order — P0 gaps first

1. **Chat heart** (REQ-B A1–A3/B1, Phase 46 priority #1): real
   token streaming on every provider path, one expandable
   Thinking/activity panel showing actual work with a duration
   chip, no double animation, calm tight composer/layout. Landed
   in Phase 46 locally; **not claimed fixed for the owner until
   his laptop retest** after a push he instructs.
2. **Operate every surface from a prompt** (REQ-C §6/§10 P0):
   LANDED IN CODE Phase 47 (owner retest pending): `open_surface`
   + visible execution, workflow create/edit/run/test-node tools
   for the 46-node graph (worst gap #1 closed in code), settings
   + model switching operable, one capability manifest (86 tools
   after Phase 48, mode exclusions pinned; voice = full chat
   registry). LANDED IN CODE Phase 48 (owner retest pending):
   undo journal (real restore + soft-delete + file snapshots,
   list_undoable/undo_action) and agents delegable from
   chat/voice as a first-class flow (list_agents/
   delegate_to_agent/get_delegation/cancel_delegation).
   LANDED IN CODE Phase 49 (owner retest pending): undo coverage
   depth — calendar/automation/life/task/goal/project journal
   with conflict guards, user-click delete journaling, bell-panel
   undo list (37 surfaces in the capability manifest).
   LANDED IN CODE Phase 51 (owner retest pending): automation/extensions tools, UI44, office 502, stop-phases fix-and-perfect (local-model warm/TTFT, compact More menu, stale failure link). LANDED IN CODE Phase 50 (owner retest pending): night-queue
   management + telling-preferences tools
   (list_night_queue/cancel_night_item/get+set_telling_preferences,
   86 → 90 tools, journaled undo, approval/voice tiers). Media/
   research/browser/skills operate-tools and continuity remain open.
3. **Voice = Jarvis** (REQ-C-V1/V4, SG-0676, REQ-L-01…03/05/08):
   LANDED IN CODE Phase 47 (owner retest pending): voice tools
   equal text tools (voice conversation = same chat pipeline/
   registry/approval; `/voice/ask` is a labelled 2-tool utility),
   dictation anywhere, captions, barge-in, spoken approval with
   sensitive actions tap-only. LANDED IN CODE Phase 48 (owner
   retest pending): instant no-model commands and the per-mode
   egress table (REQ-L-07) from live config. Wake word:
   feasibility verdict Phase 48, detector lab-proven Phase 49
   (sherpa-onnx in scratch, nothing bundled) — product wake word
   honestly NOT shipped (disabled setting + push-to-talk, never
   faked; capture architecture, human measurement and the owner's
   always-on-mic decision still gate it). Still open: offline
   wake word, speaker-check convenience gate, verified
   fully-offline voice mode, live speech-to-speech (SG-0676
   stays Partial) when an engine exists.
4. **Proactive telling engine** (REQ-C-V5): LANDED IN CODE
   Phase 47 (owner retest pending) — one queue deciding what is
   worth telling him now (importance, quiet hours, per-source
   toggles, dedupe, ack, one re-tell), spoken + shown, digest on
   next open, `what_needs_me` tool — the two-way half of the
   vision. LANDED IN CODE Phase 48 (owner retest pending):
   night queue + morning report (explicit caps, exactly-once,
   quiet-hours hold; nothing auto-activates/publishes/sends).
   LANDED IN CODE Phase 49 (owner retest pending): night idea
   mining (suggestion-only, no model/spend/write, redacted,
   no-repeat) + Night work surface (queue/caps/morning report/
   cancel). LANDED IN CODE Phase 50 (owner retest pending):
   telling preferences by prompt (quiet hours/sources/speak-urgent/
   on-off, same validator as Settings) + night-queue list/cancel
   by prompt. Still open: richer collectors/continuity, a real
   overnight run on the owner's laptop.
5. Then P1 (media job tools, research/ingest/notebook tools,
   browser task tool, skills/MCP operate tools, activity/export/
   prompts/reference tools, persistent specialists, continuity)
   and P2 (desktop computer use — REQ-D + REQ-L-13/14, safety
   design P0 now, implementation gated after internal surfaces
   + desktop app — external coding CLIs side by
   side, marketplace installs, phone reach beyond paired mobile).
   Desktop app (REQ-B J1) stays gated: recorded end-state, its own
   window/environment, never browser, packaging off until the
   owner says perfect. Flagged decisions (voice cloning, FaceSwap,
   own-app analytics, OS tweaking, telephony) stay the owner's.
   All-Indian-languages expansion stays held.

Honesty rules carried from these docs: adapting a mechanism
is not having the whole project (REQ-A partial is the default);
"have" means the tool path exists in code, not that it is proven
live — live-provider legs (SG-0184/SG-0189), realtime voice
(SG-0676) and the owner's laptop/phone retests are the real
proof. Nothing here authorises a push or packaging.
