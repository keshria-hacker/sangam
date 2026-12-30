# REQ-C — AI Agent Software + "Agent Does Everything" Audit

**Date:** 2026-12-17 · **Repo audited:** `~/workspace/sangam`, branch `integration/full-program`, HEAD `4d7f0444` (Phase 45 complete, local only)
**Scope:** (1) categories of AI-agent software as requirements, key claims web-verified; (2) audit of every Sangam tab/surface/tool — can the AI open it, operate it, and create in it from a prompt, visibly, with undo/approval?
**Method:** code inspection of the feature registry (`mainfiles/frontend/js/features/tabs/features.js`, 29 sections), the tool registry (`mainfiles/backend/tools/{builtin,feature_tools,calculator,charts}.py`, 65 tools), permission/undo/chat-approval code, and the chat tool-card UI. No repo files were edited. Counts below were computed from the tree, not copied from docs.

> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.
>
> **Re-audited 2026-12-22 (B104, base `44af66385`):** agent surfaces rechecked against the live registry/manifest (probe `/dev/shm/s104a`): **94 tools / 82 chat-agent / 14 code-agent / 37 surfaces**; counts 729/4/0 unchanged. The 29 §4 surfaces recount, same §3 criteria, **have 8, partial 17, missing 4**. Have: Code, Workflows (create/update/run/test/enable/delete graph tools now exist), Saved outputs, Calendar, Automations (update/run-now/run-history now exist), Documents, Diagrams, Poster. Partial: Agents (list+delegate, no create/run team), Activity (delegation get/cancel only, no run list), Engineering (spec artifact, no pipeline), Email (no send tool — standing rule), Quality & checks (list/create eval, no run), Image (generate still chat-only, absent in agent mode), Voice (conversation = chat pipeline; live speech-to-speech SG-0676 and wake word still not shipped), Design, Video & audio (motion only), Data, Files, Research (no deep-research job tool), Projects, Models (switch/list, no load/download), Skills (list only), Tool servers (status only), Extensions (list only — was Missing). Missing, honestly: Security (browser agent still not a tool), Multi-step media, Prompts, Reference — no operate tool exists for these four and none is claimed. `open_surface` + manifest + settings/model tools + `what_needs_me` + undo journal + delegation are landed since the audit below, so §2.3/§6 items 1, 3, 5, 6 are largely closed in code; voice (§6.2), media jobs, research/ingest, browser-as-tool and export-by-prompt remain open. B104 defect fixed: manifest `surface_actions()` returned [] for Diagrams/Design/Poster/Engineering/Skills (artifact tools filed under Documents), so compound "open poster tab and create…" offered no create tool; secondary actions now recorded, tool-less surfaces stay []. Owner Windows retest is the real proof; the dated audit below is kept as history, not rewritten.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** Phase 50 re-audit: Have 9 / Partial 14 / Missing 6 of 29 sections; landed in code since Phase 49: list_night_queue/cancel_night_item/get+set_telling_preferences (86 → 90 tools, journaled undo, approval/voice tiers). Media/research/browser/skills operate-tools and continuity remain open. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** The 65 tools / 29 feature sections / 6 Have-17 Partial-6 Missing audit below is Phase 45-dated. Landed in code since: open_surface + capability manifest + workflow/settings/model tools + telling + voice = chat (Phase 47), undo journal + delegation + night queue (Phase 48), undo coverage depth + night mining/Night work (Phase 49). Media/research/browser/skills operate-tools and continuity remain open in the build order. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

---

## 0. Core vision (owner, 2026-12-17 11:13–11:14 IST) — P0, governs this whole document

> **Tony Stark / Jarvis.** He tells it everything; it does everything. Sangam is everything in one place — AI + non-AI tools, personal + non-personal, image / video / audio / everything. One personal assistant you talk to (voice + text) that operates the whole workspace, does the work itself visibly, and asks approval on sensitive actions.

> **Two-way, not one-way commands:** *"Sangam also telling us. I am also telling Sangam. Sangam also telling me."* Spoken replies, proactive telling (task done, reminders, important things, what needs him), and conversation continuity — a real conversation.

Consequences for requirements (each is P0 unless marked):

| ID | Requirement | Status today |
|---|---|---|
| REQ-C-V1 | One assistant, voice + text, same brain/memory/tools in both; switching mid-task loses nothing | **Partial** — text chat has 65 tools; voice-ask path is limited to `web_search` + `calculate_arithmetic` only (`api_routes/voice_routes.py: _VOICE_ASK_TOOLS`). Voice cannot operate the workspace. |
| REQ-C-V2 | Assistant operates **every** surface itself from a prompt (open, create, edit, run, export), visibly | **Partial** — 6/29 surfaces Have, 17 Partial, 6 Missing (§4). It also cannot open/focus a surface itself (§3.3). |
| REQ-C-V3 | Sensitive actions (delete / publish / spend / send / activate) wait for his approval; ordinary work runs live and visibly | **Have in chat** for 10 gated tools; broader ask-tier in agent loop (§3.4). Email send does not exist as a tool at all. |
| REQ-C-V4 | **Spoken replies** — Sangam talks back, not only text; interruptible (barge-in) | **Partial** — TTS exists (`speak_text` tool, `/voice/tts`, browser `speechSynthesis` fallback in `features/voice/controller.js`), but replies are not spoken by default as a conversation, and there is no live speech-to-speech session (SG-0676 Partial, needs a live real-time voice engine). |
| REQ-C-V5 | **Proactive telling** — task done, reminder due, important change, "this needs you" (approval waiting, failure, deadline), spoken + shown, with quiet-hours / importance rules so it never nags | **Partial** — pieces exist: notifications UI, approval strip, deterministic briefings delivered as chat (`automations.py` briefing action, no model call), calendar reminders, run/activity surfaces. Missing: one proactive "telling" engine that decides what is worth interrupting him for, speaks it, and tracks whether he acknowledged it. |
| REQ-C-V6 | **Conversation continuity** — it remembers what was said/done across voice, text, days, and surfaces; "that file", "the poster from yesterday" resolve; it can resume an interrupted task | **Partial** — memory recall/save, chat search, project context exist as tools; no single continuity layer binding voice session + chat + surface state + in-flight jobs into one resumable conversation. |
| REQ-C-V7 | Personal + non-personal in one place: life (calendar, email, tasks, money, health notes) and work (code, documents, design, automation, research) under the same assistant | **Partial** — surfaces exist; agent reach into them is uneven (§4). |
| REQ-C-V8 | Non-AI tools are first-class: with no model / no money / weak laptop, document, diagram, poster, automation, everyday tools still fully work by hand, and the assistant degrades honestly | **Have/Partial** — many no-AI makers exist; local-model tool-calling reliability is the weak leg (§7). |

**Reference priority (owner instruction):** PersonalJarvis / Dodaios features carry the **same priority** as the core vision. Web check (2026-12-17): Dodaios is the renamed Personal Jarvis ("Formerly Personal Jarvis", PyPI `personal-jarvis` 4.1.1 / `dodaios`) — one desktop agent-OS: wake-word voice + dictation into any app, computer use (clicks/types/reads screen, desktop + browser), several coding-agent CLIs side by side in live panes, persistent specialist agents with own chat/tools/schedule/memory, local memory wiki it reads/writes/cites, plugin/MCP/skill marketplace, docs/decks/sheets made from a sentence, phone/Telegram reach, local/no-account, any model incl. Ollama. Sources: https://pypi.org/project/dodaios/7.0.1/ and https://pypi.org/project/personal-jarvis/3.0.0/ (vendor claims, not independently verified).
**Repo-history note:** Sangam previously surveyed Dodaios (adapted: independent run verification + self-build rule, A74) and recorded PersonalJarvis as REJECT for stabilisation-sized builder use (`CODEX_PROGRESS.md`). **That rejection is superseded by the owner's 2026-12-17 vision**: its feature set (wake word, dictation anywhere, computer use, lead-agent delegation, persistent agents, memory wiki, marketplace) is now a P0/P1 requirement source — adapt mechanisms, keep other projects' names/branding out of Sangam, credit as before.

---

## 1. Categories of AI-agent software — features as requirements

Key external claims were web-checked 2026-12-17; several results are secondary summaries of official docs (noted), so treat version-specific details as indicative, not contractual.

### 1.1 Coding agents (Claude Code / Codex / Cursor-class)
Requirements: repo map + search; read/edit/write with diffs; shell + tests; plan mode (read-only); permission modes (ask / accept-edits / auto / bypass with hard deny rules winning); subagents with own context + least-privilege tool lists; hooks (deterministic pre/post-tool enforcement, not prompt advice); project instructions file; MCP tools; worktree isolation for parallel workers; resume/checkpoint; independent verification of the diff (deleted tests, silenced lint, weakened gates).
Web-verified pattern: subagents = delegation with narrower tools + fresh context; hooks = deterministic enforcement at lifecycle points (PreToolUse can block); permission evaluation deny → ask → allow. Source (secondary, checked against official docs per author): https://goldenroz.com/blog/claude-code-hooks/
**Sangam:** largely Have — code agent (14 tools), plan mode (7 read-only), permission modes, crew in git worktrees (sequential workers, budget-gated), run verification, self-build rule. Gaps: file writes/edits have **no undo** (`tools/undo.py`: write/edit/run_bash/execute_code/git_commit = "none"); parallel crew fan-out not yet; external coding CLIs side-by-side (Dodaios pattern) not present.

### 1.2 Computer-use / browser agents
Requirements: screenshot → action loop (click/type/scroll/key/drag/wait), isolated browser/VM profile (never the user's daily profile), accessibility-tree addressing as a cheaper/faster alternative to pixels, secret typing without recording values, human approval for submit/purchase/message, trace with screenshots, stop/takeover at any moment.
Web-verified: OpenAI computer-use is a screenshot/action loop executed by the host's driver in a sandboxed environment, with safety checks pausing for a human on risky actions. Source (mirror of official guide): https://developer-openai-com.sitemirror.store/api/docs/guides/tools-computer-use/
**Sangam:** Partial — `browser_agent.py` exists (automation + security-test modes, allowlisted own sites + public research pages, Playwright driver, a11y "ultrafast" mode, secret redaction, submit purposes gated) **but it is not an agent tool**: the chat/Jarvis assistant cannot invoke it from a prompt, and there is no desktop (OS-level) computer use at all. This is a headline Jarvis gap.

### 1.3 Workflow automation (n8n-class)
Requirements: visual canvas; triggers (manual/schedule/webhook/email/calendar/file/chat/form); nodes for data transform, HTTP, code, condition/switch/loop/merge, wait, human-input; credentials vault; execution history with per-node input/output, replay, partial re-run from a step, error workflow/dead-letter; sub-workflows as reusable tools; AI-agent node (model + memory + tools, max-iterations cap, human review before risky tools); describe-it AI drafting that produces a **draft, never auto-activated**; versioning; import/export.
Web-verified: n8n's AI Agent node is a tools-agent (chat model + optional memory sub-node + tool sub-nodes incl. sub-workflows/HTTP/MCP), default max iterations 10, human-in-the-loop review pauses a gated tool for approve/deny. Source (secondary, checked against n8n docs): https://octacer.com/playbooks/n8n-ai-agent-tools-memory-guardrails
**Sangam:** engine is strong — 46 node types (`workflows.py NODE_TYPES`), 8 trigger kinds, checkpoints, partial re-run planning, idempotency, human-input node, AI-assist draft/edit/explain/debug **inside the Workflows UI**. Gap: the chat assistant cannot create/edit/run a workflow graph from a prompt (§4, worst gap #1); `create_automation` only makes a simple scheduled chat/agent/briefing draft.

### 1.4 Research agents
Requirements: plan → search → open/read sources → extract → cross-check conflicts → cited report; source credibility/recency ranking; claim-level citations; background long runs with progress + cancel; files/PDFs/images as sources; follow-up questions; export.
Web-verified: deep-research agents run multi-step browsing + analysis, take minutes, run in background, and return reports with inline citations and a visible step/source trail. Source: https://cdn.openai.com/API/docs/deep_research_blog.pdf
**Sangam:** Partial — deep-research backend exists (query planning, credibility, conflict detection, evidence assessment, uncited-claim guard) and a Research surface, but **no agent tool to start/check a research job from chat**; chat has only `web_search` + `extract_web_page`.

### 1.5 Voice agents
Requirements: wake word (custom phrase, on-device), live speech-to-speech with turn-taking + barge-in, dictation into any field/app, spoken replies, same tools as text, approval by voice for sensitive actions, offline STT/TTS option, phone reach (paired mobile first; telephony optional/flagged).
Web-verified: realtime voice = one duplex session; VAD interruption cancels the in-flight reply; function tools run mid-conversation, with approval-required tools pausing the session. Source (secondary): https://www.neurals.ca/tech/openai/realtime-api/
**Sangam:** Partial/Weak — TTS + STT playground, `speak_text`, browser speech fallback; voice-ask tools limited to 2; no wake word, no dictation-anywhere, no live speech-to-speech (SG-0676). For a Jarvis vision this is P0.

### 1.6 Image / video / audio / design tools
Requirements: generate + edit (inpaint/vary/upscale/overlay) for image; text/image-to-video, music, voice-over, transcription, subtitles for media; design generation with live preview + critique/refine loop + export (PNG/SVG/PDF); poster/canvas by hand with no AI; multi-step media pipelines with per-step approval; gallery with provenance (prompt/model/cost), delete/undo.
**Sangam:** Partial — `generate_image` (normal chat only, see §3.2), `edit_photo` (local finishing, original kept, undo deletes copy), `render_motion_scene`, poster/design/diagram artifacts, media-gen backend for video/music jobs — but no agent tools for video/music generation, transcription, image vary/upscale/inpaint, design critique loop, or the multi-step studio.

### 1.7 Local model runners
Requirements: detect/connect Ollama, LM Studio, llama.cpp, vLLM, Jan, GPT4All, KoboldCpp, LocalAI, MLX etc.; hardware-fit honesty (RAM/VRAM, CPU-offload notice, never invent sizes); fit-checked model download with resume + checksum, never silent; capability detection per model (tools? vision? context?); structured-output / tool-call fallback for models without native tool calling; Auto routing with plain fallback announcement when a provider is dead.
Web-verified: local tool calling only works on tool-capable models; small models are shaky tool-pickers — keep the offered tool set small, schemas strict, validate/repair arguments before executing, never hand raw local-model output to a destructive operation. Source: https://wiki.thelabsource.com/wiki/Tool_Calling_%26_Structured_Outputs_with_Local_Models
**Sangam:** Have/Partial — `local_engines.py` detection for ~10 engines, fit marks, GGUF download checks, structured fallback (`tools/structured_fallback.py`), argument repair, capability-based tool filtering. Gap: no agent tool to switch/load/download a model from a prompt (read-only status only) — deliberate for downloads/spend, but "switch to the local model" should be a Jarvis action with approval.

### 1.8 RAG / knowledge
Requirements: ingest files/folders/web/crawl with approval; chunk/embed/index locally; hybrid search with citations to exact source; notebooks (sources + notes + transforms); knowledge graph; memory (episodic + preferences + learnings) the user can read/correct/forget; watched-folder sync; owner-scoping.
**Sangam:** Have/Partial — knowledge search, memory recall/save, notebooks, graph, crawl, watched folders exist as surfaces; agent tools cover search/recall/save only — cannot ingest, crawl, sync, create notebook/source/transform, or correct/forget memory from a prompt.

### 1.9 Multi-agent / orchestration
Requirements: lead agent plans + delegates; specialist agents (own instructions/tools/model/memory/schedule, persistent); subagents with isolated context + least privilege; supervisor or handoff patterns; durable state/checkpoints so a paused run resumes after restart; human-in-the-loop interrupts; budgets (tokens/time/money) enforced before spawning more workers; attributed results + independent verification before reporting "done".
Web-verified: graph orchestration with checkpointed state, interrupt-before-tool approval, supervisor/handoff multi-agent patterns. Source (secondary): https://www.datasops.com/blog/langgraph-agent-workflows
**Sangam:** Partial — agents/teams/crew/compare surfaces, durable tasks, budgets, approval channel; but chat assistant cannot create/run/delegate to an agent or team from a prompt (`list_agents_skills` is read-only), crew workers are sequential and code-only, and there are no persistent specialist agents with own memory/schedule reachable by voice/chat.

### 1.10 Cross-cutting (every category)
MCP both ways (client: connect tool servers; server: expose Sangam) — web-verified primitives: tools (model-controlled), resources (app-controlled), prompts (user-controlled), elicitation (ask the user mid-task). Source (secondary): https://9to5ai.tech/mcp-resources-vs-tools-vs-prompts
Plus: skills (packaged procedures), connectors with credential vault, evals, observability (run history, cost, latency), security (allow/ask/deny, sandbox, SSRF/secret guards), accessibility, i18n, mobile pairing, backup/export of everything.

---

## 2. What Sangam has today (computed from the tree)

- **29 feature sections** in the registry: Work 11, Create 9, Knowledge 3, Settings 1 (Models), Library 5. Plus 5 top-level destinations (Overview, Work, Create, Knowledge, Library), pinned Chat, Settings (12 categories, 33 custom sections, 175 settings), Knowledge 12 sections, Create 10 sub-views — i.e. the 29 are not the whole surface area (§5).
- **65 registered agent tools** = 25 builtin + 37 feature + calculator + 2 chart tools. Permission matrix: **31 allow (read-only/pure) / 34 ask**. Undo specs cover 32 mutating tools: **11 delete-undo, 5 restore-note, 16 honestly "can't undo"**.
- **46 workflow node types**, 8 trigger kinds. **1,329 API endpoint rows / 111 route modules** — the backend can do far more than the 65 tools expose. The Jarvis gap is mostly an **exposure + visibility** gap, not a missing-engine gap.

### 2.1 Tool inventory (65), grouped
- **Code/files:** `read_file, list_files, write_file, edit_file, run_bash, execute_code, code_map, git_status, git_diff, git_log, git_commit`
- **Web/research:** `web_search, extract_web_page`
- **Create:** `create_artifact, get_artifact, update_artifact, delete_artifact, list_artifacts, publish_artifact, create_note, update_note, delete_note, list_notes, generate_image, edit_photo, render_motion_scene, speak_text, create_bar_chart, create_line_chart`
- **Life/work:** `calendar_list/create/update/delete_event, email_list_messages, email_read_message, email_create_draft, create_task, update_task_status, create_goal, list_goals_tasks, add_life_entry, list_life_entries, delete_life_entry, create_project, list_projects`
- **Automation/memory/knowledge:** `create_automation, list_automations, set_automation_enabled, delete_automation, memory_recall, memory_save, knowledge_search, search_chats`
- **Status/eval:** `budget_status, list_models_status, list_connectors_status, list_agents_skills, list_eval_tasks, create_eval_task`
- **Agent meta:** `ask_user, wait_timer, diary_write, run_programmatic_tools, calculate_arithmetic, everyday_tool`
Artifact types creatable by tool: doc, diagram, chart, code, html, design, react, spec, figure, sheet, slides, poster (validated, versioned).

### 2.2 Two different tool sets — inconsistency (defect-class)
Normal chat (provider path) offers capability-filtered tools from all 65 enabled; **agent-mode** (`CHAT_AGENT_TOOLS`, 53) excludes `generate_image`, `write_file/edit_file/run_bash`, git tools, charts, calculator, `run_programmatic_tools`; **code agent** offers 14. So "make me an image" works in one mode and is impossible in another, with no plain explanation. Jarvis requirement: one capability manifest; mode narrows by risk/context, never silently removes a whole surface.

### 2.3 The assistant cannot open a surface itself
There is **no navigation/open tool**. After a tool result, the chat card shows an **Open** button the *user* clicks (`message_view.js renderToolResultCard`); slash commands/palette open sections only on direct user action. So "Sangam, open my poster and change the title" cannot be done as one visible act — it edits blind (backend) and the user navigates. Also two card targets are wrong-ish: automation results open `work.agents` (not Automations/Workflows), notes open Documents. Jarvis needs `open_surface(surface, item_id?, focus?)` + live highlight of what changed.

### 2.4 Approval + undo + visibility (what's good, what's not)
Good: plain-language activity lines with elapsed time, result cards with Open/Undo or an honest "Can't undo — reason", delete/publish/spend gated in chat (10 tools: calendar delete, publish, speak, image, motion, 4 deletes, automation on/off), stored allow/deny choices, automation drafts never auto-activate, email has no send tool, argument repair + dedupe for weaker models, read-only retry.
Gaps: ordinary creates/updates run without approval in chat (by design — visible + undo) but several have **no real undo** (image/video/speech/draft/eval/diary = delete-it-yourself notes; file writes/shell/code/commit = none); "restore" undo is a note, not a button (artifact/note/calendar/task/automation previous state is kept but not one-click restored from the card); no approval preview diff for artifact updates; approval timeout silently denies after 120s default with no proactive re-telling (violates REQ-C-V5).

---

## 3. Audit criteria
**Have** = from a chat/voice prompt the assistant can create/operate the surface's core object, visibly (activity + result card), with approval where sensitive and undo or honest no-undo. **Partial** = some read/create, or AI help only inside the surface, or missing operate/edit/run/export/open-in-place. **Missing** = no agent tool for the core job (list/status at most). "Open" is Partial everywhere per §2.3 — the column shows the user-click Open target where one exists.

## 4. Matrix — 29 feature sections

| # | Surface | Verdict | Agent can (tool) | Cannot / gap |
|---|---|---|---|---|
| 1 | Work · Agents | **Partial** | list agents/skills | create/run/delegate agent or team, compare models, schedule agent |
| 2 | Work · Code | **Have** | read/write/edit/bash/git, plan mode, approvals | no undo for writes/shell/commit; not in chat-agent tool set |
| 3 | Work · Workflows | **Partial** | list workflows; AI draft/edit/explain/debug *inside UI* (unsaved draft) | **create/save/edit/run workflow graph from prompt**; only simple automation draft |
| 4 | Work · Activity | **Missing** | — | list/inspect/cancel/retry runs & jobs |
| 5 | Work · Saved outputs | **Have** | list/get/create/update/delete/publish artifacts | export/download by prompt |
| 6 | Work · Security | **Missing** | — | start allowlisted browser/security run, read findings (browser agent not a tool) |
| 7 | Work · Engineering | **Partial** | spec artifact, project, tasks; `/spec` opens UI | run pipeline stages (question→design→plan→build→review), grill, review |
| 8 | Work · Calendar | **Have** | list/create/update/delete (delete gated) | import/subscribe feed, reminder policy by prompt |
| 9 | Work · Email | **Partial** | list/read/draft (ask-tier) | send after approval (no send tool — standing rule: never auto-send; needs approve-to-send), triage actions (archive/label) |
| 10 | Work · Automations | **Partial** | create draft (off), list, enable/disable (gated), delete (gated) | edit, run-now, run history; card opens Agents not Automations |
| 11 | Work · Quality & checks | **Partial** | list/create eval task (unapproved) | run evals/checks, security review, service health |
| 12 | Create · Documents | **Have** | doc/sheet/slides/code/html/spec create+update+version, notes | export PDF/Word/Excel/PPT by prompt; in-place visible editing |
| 13 | Create · Diagrams | **Have** | diagram artifact + lint warnings, update | render/export image by prompt; brand profile ops |
| 14 | Create · Image | **Partial** | generate (normal chat only), local photo edit w/ undo | vary/upscale/inpaint/overlay, gallery ops; no undo on generate; absent in agent-mode |
| 15 | Create · Voice | **Partial** | text-to-speech to saved audio (gated) | speech-to-text/transcribe tool, live conversation, voice switching by prompt |
| 16 | Create · Design | **Partial** | design (HTML) artifact create/update | generate→preview→critique→refine loop, screenshot check, export |
| 17 | Create · Poster | **Have** | poster artifact (layout shortcut or full layer JSON), hand-editable | export PNG/JPG/SVG by prompt |
| 18 | Create · Video & audio | **Partial** | motion-scene render (gated) | video generation, music, voice-over job, transcription (backend exists, no tool) |
| 19 | Create · Multi-step media | **Missing** | — | chain image/audio/design steps, per-step approval |
| 20 | Create · Data | **Partial** | charts, sheet artifact, execute_code, everyday maths | operate Data workbench (load/clean/analyse/chart session) |
| 21 | Knowledge · Files | **Partial** | knowledge search, extract web page | upload/ingest/delete/reindex, add source, folder pack |
| 22 | Knowledge · Research | **Partial** | web search + page extract | start/check/cancel deep-research job, cited report into surface |
| 23 | Knowledge · Projects | **Partial** | list/create project, goals/tasks | add file/chat/instruction to project, update/delete project |
| 24 | Settings · Models | **Partial** | list models/status, budget | switch model, load/unload local model, download (approval), routing policy |
| 25 | Library · Skills | **Partial** | list agents/skills | run/install/pin/create skill (skill node exists in workflows only) |
| 26 | Library · Tool servers (MCP) | **Partial** | list connector status | connect/test/enable/disable MCP server or connector (approval) |
| 27 | Library · Extensions | **Missing** | — | even status by prompt; enable/disable capability |
| 28 | Library · Prompts | **Missing** | — | list/use/create prompt template |
| 29 | Library · Reference | **Missing** | — | search reference catalogue |

**Counts: Have 6 · Partial 17 · Missing 6 (of 29).**

## 5. Surfaces beyond the 29
| Surface | Verdict | Note |
|---|---|---|
| Chat (pinned) | Partial | search past chats; cannot create/rename/branch/delete chat, or start a chat in a project, by prompt |
| Overview / Home | Partial | life entries, goals, tasks, everyday tool; cannot rearrange/customise home, or ask "what needs me?" as one proactive digest tool |
| Settings (175) | **Missing/Partial** | budget/models read-only; **no get/set setting tool** — "make text bigger", "turn on LAN", "change theme" impossible by prompt. Secrets/keys must stay user-only; ordinary settings should be Jarvis-operable with undo |
| Knowledge · Graph/Memories/Learnings/Notebooks/Learn/Crawl/Sync | Partial/Missing | memory recall/save only; no notebook create/source/transform, learn lesson, crawl, watched-folder sync, memory correct/forget tools |
| Create · Writing / Motion sub-views | Partial | writing via artifact/everyday; motion via render tool; no dedicated operate tools |
| Approvals / Notifications | Partial | approval strip exists; assistant cannot list "what is waiting for me" or re-tell proactively |
| Mobile (QR-paired) | Partial | pairing works on real phone; voice/Jarvis continuity + proactive telling on phone not established |

---

## 6. Worst gaps, ranked (Jarvis impact)
1. **Workflows from a prompt** — n8n-class builder is owner's "most important", yet chat can only draft a simple scheduled automation. No create/edit/run/test-node/replay tool for the 46-node graph.
2. **Voice is not Jarvis** — voice-ask has 2 tools; no wake word, dictation-anywhere, live speech-to-speech, spoken-by-default replies, barge-in. (SG-0676)
3. **No open/operate-in-place** — assistant works blind in the backend; user clicks Open and hunts for the change. No `open_surface`, no live highlight, no visible cursor/step-through.
4. **No proactive telling engine** — briefings/notifications/approvals exist as pieces; nothing decides "this is worth telling him now", speaks it, and follows up. (REQ-C-V5)
5. **Settings + Models not operable** — 175 settings, model switching/loading: read-only status. A Jarvis that cannot change its own settings on request fails the vision.
6. **Agents/teams not delegable from chat/voice** — lead-agent delegation, persistent specialists, compare: list-only.
7. **Media incomplete** — video/music/transcription/studio have backends/surfaces but no tools; image ops partial and mode-dependent.
8. **Research/Knowledge ingestion** — cannot start deep research, ingest/crawl/sync, or build notebooks from a prompt.
9. **Browser/computer use not a tool** — allowlisted browser agent unreachable by prompt; no desktop control.
10. **Undo is half-real** — 16/32 mutating tools can't undo; 5 "restore" are notes not buttons; file/shell work has no snapshot undo.
11. **Activity/Security/Extensions/Prompts/Reference** — Missing outright.
12. **Mode-dependent tool sets** (§2.2) + capability-filter heuristics can silently not offer the needed tool — fatal for "any capable model performs every feature live".

---

## 7. HLD — how to close the gaps

```
        Voice (wake/dictate/live) ─┐
        Text chat ─────────────────┤
        Proactive telling ─────────┤   one conversation, one memory
                                   ▼
                        ┌─────────────────────┐
                        │  Jarvis Orchestrator │  intent → plan → delegate
                        │  (lead agent)        │  approval policy · budgets
                        └─────────┬───────────┘
              ┌───────────────────┼────────────────────┐
              ▼                   ▼                    ▼
     Surface Action Registry   Specialist agents   Deterministic tools
     (every surface declares   (persistent, own     (no-AI makers,
      typed actions + undo +    memory/schedule)     everyday, exports)
      approval + open-target)
              │
              ▼
     Visible execution layer: open surface → highlight → step cards →
     result card (Open / Undo / Approve) → spoken + written telling
              │
              ▼
     Undo journal + run history + memory/continuity store (owner-scoped)
```

Principles:
- **One capability manifest.** Every surface registers actions in one registry; chat, voice, agent-mode, code-mode, MCP-server and workflow nodes all read the same manifest. Mode/risk narrows; nothing silently vanishes. A drift test pins manifest ↔ surfaces ↔ tools (like today's permission-matrix pin).
- **Typed actions, not one mega-tool.** Small, strict schemas (local-model friendly, §1.7); generic `surface_action` only as a dispatcher over typed, validated handlers — never free-form.
- **Visible by default.** Every mutating action emits: activity line → open/highlight target → result card → telling (spoken if voice session / proactive rules allow). Background jobs report completion proactively.
- **Approval by risk, undo by journal.** Delete/publish/spend/send/activate/connect/download = ask (with preview diff). Everything else runs live; undo journal stores inverse operation or snapshot for *every* mutation, including files (pre-write snapshot) and settings (previous value).
- **Any model, honestly tiered.** Frontier model: full planning. Small local model: narrowed tool set (≤5–8 relevant), structured fallback, argument repair, deterministic pre-routing for obvious intents ("open X", "remind me…", "make a poster…") so Jarvis works even when the model is weak. No model: hand operation + deterministic commands + proactive reminders still work.
- **Proactive telling engine.** Event sources (job done/failed, approval waiting, reminder, calendar soon, automation result, important email, budget) → importance + quiet-hours + dedupe → tell (voice if present, else notification + next-open digest) → acknowledgement tracking → escalate only what truly needs him.

## 8. LLD — concrete pieces (names are proposals)

**New core tools:** `open_surface(surface_id, item_id?, focus?)` · `list_surface_actions(surface_id)` (discovery for weak models) · `get_setting(key)` / `set_setting(key, value)` (allowlist of safe keys, undo = previous value, secrets excluded) · `switch_model(model_id)` / `load_local_model` / `download_model` (approval, fit-checked) · `create_workflow(name, definition)` / `update_workflow` / `run_workflow` / `test_workflow_node` (draft-first, never auto-activate, reuse `ai_assist` + `validate_definition`) · `run_research(question, depth)` / `research_status` · `ingest_source(url|file|folder)` (approval for crawl) · `create_notebook / add_notebook_source / run_transform` · `generate_video / generate_music / transcribe_media / run_media_pipeline` (job tools with progress + cancel) · `image_vary / image_upscale / image_inpaint` · `export_artifact(id, format)` · `list_runs / cancel_run / retry_run` · `create_agent / run_agent / delegate_task` (persistent specialist, own memory) · `run_skill / install_skill` (risk scan + approval) · `connect_mcp_server / set_connector_enabled` (approval) · `list_prompts / use_prompt / create_prompt` · `search_reference` · `browser_task(goal, allowlist)` wrapping existing browser agent with submit-approval · `send_email_draft(id)` **approval-only** (never auto-send) · `what_needs_me()` (approvals + failures + reminders + deadlines digest) · `tell_user(message, importance)` internal to proactive engine.
**Undo journal:** table `undo_journal(id, owner, tool, inverse_kind, inverse_payload, snapshot_ref, created_at, undone_at)`; executor writes inverse before/after mutation; result card Undo executes inverse; file writes snapshot to workspace `.sangam-undo/` with size cap; deletes become soft-delete with retention where feasible (turns 5 "can't undo" deletes into real undo).
**Voice pipeline:** wake-word (on-device, custom phrase) → VAD → STT (local faster-whisper / browser) → same orchestrator/tools as text → streaming TTS (local Piper/Kokoro-class or browser fallback) with barge-in cancel; dictation mode types into focused field; voice approval = spoken yes/no + on-screen card (sensitive: on-screen confirm required). Live speech-to-speech provider optional when a key exists; never required.
**Continuity store:** conversation thread binds chat id + voice session + surface/item references + in-flight job ids + last actions; reference resolution ("that poster") searches thread → memory → artifacts, asks via `ask_user` when ambiguous.
**Proactive engine:** `telling_events` queue with importance (info / needs-you / urgent), quiet hours setting, per-source toggles, spoken only when voice session active or importance=urgent and user enabled; daily digest briefing already exists — feed it from the same queue.
**Local/weak/no-money feasibility:**
- *Feasible now:* all typed surface actions (backend routes already exist for most), open/highlight, settings/model switch, workflow create/run, research/ingest tools, export, activity, prompts/reference, undo journal, proactive telling (deterministic), dictation + TTS/STT with local engines, deterministic intent pre-routing.
- *Feasible with care:* small local model (0.5–4B) as Jarvis brain — only with narrowed tools, strict schemas, repair, and deterministic routing; expect multi-step planning to degrade — say so plainly, offer "connect a bigger/local-stronger model" path. Browser agent on weak laptop: Playwright + a11y mode, no vision model needed for allowlisted sites.
- *Not honestly feasible locally/weak:* high-quality video/music generation, realtime speech-to-speech at frontier quality, pixel computer-use with a tiny vision model, deep research over hundreds of sources quickly. Requirement: these degrade to (a) queued/background with honest ETA, (b) local smaller engines where they exist, or (c) optional provider key — never fake, never block the rest of Jarvis. No-money path must keep: documents/diagrams/poster/automation/everyday/calendar/tasks/notes/local TTS-STT/local small model.

## 9. Acceptance tests (prompt scripts, per surface)
For each of the 29 surfaces + Settings + Voice + Proactive: one scripted prompt that must (1) open the surface visibly, (2) create/operate the core object, (3) show activity + result card, (4) undo it, (5) where sensitive, prove approval was asked and denial prevented execution. Run each with: frontier model, mini local model (qwen2.5:0.5b-class), and no model (deterministic/hand path where claimed). Examples: "Make a workflow: every weekday 8am, summarise my calendar and email, draft — don't turn it on" → draft graph visible on canvas, off, undo removes it. "Sangam, what needs me?" → spoken + shown digest. Voice: wake phrase → "make a poster for Friday's sale" → poster opens, spoken confirmation, "undo" works.

## 10. Prioritised requirements
**P0 (Jarvis core):** REQ-C-V1–V8; open_surface + visible execution; workflow create/edit/run tools; voice tools = text tools + wake/dictation/spoken replies/barge-in; proactive telling engine; settings/model operable; one capability manifest (kill mode-dependent tool loss); undo journal (real restore + soft-delete + file snapshots); agents delegation from chat/voice.
**P1:** media job tools (video/music/transcribe/studio), image ops, research/ingest/notebook tools, browser_task tool, skills/MCP operate tools, activity tools, export tool, email approve-to-send, prompts/reference/extensions tools, persistent specialist agents, continuity/reference resolution.
**P2:** desktop computer use (OS-level, approval + takeover), external coding CLIs side-by-side, marketplace one-click installs, phone/Telegram reach beyond paired mobile, telephony (flagged decision), 3D/companion visuals (never before function).

## 11. Honesty notes
- Vendor claims for PersonalJarvis/Dodaios and category leaders are as published; not independently re-tested here.
- "Have" means the tool path exists in code at HEAD `4d7f0444`; live-provider legs (SG-0184/SG-0189), realtime voice (SG-0676) and owner laptop/phone retests remain the real proof, per standing rules.
- Nothing in this document authorises a push, packaging, or flagged decisions (voice cloning, FaceSwap, own-app analytics, OS tweaking, telephony).
