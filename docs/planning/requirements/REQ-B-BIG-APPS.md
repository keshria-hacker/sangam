# REQ-B — Big AI Apps: Customer Requirements vs Sangam

**Date:** 2026-12-17 · **Apps compared:** ChatGPT, Claude, Muse (Meta), Grok, Gemini, DeepSeek, Copilot (Microsoft), Codex (OpenAI)
**Sangam baseline checked:** `docs/planning/RESUME.md` head + repo structure (`~/workspace/sangam`, HEAD Phase 45 complete `4d7f0444`, 729 Implemented / 4 Partial / 0 Not implemented of 733, 1,329 routes / 111 modules / 29 tabs / 65 tools / 175 settings, 8,727 passed-equivalent / 0 genuine / 112 skipped). Phase 44 pushed and pulled; customer's laptop retest 2026-12-17 found chat-experience defects (below). Phase 46 building with chat experience as priority #1.
**Method:** web search verified 2026-12-17 (sources at end). Features change monthly; plan/region limits noted where they matter. No repo edits made for this document.

**Honesty rule used throughout:** "Have" = exists in Sangam *and* is proven usable. "Partial" = code exists but quality, live-provider proof, or customer-laptop proof is missing — where Sangam is worse than the big apps, this document says so plainly. A green test count is not treated as proof the customer experience is good.

> **B100 chunk re-audit addendum (2026-12-22):** rows A1–B6
> (chat heart + composer, 16 rows) re-checked against code at
> base `24bbb36f0`. Result: **have 1 (B6), partial 15,
> missing 0** — streaming/Thinking/duration/stop-continue/
> temporary/background and the composer surfaces all exist in
> code now (the 2026-12-17 "worse: no streaming, Thinking not
> expandable" wording below is dated history), but the owner's
> retests (2026-12-20 desktop+chat working, not perfect;
> 2026-12-21 browser perfect, Windows build failed) do not yet
> prove big-app parity, so they stay Partial honestly. Rows
> C–J (43 rows) not yet re-audited row-by-row. Record:
> `docs/planning/phase51/P51B100-A.md`.
>
> **B102 chunk re-audit addendum (2026-12-22):** rows E1–G6
> (voice, image/video, code agent; 14 rows) re-checked against
> code at base `80409d213`. Result: **have 0, partial 14,
> missing 0** — F3/G2/G5 better than dated text, E1 still
> SG-0676 Partial, all stay Partial honestly (code existence is
> not big-app parity; owner retest is proof). Rows H–J (18 rows)
> still owe row-by-row re-audit. Record:
> `docs/planning/phase51/P51B102-A.md`.
>
> **B103 final chunk re-audit addendum (2026-12-22):** rows
> H1–J8 (search/research, connectors/agents/automation,
> surfaces; 18 rows) re-checked against code at base
> `5d4e4e79c`. Result: **have 0, partial 17, missing 1
> (H3)** — H2/I2/I4/J1 better than dated text (J1 desktop
> app exists, owner-working 2026-12-20, Windows retest
> pending; no tray/global hotkey), H3 social/news pulse
> and J3 cloud sync honestly absent, all else stays
> Partial (code existence is not big-app parity; owner
> retest is proof). This completes REQ-B A–J row-by-row
> re-audit (B100+B101+B102+B103). Record:
> `docs/planning/phase51/P51B103-A.md`.
>
> **Phase 51 status addendum (2026-12-17):** 94 tools / 1,352 routes / 30 feature tabs; counts 729/4/0; owner retest pending; phases stopped for now — fix-and-perfect only.

> **Phase 50 status addendum (2026-12-17, P51-DOCS):** Phase 50 landed in code: UI43 chat parity (collapsed Thinking defers render, message-action honesty, `messageActionLabels`) and Jarvis telling/night tools — none claimed fixed for the owner until his retest. Desktop app stays gated; realtime voice (SG-0676) and live-provider legs (SG-0184/SG-0189) stay Partial/open. Measured Phase 50 close shape: 90 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 180 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 44 pushed `805c5ee4`, Phase 45–50 local only. Current landed status is the build order in `README.md` in this folder; the audit and Phase 49 addendum below are kept as dated history, not rewritten.
>
> **Phase 49 status addendum (2026-12-17, P50-DOCS):** Chat streaming/Thinking/composer landed in code Phase 46, voice = chat + telling Phase 47, instant commands Phase 48, UI42 chat parity Phase 49 — none claimed fixed for the owner until his retest. Desktop app stays gated, realtime voice (SG-0676) and live-provider legs stay Partial/open. Measured Phase 49 close shape: 86 tools / 1,352 routes / 30 feature tabs / 37 surfaces / 179 settings; counts 729/4/0; owner laptop/phone retest pending, Phase 45–49 local only. Current landed status is the build order in `README.md` in this folder; the audit below is kept as dated history, not rewritten.

---

## 0. CORE VISION — Jarvis (Abhishek, 2026-12-17 11:13 IST)

> Tony Stark / Jarvis: **he tells it everything, it does everything.** Sangam = everything in one place — AI + non-AI, personal + non-personal, image / video / audio / text / code / documents, all of it. **One assistant (voice + text) operating the whole workspace, visibly, with approval on sensitive actions.**

This is the core vision every requirement in this benchmark serves. It means, concretely:

1. **One assistant, not 29 tabs to hunt through.** The tabs/tools are the workshop; the assistant is the one who works in it. The user says (or speaks) the outcome once — "make this, send that, build it, remind me, fix it" — and Sangam routes it to the right tool/model/automation itself. If the user must know which tab to open, the vision has failed. (Maps to A2, B4, I3; tabs remain available for human hands-on work.)
2. **Everything in one place.** AI and non-AI (documents/diagrams/automations work with no model, no money, weak laptop), personal and non-personal (life + work), every medium: image, video, audio/voice, text, code, data. No "install another software for that." (Maps to F1–F3, E1, C3–C4, I5, J4.)
3. **Voice + text, equal citizens.** Speaking to Sangam must do everything typing does — same assistant, same memory, same tools — with real-time conversation, interruption, and transcript. (Maps to E1–E2, B5; today SG-0676 Partial = vision gap #1 after chat streaming.)
4. **Visibly working.** Jarvis shows what it is doing: one calm expandable activity/thinking line, live streaming, tool calls, progress, background state — never a silent wait, never fake reasoning, never a dumped wall after 30s. (Maps to A1–A6, A10 — current proven defect, Phase 46 priority.)
5. **Approval on sensitive actions.** Delete / publish / spend / send: Sangam asks first, plainly, every time. Email never auto-sends; AI-drafted automations never auto-activate. Trust is what lets one assistant hold everything. (Maps to I1, I3, G3, J8.)
6. **It knows him.** Memory, goals, projects, people, preferences — told once, remembered, editable, private on his machine. (Maps to D1–D4, J6.)
7. **Any brain, his choice.** Frontier model when available, local mini model when no money/no net — the assistant and workspace stay the same. (Maps to J5, J4.)

**Benchmark consequence:** ChatGPT/Claude/Gemini/Grok/Copilot/DeepSeek are each *one room* of this house; Muse (personal agent + goals + connectors + background work) and Codex (deep code agent) are the closest to the Jarvis operating model, and still neither is everything-in-one-place with local/offline/non-AI breadth. Sangam's win condition is not copying any one app — it is the unified assistant above all of them, with chat/voice feel at least as good as the best of them. Until streaming/thinking/composer/voice match that bar, the vision is not yet true for the customer, however broad the workshop is.

---

## 1. The one-paragraph truth

Sangam is **broader** than any single big app (29 tabs: chat, code agent, automations, documents, image, media, voice, email, calendar, knowledge/notebooks, design, learn, analytics — plus local models and full customization none of them offer). But on the **core chat experience** — the thing the customer touches every minute — Sangam is currently **worse than ChatGPT, Claude and Muse**: on his Phase 44 laptop retest the answer arrived all at once after ~29.9s (no visible streaming), "Thinking" did not expand to show real activity, there was a double animation, too much vertical space, a cluttered chat box, and a broken avatar icon. Every big app streams token-by-token with one calm, expandable activity/thinking line. Closing that gap is requirement #1; breadth does not compensate for a worse heart.

---

## 2. Per-app feature snapshot (verified Dec 2026)

### 2.1 ChatGPT (OpenAI) — the all-rounder benchmark
- **Surfaces:** web, desktop app (macOS/Windows, Linux preview), iOS/Android. Since Jul 2026 one app, three modes: **Chat** (questions/writing/images/voice), **Work** (agent for long multi-step jobs returning finished documents/spreadsheets/slides/sites; desktop can use local files/apps with permission), **Codex** (coding, §2.8). [1][2]
- **Thinking/streaming:** token-by-token streaming; reasoning shown behind a click with a duration chip ("Thought for 26 seconds"), shimmer while thinking, status text during tool execution. [9][10]
- **Composer:** one clean box, `+` menu (files, Deep Research, tools), model/effort picker (Instant→Extra High), voice button. Writing/code blocks edit in-chat (Canvas retired into blocks).
- **Memory/Projects:** auto-updating memory + reference past chats, custom instructions; Projects = chats+files+instructions, optional project-only memory, can link Drive/Slack, shareable. [1]
- **Voice:** real-time voice (GPT-Live), camera + screen sharing on mobile, record mode (meeting notes) on Mac.
- **Image/video:** image generation/editing in chat; video via separate Sora-class surface (not core chat).
- **Search/research:** ChatGPT Search with citations; **Deep Research** = editable plan → many sources → cited report, steerable mid-run, export Word/PDF. [1]
- **Connectors:** Plugins (renamed from apps/connectors Jul 2026) bundle skills + app connections (Drive, Gmail, Calendar, Slack, GitHub…); custom GPTs retiring Dec 2026 into skills. Scheduled tasks; always-on "dots" agents rolling out. [1]
- **Mobile:** full parity incl. Work/Codex driving, voice screen-share.

### 2.2 Claude (Anthropic) — the thinking/artifacts benchmark
- **Surfaces:** web, native desktop (macOS/Windows; no Linux app), iOS/Android, browser extension, Claude Code CLI. Desktop has Chat / **Cowork** (multi-step work on your local files, computer use beta) / Code tabs; sync across devices. [3][4]
- **Thinking/streaming:** token streaming; extended/adaptive thinking expandable to read reasoning summary, interleaved think→tool→think; tool results inline. [4][9]
- **Composer:** clean box, `+` attach menu, model picker, thinking toggle/effort in the box.
- **Artifacts:** side panel beside chat — documents, code with live preview, diagrams, dashboards, small interactive apps; update in place; publishable links; installable as desktop apps (beta). Docs/Slides/Design generate in chat, export PPT/PDF. [3][4]
- **Memory/Projects:** cross-chat memory (view/edit/delete, per-task off switch); Projects with files + instructions + separate project memory. [3]
- **Voice:** voice input on mobile; no flagship real-time voice conversation comparable to ChatGPT/Gemini Live.
- **Image/video:** understands images; **does not generate images/video** — a real gap Sangam can beat.
- **Search/research:** web search + **Research** (deep, multi-source, cited). 1M-token context on current models.
- **Connectors:** MCP connectors directory (Gmail, Drive, Slack, Notion, Figma…) on desktop/web/mobile; desktop extensions for local tools; Skills/Plugins bundle connectors+skills. Scheduled tasks. [3][4]

### 2.3 Muse (Meta) — the personal-agent benchmark
- **Surfaces:** Muse app + WhatsApp; five tabs: Chat, **Feed** (proactive personal posts), **Ideas**, **Goals**, Library/files. Own persistent cloud VM + real browser the user can watch or take over. [5][6]
- **Thinking/activity:** visible activity while it works, background subagents, approval cards before consequential actions (send/spend/delete), work continues after app closed, returns when it needs you. [5]
- **Memory/Projects:** persistent editable memory files (view/edit/forget/reset), Goals tab tracking long-term objectives with progress, people/relationship context. [5][6]
- **Connectors:** email, calendar, Facebook/Instagram/Threads, shopping/wallets (approval + single-use cards), health, smart home, business tools (Shopify, Stripe, Slack, Notion, GitHub…); can build a custom connector from an API. [5][6]
- **Voice/media:** voice notes, multimodal (image/document/video understanding), generates documents/spreadsheets/web pages/images/podcasts kept in Library.
- **Search/research:** live browser research, price/news watches, scheduled recurring jobs + reminders ("Upcoming").
- **Code:** not a coding product (separate Muse Code CLI exists); Muse builds artifacts/apps but repo-scale coding is not its centre.
- **Mobile:** phone-first; the agent computer is in the cloud, so phone = full power.

### 2.4 Grok (xAI/SpaceXSI) — the real-time/media benchmark
- **Surfaces:** grok.com, X integration, iOS/Android; no mainstream desktop app (Grok Bot desktop for agents).
- **Thinking/streaming:** streaming with thinking view; multi-agent "Heavy" answers where each agent shows its work. [7]
- **Memory/Projects:** memory (project-scoped + global preferences, browsable), Projects with composer incl. image generation, custom instructions, Library of uploads/generations, Canvas. [7]
- **Voice:** low-latency voice conversations, multiple voices, strong transcription.
- **Image/video:** **Imagine** — fast image gen/edit (hover-to-edit region), text/image-to-video up to ~15s, extend-from-frame chaining. Among the best media-in-chat. [7]
- **Search/research:** live web + **real-time X data** (unique), DeepSearch multi-step research.
- **Connectors/agents:** Connectors, Skills (docs/decks/sheets), Automations, always-on Grok Bot/Team Bots, Office/Google add-ins, Grok Build terminal coding agent + Cursor. [7]
- **Context:** very large (reported up to 2M tokens on top tiers).

### 2.5 Gemini (Google) — the ecosystem/media benchmark
- **Surfaces:** web, Android (system assistant), iOS, Windows/Mac apps, inside Gmail/Docs/Chrome; Chat + Tasks modes. [8]
- **Thinking/streaming:** streaming; reasoning largely hidden (shows little/no thinking UI — weakest transparency of the group). Deep Think on top tier.
- **Composer:** tools menu in box (Deep Research, Canvas, image, video, Guided Learning), `@` mentions pull Gmail/Drive/Calendar.
- **Canvas:** side-by-side editor for docs/slides/apps/code, highlight-to-edit, export to Docs/Sites, PPT download. Skills replacing Gems. [8]
- **Memory/Projects:** Personal Intelligence (Gmail/Photos/YouTube/Search history, opt-in), saved info; Notebooks (ex-NotebookLM).
- **Voice:** **Gemini Live** — real-time voice, interruptible, camera + screen share (mobile; not web). Best-in-class with ChatGPT voice.
- **Image/video:** Nano Banana image gen/edit (strong text/consistency); Veo/Omni video on paid tiers. Best media breadth with Grok.
- **Search/research:** Deep Research even on free tier, editable plan, can include Gmail/Drive; 1M context on Pro/Ultra.
- **Connectors:** 40+ app connections; Google apps native — its superpower and its lock-in.

### 2.6 DeepSeek — the free-reasoning benchmark (deliberately narrow)
- **Surfaces:** web + iOS/Android only; no desktop app. Completely free chat, no paid tier. [11]
- **Thinking/streaming:** **DeepThink** toggle streams visible reasoning, auto-collapses to expandable summary; model auto-decides effort in merged mode. The original "show your thinking" UX. [11]
- **Composer:** minimal — one box, two switches (DeepThink, Search), upload. Proof that simple wins.
- **Memory/Projects:** essentially none (no projects, no cross-chat memory product).
- **Voice/image/video:** voice input + read-aloud only; understands images (since 2026), **cannot generate images/video**, no live voice chat.
- **Search/research:** web search incl. "search while thinking", shows pages found/read; no deep-research report product.
- **Files/context:** PDF/Word/PPT/image upload, 1M-token context, strong maths/code reasoning for free. Open weights → runs locally (relevant to Sangam's local-model promise).

### 2.7 Copilot (Microsoft) — the Windows/Office benchmark
- **Surfaces:** copilot.com, Windows app (Copilot key / Win+C, wake word), Mac app, iOS/Android, Edge sidebar, inside Word/Excel/PowerPoint/Outlook/OneNote/Teams. Consumer + M365 merged into one app Aug 2026. [12]
- **Thinking/streaming:** streaming; modes Quick / Think Deeper / Smart / Study / Search; reasoning as summary + step timelines; editable research plan with time estimate.
- **Composer:** `+` add files/images/connectors/screenshot, voice + dictation separate buttons.
- **Pages/Notebooks:** Pages = canvas to edit/share replies, convert to PowerPoint, generate/test interactive code; Notebooks = project spaces (files, Pages, meetings, emails). [12]
- **Memory:** saved memories + learns from past chats, manage/delete per memory; personalization across Bing/Edge/MSN.
- **Voice/vision:** voice conversation; **Vision** share screen/camera, highlights where to click (explains, doesn't act); Edge agent can act on pages (experimental).
- **Image/video:** image creation/editing, AI audio; Create surface (posters, infographics, forms).
- **Connectors:** OneDrive, Outlook, Google Drive/Gmail/Calendar/Contacts; Work IQ context in M365; agents + Autopilot background agent, Office-in-Copilot, Code surface for small apps. [12]

### 2.8 Codex (OpenAI) — the code-agent benchmark
- **Surfaces:** one agent, four doors: open-source **CLI** (terminal, `codex exec` for CI), **desktop app** view (parallel threads, git worktrees, diff pane, scheduled tasks, computer use, Appshots), **IDE extension** (VS Code/Cursor/Windsurf, Xcode, JetBrains), **Cloud** (isolated container per task, parallel attempts, PR output, trigger from GitHub/Slack/Linear/mobile). Shared config/`AGENTS.md`/MCP/skills across surfaces. [13][14]
- **Activity UX:** plan mode, steer mid-run, approval levels, sandbox (OS-level), subagents, `/goal` long tasks, reviewable diffs, session resume/fork.
- **Not** a general chat/voice/image product — depth in one job. Claude Code and Grok Build are its peers; Sangam's code agent must be judged against this bar, not against chat apps.

---

## 3. Customer-style requirement list (what Sangam must do)

Priority: **P0** = heart/blocking (customer feels it daily) · **P1** = expected parity · **P2** = differentiator/polish.
Status: ✅ Have (proven) · 🟡 Partial (exists, worse/unproven) · ❌ Missing.

### A. Chat heart — streaming, thinking, activity (P0)
| # | Requirement (customer words) | Seen in | Sangam | Pri |
|---|---|---|---|---|
| A1 | "Words appear as it writes, like typing — never wait 30s then dump the whole answer." Token-by-token streaming for every provider incl. local models; first token fast. | All 8 | 🟡 **Worse:** Phase 44 laptop retest = full message at once after ~29.9s. Streaming code/routes exist (`chat_stream_routes`) but not proven end-to-end on his copy/providers. Re-audited 2026-12-22 (B100): partial stands, better than dated text: SSE token streaming in `chat_stream_routes.py` (saved + temporary lanes, heartbeat/idle cap); owner parity unproven. | P0 |
| A2 | "One calm 'Thinking…' line; click it, it expands and shows what it's actually doing." Single expandable activity block: real tool calls, searches, file reads, reasoning summary — never fake reasoning, never double animation. | Claude, ChatGPT, DeepSeek, Muse | 🟡 **Worse:** Thinking not expandable + double animation on his retest. Re-audited 2026-12-22 (B100): partial stands, better than dated text: expandable Thinking with real reasoning/tool activity (`message_view.js`, `chat.js`); no fake reasoning; owner parity unproven. | P0 |
| A3 | "Show how long it thought / worked" (duration chip) and collapse neatly when done. | ChatGPT, DeepSeek, Grok | 🟡 Partial at best; not customer-proven. Re-audited 2026-12-22 (B100): partial stands: "Thought for Xs" settle line in `message_view.js`; duration honesty vs benchmark unproven on owner copy. | P0 |
| A4 | Stop button that truly stops, keeps partial answer, offers Continue. Steer/queue a follow-up while it works. | All; DeepSeek best stop/continue | 🟡 Exists in code paths; behaviour vs benchmark unproven. Re-audited 2026-12-22 (B100): partial stands: stop/Continue + steer/queue (`chat_depth.py`, background-turn steer/cancel routes); plain lane steers at first honest boundary, not mid-token. | P0 |
| A5 | No layout jump while streaming: stable markdown, code blocks, tables render progressively; autoscroll that doesn't fight the user. | ChatGPT, Claude, Grok | 🟡 Autoscroll/response controller exist; jank/space complaints say not yet at bar. Re-audited 2026-12-22 (B100): partial stands: progressive render + autoscroll controls in `chat.js`; jank on owner laptop unproven. | P0 |
| A6 | Tight message layout — answer takes the space it needs, no wasted vertical padding, no broken avatar/icon. | All | 🟡 **Worse:** "too much space", broken avatar icon (Phase 44 photos). Re-audited 2026-12-22 (B100): partial stands: tight layout/avatar validation (`chat_perfection.validate_avatar`); owner judged not perfect 2026-12-20. | P0 |
| A7 | Tool/search activity inline with citations I can click; sources listed honestly. | ChatGPT, Claude, Gemini, Copilot | 🟡 Research/citation code exists; live quality unproven (live-provider partials SG-0184/0189). Re-audited 2026-12-22 (B100): partial stands: citation/source plumbing in `chat_stream_routes.py`; live-provider quality still SG-0184/SG-0189 Partial. | P1 |
| A8 | Edit my message / regenerate / branch a conversation without losing the original. | ChatGPT, Claude, DeepSeek | 🟡 Chat depth routes exist; parity unproven. Re-audited 2026-12-22 (B100): partial stands: edit/regenerate keeps versions (`chat_perfection.py`, B100 fence-body fix), fork tree (`chat_depth_routes.py` /tree); parity unproven. | P1 |
| A9 | Temporary/private chat that doesn't save or learn. | ChatGPT, Gemini | 🟡 Verify; not customer-proven. Re-audited 2026-12-22 (B100): partial stands: temporary no-save stream persists nothing and never extracts memory, but text-only by design (attachments refused plainly). | P2 |
| A10 | Background work shows somewhere: sidebar spinner + live step, notification when done, resume after closing. | Muse, Codex, ChatGPT Work | 🟡 Runs/notifications exist; unified live-state surface unproven. Most big apps are weak here too — chance to beat them. Re-audited 2026-12-22 (B100): partial stands: background turns queue/steer/cancel + notification inbox (`chat_depth.py`); unified live-state surface unproven. | P1 |

### B. Composer (P0/P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| B1 | "One clean box." Type, attach, mic, send — everything else behind one `+`/More. Compact height, grows as I type. | All (DeepSeek simplest) | 🟡 **Worse:** cluttered chat box on retest (88px compact composer landed Phase 39, still judged cluttered Phase 44). Re-audited 2026-12-22 (B100): partial stands: composer exists with More/popovers, still two-row/busier than ChatGPT single row per owner record. | P0 |
| B2 | Model picker in plain words (Fast / Smart / Deep + which model), effort/thinking toggle in the box. | ChatGPT, Claude, Copilot, DeepSeek | 🟡 Plain model rows landed; Auto fallback to working local model landed Phase 39; polish unproven. Re-audited 2026-12-22 (B100): partial stands: plain model picker + effort/reasoning in composer popovers; polish unproven. | P0 |
| B3 | Attach files/images by button, drag-drop, paste; see thumbnails; remove before send; draft never lost on failure/reload. | All | ✅/🟡 Draft-preservation is a standing Sangam rule; attachment UX parity unproven. Re-audited 2026-12-22 (B100): partial stands: attach/drag/paste + draft-preservation rule in `chat.js`; attachment parity unproven. | P1 |
| B4 | `@` mention files/projects/connectors; `/` commands for skills/tools. | Gemini, Copilot, Codex, Muse | 🟡 Palette/skills exist; in-composer parity unproven. Re-audited 2026-12-22 (B100): partial stands: slash/triggers composer modules (`composer/slash.js`, `triggers.js`); `@` connector parity unproven. | P1 |
| B5 | Dictation (speak → editable text) separate from voice conversation. | Copilot, ChatGPT, Claude | 🟡 Voice tab exists; composer dictation quality unproven. Re-audited 2026-12-22 (B100): partial stands: visible mic + dictation-to-text separate from voice conversation; quality unproven. | P1 |
| B6 | Enter sends, Shift+Enter new line, IME-safe, keyboard shortcuts shown. | All | ✅ Have (B100 verified; dated text: assume present; verify in chat-experience pass. Re-audited 2026-12-22 (B100): have: Enter sends, Shift+Enter newline, IME `isComposing`/229 guards in `chat.js`/`composer/slash.js`. | P2 |

### C. Artifacts / canvas / finished work (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| C1 | Big outputs open in a right-side panel beside chat (doc, code+preview, table, diagram, small app), update in place when I ask changes. | Claude Artifacts, Gemini Canvas, Copilot Pages | 🟡 Right-panel artifacts landed Phases 38–39 per record; live-preview quality vs Claude unproven. Re-audited 2026-12-22 (B101): partial stands: right-panel artifacts in `chat/message_view.js` + tabs, artifact CRUD/regenerate routes; live-preview quality vs Claude unproven. | P1 |
| C2 | Highlight part of the document → ask AI to change just that part; tone/length controls. | Gemini Canvas, ChatGPT blocks | 🟡 Document routes exist; selection-edit parity unproven. Re-audited 2026-12-22 (B101): partial stands: document selection events + summarize/compare/report routes (`document_capability_routes.py`); highlight-to-edit parity unproven. | P1 |
| C3 | Export real files: DOCX/PDF/XLSX/PPTX, download, share link. | All | ✅/🟡 Broad document/engineering export exists (454 spreadsheet functions Phase 45); per-format fidelity vs Office unproven. Re-audited 2026-12-22 (B101): partial stands: artifact export endpoint + `document_export.py` (DOCX/PDF/XLSX/PPTX paths); per-format Office fidelity unproven. | P1 |
| C4 | Agent returns *finished* deliverables (report, deck, site), not just chat text. | ChatGPT Work, Muse, Claude Cowork | 🟡 Work/agents/automations exist; end-to-end "finished file" quality with a real model unproven. Re-audited 2026-12-22 (B101): partial stands: agents/work/automations return artifacts/files; finished-deliverable quality with a real model unproven. | P1 |
| C5 | Version history of artifact + undo. | Claude, Copilot Pages | 🟡 Verify. Re-audited 2026-12-22 (B101): partial stands, better than dated text: artifact versions/diff/changes-apply routes exist (`artifacts_routes.py`); undo UX parity unproven. | P2 |

### D. Memory, projects, personalization (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| D1 | Remembers me across chats (facts, preferences, style); I can view/edit/delete each memory; turn off per chat. | ChatGPT, Claude, Muse, Copilot | 🟡 Memory v2 routes exist; auto-extraction quality + controls vs benchmark unproven. Re-audited 2026-12-22 (B101): partial stands: memory extract/entities/transcripts/edit routes (`memory_v2_routes.py`); extraction quality + per-chat off parity unproven. | P1 |
| D2 | Projects: chats + files + instructions together, project-only memory option, instructions override global. | ChatGPT, Claude, Grok, Copilot Notebooks | 🟡 Knowledge/notebooks/projects surfaces exist; exact project semantics unproven. Re-audited 2026-12-22 (B101): partial stands: projects CRUD/import/search/export + instructions (`projects_routes.py`); project-only memory semantics unproven. | P1 |
| D3 | Custom instructions / "about me" in plain language, applied everywhere. | All except DeepSeek | 🟡 Settings (175) + presets exist; discoverability for beginners unproven. Re-audited 2026-12-22 (B101): partial stands: `/user/personalization` get/put/preview (`preferences_routes.py`); beginner discoverability unproven. | P1 |
| D4 | Goals that persist for weeks with progress, reminders, proactive follow-up. | Muse (best), Codex `/goal` | 🟡 Goals/automations/notifications exist; proactive agent loop unproven. Re-audited 2026-12-22 (B101): partial stands: goals/tasks CRUD (`goals_routes.py`) + automations/notifications; proactive follow-up loop unproven. | P1 |
| D5 | Search all my chats/projects/files/images in one place with filters. | ChatGPT, Copilot | 🟡 Library/search exist; unified ranking unproven. Re-audited 2026-12-22 (B101): partial stands: knowledge/project/tools search routes exist separately; one unified ranked search unproven. | P2 |
| D6 | Import memory/history from other AI apps; export everything (no lock-in). | Weak everywhere | 🟡 Sangam advantage if done: local data already; importers unproven. Re-audited 2026-12-22 (B101): partial stands, better than dated text: `/user/data-export` + `/user/data-import` exist (`preferences_routes.py`); other-app history import fidelity unproven. | P2 |

### E. Voice (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| E1 | Real-time voice conversation: talk, interrupt, natural turn-taking, transcript saved. | ChatGPT, Gemini Live, Grok, Copilot | 🟡 **Partial honestly:** SG-0676 needs a live real-time voice engine. Currently worse than all four. Re-audited 2026-12-22 (B102): partial stands: turn-based voice session + spoken approvals (`voice/session.py`), `live_speech_to_speech: False` honest, SG-0676 still Partial; worse than live-voice apps. | P1 |
| E2 | Show camera/screen while talking; it sees and answers, highlights where to click. | Gemini Live, ChatGPT, Copilot Vision | ❌/🟡 Vision routes exist; live screen/camera voice not proven. Re-audited 2026-12-22 (B102): partial stands: camera/screen capture in voice frontend + vision routes exist; live screen/camera voice with highlight-where-to-click unproven. | P2 |
| E3 | Read answers aloud; many languages incl. Indian languages. | DeepSeek, Copilot (64 langs) | 🟡 TTS exists in voice stack; language breadth held by customer decision (i18n expansion parked). Re-audited 2026-12-22 (B102): partial stands: `/voice/tts` + `speakText` read-aloud exist; Indian-language breadth still held by owner i18n decision. | P2 |
| E4 | Meeting record → transcript + summary + action items. | ChatGPT record, Copilot, Muse | 🟡 Media/voice pipelines exist; one-tap meeting flow unproven. Re-audited 2026-12-22 (B102): partial stands: `/voice/notes` + `/voice/summarize` + STT exist; one-tap meeting record→actions flow unproven. | P2 |

### F. Image & video (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| F1 | Generate + edit images in chat (incl. edit a region, keep character consistent, good text in image). | ChatGPT, Gemini, Grok, Copilot (not Claude/DeepSeek) | 🟡 Image tab/routes exist; quality depends on connected model/engine — live proof thin. Beats Claude/DeepSeek on breadth. Re-audited 2026-12-22 (B102): partial stands: generate/edit/mask/inpaint/outpaint/vary/upscale routes + local edit vocabulary (`image_ops.py`, B102 natural-form fix); region/character/text quality vs frontier unproven, engine-dependent. | P1 |
| F2 | Understand images/screenshots/charts I upload. | All | 🟡 Vision exists; accuracy vs frontier unproven. Re-audited 2026-12-22 (B102): partial stands: `/image/describe|analyze|caption|compare` + vision modules exist; accuracy vs frontier unproven. | P1 |
| F3 | Short video generation + image-to-video + extend clip. | Grok Imagine, Gemini Veo/Omni | 🟡 Media pipeline exists; no proven frontier video engine. Worse than Grok/Gemini today. Re-audited 2026-12-22 (B102): partial stands, better than dated text: video provider adapter incl. image-to-video (`media_gen.py`) + media jobs; no bundled/frontier video engine, worse than Grok/Gemini today. | P2 |
| F4 | Library of everything generated/uploaded, grid+table, preview, bulk download. | Grok Library, Muse Library | ✅/🟡 Library/Files exist (UI round 38 honesty fixes Phase 45). Re-audited 2026-12-22 (B102): partial stands: Library/Files + media upload/export/import routes exist; grid+table/bulk-download parity unproven. | P2 |

### G. Code agent (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| G1 | "Describe it; it plans, edits real files, runs tests, fixes failures, shows diff for my approval." | Codex, Claude Code, Grok Build | 🟡 Code-agent tab/routes exist; repo-scale reliability vs Codex/Claude Code unproven with live frontier model. Re-audited 2026-12-22 (B102): partial stands: `/code-agent/run` + plan/decide + git diff/review/commit routes exist; repo-scale reliability with a live frontier model unproven. | P1 |
| G2 | Parallel agents in isolated git worktrees; merge after review; subagents for big jobs. | Codex, Muse Code, Grok Build | 🟡 Agents/crew exist; worktree isolation parity unproven. Re-audited 2026-12-22 (B102): partial stands, better than dated text: worktree tool-root isolation in `code_agent.py` + agents/subagents exist; parallel merge-after-review parity unproven. | P1 |
| G3 | Sandbox + approval levels (ask / auto-edit / full-auto); secrets never leaked in logs. | Codex, Claude Code | 🟡 Approvals/security surfaces exist; OS-sandbox strength unproven. Re-audited 2026-12-22 (B102): partial stands: approval gate (ask/automatic, blacklist denies even automatic) in `code_agent.py`; OS-sandbox strength + secret-leak proof unproven. | P1 |
| G4 | Same agent in terminal (CLI), editor (IDE extension), and app; shared config/instructions file (`AGENTS.md`-style). | Codex (best), Claude Code | 🟡 Sangam has `cli.py`/ACP/LSP server files; IDE extension + shared-config parity unproven. Re-audited 2026-12-22 (B102): partial stands: `mainfiles/cli.py` + `acp_server.py` + LSP/ghost-text/next-edit routes + editor extension exist; shared-config/IDE parity unproven. | P2 |
| G5 | Cloud/background tasks → PR; trigger from GitHub/chat; scheduled code tasks. | Codex Cloud | ❌/🟡 No proven cloud-task→PR loop (single-user local by design — decide deliberately, don't fake). Re-audited 2026-12-22 (B102): partial stands, better than dated text: `/code-agent/git/pr-draft` + `/pr` exist; cloud/background task→PR loop unproven, single-user local by design. | P2 |
| G6 | Human coding inside Sangam too: editor, terminal, run/preview without leaving. | Codex app, Cursor-class | 🟡 Editor extension folder exists; full IDE feel unproven. Sangam goal explicitly wants this. Re-audited 2026-12-22 (B102): partial stands: code-agent workspace tree/file/run/preview + terminal viewer in frontend exist; full IDE feel unproven. | P1 |

### H. Search & research (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| H1 | Web search with inline citations for current facts; say "I don't know" honestly. | All | 🟡 Research routes exist; live search quality/citation accuracy unproven. Re-audited 2026-12-22 (B103): partial stands: research jobs + search-provider + cited-report routes (`memory_research_routes.py`, uncited claims refused); live search/citation quality unproven (SG-0184/SG-0189). | P1 |
| H2 | Deep Research: editable plan → many sources → cited report → export; steer while running; include my files/mail if I allow. | ChatGPT, Gemini, Claude, Copilot | 🟡 Research/notebooks exist; report quality vs benchmark unproven (needs live provider run). Re-audited 2026-12-22 (B103): partial stands, better than dated text: plan preview + `plan/decide` + cited report + source-graph routes exist; steer-while-running and files/mail inclusion parity unproven, needs live provider run. | P1 |
| H3 | Real-time social/news pulse. | Grok (X) unique | ❌ No X-class live social feed. Accept or add news/social sources deliberately. Re-audited 2026-12-22 (B103): missing stands: no social/news pulse surface in code (probe: no hits); deliberate accept-or-add decision, not faked. | P2 |
| H4 | Scheduled research/watches (price, news, topic) with alerts. | Muse, Grok Automations, ChatGPT tasks | 🟡 Automations + notifications exist; watch UX unproven. Re-audited 2026-12-22 (B103): partial stands: scheduled automations/triggers + run history + notifications exist; a dedicated price/news/topic watch UX with alerts unproven. | P2 |

### I. Connectors, agents, automation (P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| I1 | Connect Gmail/Drive/Calendar/Slack/Notion/GitHub etc.; read *and act* with my approval; per-chat on/off. | All except DeepSeek | 🟡 Connectors/MCP catalogue routes exist; live mailbox/engine legs unexercised (no keys/devices) — honestly Partial in practice. Re-audited 2026-12-22 (B103): partial stands: built-in GitHub, Google Drive/Gmail/Calendar (read scopes), Slack, Notion, Microsoft connectors (`connectors.py`); act-with-approval and per-chat on/off parity plus live mailbox legs unexercised (no keys). | P1 |
| I2 | MCP support: add any MCP server; skills/plugins bundle instructions+tools; skill creator. | Claude, ChatGPT, Codex, Grok | 🟡 MCP backend + 46 skills exist; directory/install UX parity unproven. Re-audited 2026-12-22 (B103): partial stands, better than dated text: MCP catalogue + add-from-catalogue routes and skill-creator eval loop (`skills/creator.py`) exist; directory/install UX parity unproven. | P1 |
| I3 | Always-on/background agent: keeps working, scheduled tasks, reminders, approval before send/spend/delete/publish. | Muse, ChatGPT dots/Work, Grok Bot, Copilot Autopilot | 🟡 Automations (46 step types) + approvals exist and email-never-auto-sends rule stands; proactive reliability unproven. Re-audited 2026-12-22 (B103): partial stands: scheduled automations, reminders, approvals and email-never-auto-sends rule exist; always-on proactive reliability unproven on owner copy. | P1 |
| I4 | Browser agent: open sites, fill forms, compare, buy with approval; I can watch/take over. | Muse (best), ChatGPT Work, Copilot Edge | 🟡 Browser extension folder exists; watch/take-over agent browser unproven. Worse than Muse today. Re-audited 2026-12-22 (B103): partial stands, better than dated text: approval-gated browser agent (`browser_agent.py`, isolated profile, honest 503 when driver absent) plus browser extension exist; watch/take-over and buy-with-approval parity unproven, worse than Muse today. | P1 |
| I5 | Visual automation builder (n8n-class): nodes, triggers, run history, AI-drafted but never auto-activated. | Weak/absent in big apps (Grok Automations closest) | ✅/🟡 **Sangam advantage:** automations are core, not an add-on. Keep ahead. Re-audited 2026-12-22 (B103): partial stands: real graph canvas (drag nodes, wire ports, plain fields, version History, run results) in `workflows.js`, AI-drafted flows never auto-activated; n8n-depth parity unproven despite core advantage. | P1 |
| I6 | Custom GPTs/Gems-style shareable mini-assistants (instructions+files+tools). | ChatGPT→skills, Gemini→skills, Grok Bots | 🟡 Agent templates/presets exist; sharing story unproven (single-user focus). Re-audited 2026-12-22 (B103): partial stands: agent templates create `custom_agents` rows and presets exist; shareable mini-assistant story unproven (single-user focus). | P2 |

### J. Surfaces — desktop, mobile, speed, trust (P0/P1)
| # | Requirement | Seen in | Sangam | Pri |
|---|---|---|---|---|
| J1 | Real desktop app in its own window (not a browser tab), fast open, global shortcut/quick-entry, tray, notifications. | ChatGPT, Claude, Copilot, Codex | ❌ **Missing by gate:** packaging off until customer says perfect; requirement recorded (`DESKTOP_APP_REQUIREMENT.md`). Currently worse — browser-launched. Re-audited 2026-12-22 (B103): partial stands, much better than dated text: real desktop app exists (`desktop/`, own window, installer/shortcuts; owner confirmed desktop+chat working 2026-12-20, Windows build then failed 2026-12-21 and fix is unretested); no system tray or OS-global hotkey/quick-entry found, fast-open parity unproven. | P1* |
| J2 | Phone app with full parity, same history/memory, voice + camera. | All except DeepSeek-lite | 🟡 QR pairing **works on customer's real phone** (2026-12-16); mobile quality/latency judged bad, fixes landed, retest pending. No native store app (LAN pairing by design). Re-audited 2026-12-22 (B103): partial stands: LAN QR pairing (`lan_pairing.py`) works on owner phone (2026-12-16) with same history/memory; full parity, voice+camera quality and latency unproven, no native store app by design. | P0 |
| J3 | Everything syncs across devices instantly. | All cloud apps | 🟡 Single-machine + LAN pairing model; no cloud sync (privacy advantage, convenience gap — say so). Re-audited 2026-12-22 (B103): partial stands: single-machine + LAN pairing only, no cloud sync in code (probe: no hits) — privacy advantage, convenience gap, said plainly. | P2 |
| J4 | Opens fast, first answer fast, works on weak laptop; non-AI tools fully useful with no model/money. | DeepSeek free; others cloud-fast | ✅/🟡 **Sangam advantage:** local model (qwen2.5:0.5b proven Phase 40), offline no-AI tools, first chat 0.6s after fixes. Cold-start history says keep proving on his laptop. Re-audited 2026-12-22 (B103): partial stands: local-model and no-model non-AI tools exist and speed was owner-praised in browser (2026-12-21); weak-laptop cold-start/first-answer parity still needs owner retest, not claimed perfect. | P0 |
| J5 | Any capable model works (OpenAI/Claude/Gemini/Grok/DeepSeek/local), Auto picks working one and falls back with plain announcement. | None (each locks to own model) | ✅/🟡 **Sangam advantage:** multi-provider + Ollama + Auto fallback landed Phase 39. Live-provider proof still Partial (SG-0184/0189). Re-audited 2026-12-22 (B103): partial stands: multi-provider + local + Auto fallback chain with plain announcement (`auto_routing.py`) exist; live-provider proof still SG-0184/SG-0189 Partial. | P1 |
| J6 | Privacy: my data on my machine, clear controls, no training on my chats, export/delete all. | Muse editable memory; others cloud | ✅/🟡 **Sangam advantage** by architecture; controls UX must stay plain. Re-audited 2026-12-22 (B103): partial stands: local-data architecture + `/user/data-export` and `/user/data-import` exist; delete-all/controls plainness parity unproven. | P1 |
| J7 | Beginner-simple first screen, developer depth one click deeper; full customization (theme/background/layout) without clutter. | Claude/ChatGPT simplicity; none customizable | 🟡 Customization breadth is Sangam's; simplicity currently worse (clutter complaints). Both must hold at once. Re-audited 2026-12-22 (B103): partial stands: theme/background/layout customization breadth exists and Settings were de-duplicated (2026-12-21, unretested); beginner-simple first screen vs Claude/ChatGPT still unproven, clutter complaints stand. | P0 |
| J8 | Honest limits: usage/cost visible, plain error messages with next step, never fake success. | Mixed everywhere | 🟡 Budget/quota telemetry exists; error plainness improved Phase 39; keep as law. Re-audited 2026-12-22 (B103): partial stands: budgets + usage ledger/CSV routes (`budget_routes.py`) exist; plain-error/next-step quality across surfaces unproven, never-fake-success stays law. | P1 |

\* J1 priority is P1 by customer gate, not by value — do not package until he says perfect.

**Counts:** 59 requirements (A10+B6+C5+D6+E4+F4+G6+H4+I6+J8) — P0: 11, P1: 32 (incl. J1 gated), P2: 16. Status: mostly 🟡 Partial; ✅/🟡 advantage-leaning 6 (B3, C3, F4, I5, J4–J6 area); ❌ Missing: H3, J1 (plus E2/G5 ❌/🟡). The pattern: Sangam *has code* for almost everything; it is *proven better* almost nowhere in chat feel, and *proven worse* exactly where the customer looks first.

---

## 4. Top gaps (ranked, unbiased)

1. **Streaming + Thinking/activity (A1–A3) — worse than ChatGPT/Claude/Muse/DeepSeek today.** Customer-proven defect, Phase 46 priority #1. Fix = real token streaming on every provider path, one expandable activity block showing actual work, duration chip, no double animation, never fake reasoning.
2. **Composer + layout calm (B1, A6, J7) — worse.** Cluttered box, wasted space, broken avatar. Benchmark: DeepSeek's one-box-two-switches and Claude's quiet composer. Sangam's customization must hide behind More, not crowd the box.
3. **Mobile quality/latency (J2).** Pairing works; experience judged bad. Retest after Phase 45+ push is the proof, not local tests.
4. **Real-time voice (E1/E2).** SG-0676 Partial; ChatGPT/Gemini/Grok/Copilot all ahead. Needs a live voice engine decision + proof.
5. **Live-provider proof (A7, H1–H2, I1, J5).** SG-0184/0189 Partial; research/connectors/memory quality cannot be claimed from fixtures. One real key + real mailbox run beats 100 mock tests.
6. **Code-agent depth (G1–G4).** Codex/Claude Code bar = worktrees, sandbox, diff review, CLI+IDE+app parity. Sangam has the surfaces; reliability proof is the gap.
7. **Browser agent with watch/take-over (I4).** Muse's signature; Sangam unproven here.
8. **Desktop app (J1).** Missing by customer's own gate — recorded, not forgotten; browser must not be the end state.
9. **Video generation (F3) + live social pulse (H3).** Grok/Gemini ahead; deliberate accept-or-build decision, don't claim parity.
10. **Memory/projects semantics (D1–D2).** Exists ≠ trusted. View/edit/delete + project-only memory must match ChatGPT/Claude clarity.

**Where Sangam already beats the big apps (keep and say so):** any-model + local/offline + no-money use (J4/J5), privacy/local data (J6), n8n-class automation builder (I5), breadth in one install (documents/design/learn/analytics/no-AI tools), full customization, image generation where Claude/DeepSeek have none (F1).

---

## 5. Sources (web search, 2026-12-17)

1. ChatGPT features — https://softwired.com.au/post/chatgpt-features-explained · https://nexframeai.io/guides/ai-for-everyone/hidden-chatgpt-features-most-people-never-use · https://chatgpt.vi.ki/chatgpt/history/10
2. ChatGPT review/surfaces — https://aitoolstat.com/tools/chatgpt/
3. Claude desktop/artifacts/connectors — https://findaway.nz/claude-guide
4. Claude features — https://academy.codearia.com/en/articles/claude-features-most-people-never-use · https://agilelogics.com/news/claude
5. Muse — https://www.kdnuggets.com/meta-muse-explained-what-it-is-how-it-works-and-what-it-can-do · https://www.polylogin.com/en/blog/meta-muse-personal-ai-agent-plans-controls
6. Muse tabs/connectors/memory — https://bot.ski/learn/meta-muse · https://notes.dsebastien.net/30+Areas/33+Permanent+notes/33.02+Content/Meta+Muse
7. Grok — https://agentscamp.com/tools/grok · https://grok.com/release-notes/sep-05-2026 · https://toolcrush.io/tool/grok
8. Gemini — https://ylem.si/products/gemini/ · https://aibirdview.com/blog/gemini-review · https://www.autocaption.studio/blogs/how-to-use-gemini
9. Thinking/streaming UX — https://quidproquo.cc/posts/ai/2026-09-19-agent-chat-ui-component-design-en/ · https://www.agentforce.cloud/catalog/vol-13/
10. Streaming patterns — https://www.aydesign.ai/blog/ai-streaming-response-ui-patterns-2026 · https://www.northbase.design/patterns/agentic-interface
11. DeepSeek — https://freakyjolly.com/how-to-use-deepseek/ · https://ylem.si/products/deepseek/ · https://www.dummyipsum.com/blog/what-is-deepseek
12. Copilot — https://cheatsheets.dimarco.lu/en/copilot.html · https://universaldigitalassistant.com/guides/microsoft-copilot-review/ · https://aicost.tools/compare/copilot-vs-chatgpt/
13. Codex surfaces — https://aftergradient.com/guides/codex-cli-vs-codex-app · https://chatgpt.vi.ki/codex/history/4
14. Codex capabilities — https://www.aiagentslist.io/agents/openai-codex · https://learn.techwithdarin.com/guides/codex/index.html

*Note: secondary sources (guides/reviews checked Oct–Dec 2026) were used because vendor pages render poorly to text fetch; feature names/plans change monthly — re-verify before building against any single claim. Sangam status from RESUME.md head, repo structure, and customer's Phase 44 laptop retest record; no repo files were edited.*
