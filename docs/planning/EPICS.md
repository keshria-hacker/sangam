# Sangam — Epics, User Stories and Low-Level Design

> One document that answers: *how does Sangam work from starting to ending — welcome → create account → login → chat → everything a user can do inside — and how big is each piece?*

Written 2026-12-18 (fix round 8, base `763f8cdd`). Documentation only; no new features. Sources, read not invented: `docs/planning/requirements/REQ-A…REQ-L`, `docs/planning/FEATURE_TRACEABILITY.json` (**733 requirements: 729 Implemented / 4 Partially implemented / 0 Not implemented**), `ARCHITECTURE.md`, `DESIGN.md`, `README.md`, and the customer end-to-end records `docs/planning/fix7/FIX7-CUSTOMER.md` (journeys **J01–J34**, 48/48 checks), `docs/planning/fix8/FIX8-CUSTOMER.md` (journeys **C01–C35**, 37/37 checks) and `docs/planning/fix9/FIX9-E2E.md` (round 9, 2026-12-18: customer E2E 43/43, white-box 506 GET + 379 mutating routes 0 500s; 56 defect groups + secret-fixture scrub fixed, counts unchanged 729/4/0, owner retest pending) and `docs/planning/fix10/FIX10-E2E.md` (round 10, 2026-12-18: submission demo path 40/40, fresh-login settings-reset defect fixed, counts unchanged 729/4/0, owner retest pending).

## How to read this document

- **Epic** = one big chapter of the user's journey, in the order a user meets it.
- **User story** = one thing a user wants, written *“As a user, I want … so that …”*, numbered `E<epic>-S<story>`.
- **Acceptance criteria** = how we know the story really works (Given/When/Then or a checklist), with the customer-journey evidence id where one exists.
- **LLD notes** = low-level design: the real backend route modules, database tables, tools and frontend modules behind the epic. Counts marked *approx.* are fix-round records, not re-measured for this document.
- **Story points** = relative size/complexity on the Fibonacci scale (1, 2, 3, 5, 8, 13), estimated for the work **already built** — a way to compare epics, not a promise of time. 1 = tiny, 3 = small feature, 5 = solid feature, 8 = large subsystem piece, 13 = very large (a whole surface/engine).
- **Status** is honest: *Implemented*, *Partial* (the 4 real Partials), *engine-dependent* (works when a real engine/key is configured, refuses plainly otherwise), or *not shipped*. No zero-defect claim is made anywhere in this document.

**Totals: 19 epics · 90 user stories · 761 story points.**
(Arithmetic re-verified batch 19: 90 stories, 761 points.)

> Current-state note (2026-12-20, Phase 51 batch 19, HEAD
> `15297c1c`): the desktop app now exists (`desktop/`, own window,
> browser does not open) and the owner confirmed the desktop
> application and chat working — not perfect yet. Phase 51
> (features working perfect first, then full customization) is in
> progress, batches 1–18 merged. Windows install + Search scripts
> (`desktop/install`) are being built in batch 19 and must be
> verified on real Windows. Counts stay 729/4/0 of 733; the dated
> journey evidence below is history, not a current-state claim.

## The journey, start to end

| # | Epic | What the user does | Stories | Points | Status |
|---|---|---|---:|---:|---|
| 1 | Welcome / first open | The first screen is calm and personal, not a login form. | 5 | 29 | Implemented |
| 2 | Create account | A new user creates their own local account in plain words, with no cloud sign-up, and lands straight in Chat ready to work — even with no AI model connected yet. | 4 | 23 | Implemented |
| 3 | Login, session and account security | Returning users sign in quickly and safely; sessions, lockout, two-factor and personal tokens protect the account without getting in the way. | 5 | 27 | Implemented |
| 4 | Chat — the heart | Chat is the pinned home tab and the main way to talk to Sangam: real streaming replies, an expandable Thinking view showing real steps, a clean composer, full history control, attachments and sources. | 10 | 76 | Implemented + Partial (see epic) |
| 5 | Models, providers, local model, Auto and budget | Any brain can power Sangam: cloud providers with my own keys, or a free local model on my own laptop. | 6 | 50 | Implemented |
| 6 | Jarvis agent — tell Sangam, it does it | The heart of the vision: tell Sangam anything and it does it anywhere inside Sangam — opens the right surface itself, does the work visibly, asks approval for sensitive actions, and can undo. | 6 | 58 | Implemented |
| 7 | Voice — two-way, and Sangam tells me | Sangam is two-way: I tell Sangam, and Sangam tells me — speaking replies, reporting what is done, reminding and warning. | 5 | 45 | Implemented + Partial + wake word not shipped |
| 8 | Documents and office | A full office inside Sangam that works with no AI at all: documents, spreadsheets, slides and PDFs I can create by hand, edit, import and export in real office formats — so a weak laptop with no model is still fully useful. | 5 | 55 | Implemented |
| 9 | Design, poster and diagram | Design by hand or by prompt: posters, diagrams and UI prototypes with real exports, measured critique and a no-slop design law (minimal, clean, beginner-friendly). | 4 | 32 | Implemented |
| 10 | Image, audio, video and media | Create and work with media inside Sangam: image generation/editing, voice studio, video/audio tools and multi-step media pipelines — honestly refusing in plain words when no engine/key is configured instead of faking output. | 4 | 37 | Implemented |
| 11 | Code and engineering | Sangam is also an engineering workspace: an agentic coding assistant with approvals and sandboxing, code maps/search, specs-to-tasks, quality checks and security review of my own systems. | 4 | 37 | Implemented |
| 12 | Automation, workflows and night work | A visual, node-based automation builder inside Sangam: hand-build workflows with no AI, let AI draft them (never auto-activated), schedule agent work, and let Sangam work at night and report in the morning. | 4 | 37 | Implemented |
| 13 | Knowledge, RAG, memory and search | Sangam remembers and finds: typed memory, my documents and notes, hybrid search over everything, cited grounded answers, and a knowledge graph with provenance — all owner-scoped. | 5 | 45 | Implemented + Partial (see epic) |
| 14 | Calendar, email, tasks, goals, projects and life | The personal-life layer: calendar, email that never auto-sends, tasks/goals/projects, habits and everyday life records — so Sangam manages my day, not only my prompts. | 4 | 42 | Implemented |
| 15 | Everyday no-AI tools | Dozens of small, exact tools that need no model and no internet: calculator, converters, text tools, dates, money, password and JSON tools — the weak-laptop, no-money guarantee in daily form. | 3 | 26 | Implemented |
| 16 | Mobile QR pairing | Use Sangam on my phone on the same Wi-Fi: opt-in QR pairing with host approval and revocable device tokens — proved on a real phone; mobile layout is first-class, not an afterthought. | 3 | 29 | Implemented |
| 17 | Settings, customization and accessibility | Everything is customizable within honest limits: themes and backgrounds everywhere, chat-box and tab behaviour, language, accessibility — plain language first, depth one click deeper. | 4 | 32 | Implemented |
| 18 | Data, backup, export/import and gateway API | My data is mine: back it up, export and re-import it, and use one Sangam key from other tools against Sangam's models/agents — budget-checked and authenticated. | 4 | 34 | Implemented |
| 19 | Reliability, security and performance (cross-cutting) | The quality floor under every epic: fast, smooth, reliable, secure — fix rounds 1–50 done, Phase 51 premium-perfect depth in progress. | 5 | 47 | Implemented |

In one line: **open → welcome (Namaste + shloka) → create account → login → land in Chat → talk/stream/Think → pick any model or a free local one → tell Sangam and it does it (with approval + undo) → voice both ways → documents/design/media/code → automations and night work → knowledge/memory → calendar/email/life → everyday tools → phone pairing → settings → backup/gateway — all on a reliable, secure, fast floor.**

## Honest gaps (read this before believing anything above)

- **4 Partial requirements stay Partial:** SG-0095 project-ownership tab/data boundaries (Epic 13, by re-decision), SG-0184 automatic response-format selection and SG-0189 automatic explanation-depth (Epic 4, need live-provider runs), SG-0676 real-time two-way voice (Epic 7, needs a live real-time voice engine).
- **Wake word is not shipped** (proved in lab only, never faked). Voice/image/video *generation* needs a real engine/key — plain refusals are verified, generation without an engine is not claimed. Grounded-answer composition needs a model.
- **Live legs unexercised here:** real cloud providers, real mailbox, real engines and full QR lifecycle in this VM (virtual adapters only; QR was owner-proved on a real phone 2026-12-16). The owner confirmed the desktop application and chat working on Windows (2026-12-20); installer/Windows Search/uninstall and full desktop journeys still need real-Windows verification.
- **No single-file whole-workspace export** — settings+chats export together; artifacts/calendar/memory use their own exports and backups.
- **Not built, by owner decision:** voice cloning, FaceSwap, own-app analytics, OS tweaking (flagged decisions); all-Indian-languages expansion held (foundation landed); ~~packaging / separate desktop-app form waits~~ — superseded: the desktop shell exists and the owner confirmed it working (2026-12-20); packaging/ZIP still only on his fresh word.
- The 733 traceability rows were sampled by customer-journey family (J01–J34, C01–C35), not each re-run individually. The owner's laptop/phone retest after a push he instructs is the real proof; fix work after Phase 50 is local until he says push.

## Epic 1 — Welcome / first open  ·  5 stories · 29 points

**Goal (plain words).** The first screen is calm and personal, not a login form. A new person sees who Sangam is, feels welcomed, and only then moves to creating an account.

**Customer evidence.** FIX7 J01–J02, J06; FIX8 C01–C02, C29–C30 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E1-S1 · 8 points · Implemented

As a user, I want to see a pure welcome screen first — chalk artwork (Sri Krishna teaching the Bhagavad Gita as the locked heart image, with an empty chalk background by default and God images as a secondary Devotional option), a Namaste greeting and a daily shloka — so that opening Sangam feels like entering my own place, not a generic tool.

Acceptance criteria:
- Given a first open, when Sangam loads, then the welcome (artwork, Namaste, shloka) shows before any login form
- No warning flood or raw errors on first open (one calm banner at most)

### E1-S2 · 3 points · Implemented

As a user, I want to click / press Enter once to move from welcome to sign-in or create-account, so that I am never stuck guessing what to do next.

Acceptance criteria:
- Given the welcome stage, when I activate Begin/Enter, then the sign-in stage appears and focus moves with it
- Enter on the welcome stage means Begin, never a form submit

### E1-S3 · 5 points · Implemented

As a user, I want to choose my welcome language and have it carried into my account, so that Sangam speaks to me in my language from the start.

Acceptance criteria:
- Given a language choice on welcome, when I create the account, then that choice is carried into the account settings

### E1-S4 · 5 points · Implemented

As a user, I want to have the background/theme look right on desktop and on a phone, with artwork auto-sized, so that it never looks broken or stretched.

Acceptance criteria:
- Desktop and 390px mobile opens show no overflow and no page errors
- Light Paper theme is the default, matching the artwork

### E1-S5 · 8 points · Implemented

As a user, I want to start Sangam reliably — the launcher waits for the backend and opens the app by itself — so that a cold start does not look like a crash.

Acceptance criteria:
- Given a cold start, when the backend is ready, then the app opens healthy
- Windows start path checked statically (FIX8 C34–C35); owner's laptop retest is the real proof

**LLD notes.** Frontend `mainfiles/frontend/js/features/auth/welcome.js` + `auth.js` (welcome stage before sign-in stage, shell made `inert` behind it); artwork under `mainfiles/frontend/assets/welcome/` (optimized copies); theme tokens in frontend CSS (Paper light default / Ink dark). No account or model is needed for this screen.

## Epic 2 — Create account  ·  4 stories · 23 points

**Goal (plain words).** A new user creates their own local account in plain words, with no cloud sign-up, and lands straight in Chat ready to work — even with no AI model connected yet.

**Customer evidence.** FIX7 J02, J07; FIX8 C02, C04 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E2-S1 · 5 points · Implemented

As a user, I want to create an account with a username and password in plain language, so that my work is mine and separate from anyone else's.

Acceptance criteria:
- Given the create-account form, when I submit valid details, then the account is created and I land in Chat (the pinned home tab)
- Invalid input gets a plain-words message, never a raw error or a 500

### E2-S2 · 8 points · Implemented

As a user, I want to use Sangam immediately after creating the account, even with no AI provider or key yet, so that a no-money user is never blocked at the door.

Acceptance criteria:
- Given no model/key, when I open Chat and the no-AI tools, then documents/sheets/slides/diagrams/automations still work
- Chat with no model answers in plain words, not a raw error

### E2-S3 · 5 points · Implemented

As a user, I want to have my password stored safely (hashed, never plain), so that my account is protected even on my own machine.

Acceptance criteria:
- Passwords are scrypt-hashed at rest
- Secrets never appear in logs or exports (sentinel-secret sweep, FIX8 C31)

### E2-S4 · 5 points · Implemented

As a user, I want to recover access if I forget my password through a forgot/reset flow, so that I am not locked out of my own work forever.

Acceptance criteria:
- Forgot/reset flow exists and its token is not reachable by an unauthenticated LAN caller (fixed in fix rounds)

**LLD notes.** Backend `mainfiles/backend/auth.py` (register, scrypt password hashing); tables `users`/`auth_sessions` family (188 tables total in the app); frontend `features/auth/auth.js`. Owner-scoped data from day one: every later record belongs to this account.

## Epic 3 — Login, session and account security  ·  5 stories · 27 points

**Goal (plain words).** Returning users sign in quickly and safely; sessions, lockout, two-factor and personal tokens protect the account without getting in the way.

**Customer evidence.** FIX7 J06–J07, J25; FIX8 C04, C26–C27, C31–C32 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E3-S1 · 5 points · Implemented

As a user, I want to sign in and stay signed in across restarts, with my account and work intact, so that Sangam remembers me like a personal app should.

Acceptance criteria:
- Given a filled database, when Sangam restarts, then account and work are intact (J25)
- 15 protected GETs all return 401 without a session (C26)

### E3-S2 · 3 points · Implemented

As a user, I want to be protected by login lockout after repeated wrong passwords, so that guessing attacks fail.

Acceptance criteria:
- Repeated failures trigger lockout; messages stay plain

### E3-S3 · 8 points · Implemented

As a user, I want to turn on TOTP two-factor authentication and personal API tokens, so that I can secure the account and connect my own tools safely.

Acceptance criteria:
- TOTP 2FA and personal access tokens are supported; tokens are hashed/encrypted at rest as applicable

### E3-S4 · 3 points · Implemented

As a user, I want to sign out cleanly, so that the next person on this machine cannot see my work.

Acceptance criteria:
- Logout ends the session; logout does not unpair a paired phone (that is revoked separately)

### E3-S5 · 8 points · Implemented

As a user, I want to trust that malformed or hostile requests get plain 4xx answers, never crashes or leaked secrets, so that the app stays safe and calm.

Acceptance criteria:
- 9 malformed requests all plain 4xx, never 500 (C27)
- Sentinel secret absent from all 118 probed responses and the server log (C31–C32)

**LLD notes.** Backend `auth.py` (login/logout, sessions, CSRF, login lockout), `api_routes/account_security_routes.py`, `security_routes.py`; tables `auth_sessions`, `agent_approvals`, `security_*` family. Protected routes return plain 401 without a session.

## Epic 4 — Chat — the heart  ·  10 stories · 76 points

**Goal (plain words).** Chat is the pinned home tab and the main way to talk to Sangam: real streaming replies, an expandable Thinking view showing real steps, a clean composer, full history control, attachments and sources. This is priority #1 and is benchmarked honestly against the best chat apps.

**Customer evidence.** FIX7 J04–J05, J26–J27, J33–J34; FIX8 C03 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E4-S1 · 13 points · Implemented

As a user, I want to send a message and watch the reply stream in word by word, so that I never stare at a blank screen wondering if it is working.

Acceptance criteria:
- Given a working model, when I send a message, then tokens stream into the UI live (J26)
- A completed stream with no visible reply is classified and explained, never saved blank

### E4-S2 · 8 points · Implemented

As a user, I want to click Thinking and see the real steps Sangam is taking expand, so that I can trust what it is actually doing — never fake reasoning.

Acceptance criteria:
- Given a reply in progress, when I expand Thinking, then real activity steps are shown (J27)

### E4-S3 · 8 points · Implemented

As a user, I want to write in a clean, compact composer (attach, model, modes, voice, send) that never loses my typed prompt, so that a failure or reload never eats my words.

Acceptance criteria:
- Draft is preserved on failure/reload and cleared only on success
- Composer stays compact on desktop and mobile; the More menu is compact, not a third of the screen

### E4-S4 · 8 points · Implemented

As a user, I want to see my chat history grouped by date, search it, rename, delete and reopen chats, so that nothing I discussed is lost.

Acceptance criteria:
- History is searchable by text (J33)
- Chats survive restart (J25)

### E4-S5 · 8 points · Implemented

As a user, I want to edit my message, regenerate a reply, and branch a conversation, so that I can explore a different direction without destroying the original.

Acceptance criteria:
- Edit/regenerate/branch keep the original path available

### E4-S6 · 5 points · Implemented

As a user, I want to start a temporary chat that is not saved, so that a private one-off question leaves no history.

Acceptance criteria:
- Temporary chats are not persisted to history

### E4-S7 · 8 points · Implemented

As a user, I want to attach files and images to a message and ask about them, so that Sangam can work with my real material.

Acceptance criteria:
- Attachments are extracted/validated; dangerous file types are refused plainly (C20)

### E4-S8 · 8 points · Implemented

As a user, I want to see sources/citations when Sangam uses web search or my documents, and an honest abstention when evidence is thin, so that I can verify answers.

Acceptance criteria:
- Cited answers or plain abstention/refusal — never fabricated citations (C19)

### E4-S9 · 5 points · Partial — SG-0184

As a user, I want to have Sangam automatically pick the best response format for my question.

Acceptance criteria:
- Needs live-provider runs to prove; stays Partial honestly, not claimed from fixtures

### E4-S10 · 5 points · Partial — SG-0189

As a user, I want to have Sangam automatically adjust explanation depth for difficult questions.

Acceptance criteria:
- Needs live-provider runs to prove; stays Partial honestly

**LLD notes.** Backend `api_routes/chat_stream_routes.py` (SSE pipeline, canonical `response_event` protocol), `chats_routes.py`, `chat_share_routes.py`; tables `chats`, `chat_reply_failures`, `chat_shares` family. Frontend `features/chat/`, `features/composer/` (popovers, slash commands). Provider facade `backend/llm.py`.

## Epic 5 — Models, providers, local model, Auto and budget  ·  6 stories · 50 points

**Goal (plain words).** Any brain can power Sangam: cloud providers with my own keys, or a free local model on my own laptop. Sangam routes, falls back, compares and watches the budget so I never get a surprise bill or a dead end.

**Customer evidence.** FIX7 J34; FIX8 C05, C25 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E5-S1 · 8 points · Implemented

As a user, I want to add a provider API key once inside Sangam (saved encrypted, never shown back), so that I can use cloud models without editing config files.

Acceptance criteria:
- Given a saved key, when providers are listed, then the key is never echoed (C05)

### E5-S2 · 13 points · Implemented

As a user, I want to use a free local model (Ollama) with no money and no key, warmed up so a simple 'hi' is fast, so that Sangam works fully offline-capable for a no-money user.

Acceptance criteria:
- Local mini model answers through Sangam's stream (J34)
- Warm first reply is sub-second to seconds-scale here; cold first reply is honestly still seconds-scale and the owner's laptop retest is the proof — not claimed perfect

### E5-S3 · 8 points · Implemented

As a user, I want to let Auto/routing pick a suitable model and fall back when one fails, so that a provider outage does not stop my work.

Acceptance criteria:
- Keyword routing, model chains/combos and capability-aware selection exist; failures fall back or explain plainly

### E5-S4 · 8 points · Implemented

As a user, I want to compare models side by side and vote in an Arena, so that I can choose the best brain for my work with evidence.

Acceptance criteria:
- Parallel comparison with voting/leaderboard (compare/arena routes)

### E5-S5 · 8 points · Implemented

As a user, I want to set soft and hard daily/monthly spend caps with a usage ledger, so that Sangam can never silently spend my money.

Acceptance criteria:
- Budget reservations are atomic; caps are checked before spend, including through the gateway (C25)

### E5-S6 · 5 points · Implemented

As a user, I want to switch models mid-conversation, so that I can use a fast model for chat and a strong model for hard work in one thread.

Acceptance criteria:
- Model picker works per chat/turn without losing history

**LLD notes.** Backend `providers_routes.py`, `models_routes.py`, `routing_routes.py`, `budget_routes.py`, `compare_routes.py`; provider facade `llm.py`, local model via Ollama auto-detection/auto-start and warm-up/preload. Tables `account_budgets`, `budget_reservations`, `arena_results`. Keys encrypted at rest, never echoed.

## Epic 6 — Jarvis agent — tell Sangam, it does it  ·  6 stories · 58 points

**Goal (plain words).** The heart of the vision: tell Sangam anything and it does it anywhere inside Sangam — opens the right surface itself, does the work visibly, asks approval for sensitive actions, and can undo. Any capable model can drive it, not only one vendor's.

**Customer evidence.** FIX7 J18, J28–J32; FIX8 C14 (builder leg) (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E6-S1 · 13 points · Implemented

As a user, I want to ask in plain words — 'make a sheet', 'create slides', 'set a daily automation', 'open Calendar' — and have Sangam open the surface and do it visibly, so that I do not need to learn menus.

Acceptance criteria:
- Note/sheet/slides/automation/open-surface from a prompt, visibly completed and really stored (J28, J30)
- Instant no-model commands (time, open surface, what-needs-me) work with no model at all (J18)

### E6-S2 · 8 points · Implemented

As a user, I want to watch what the agent is doing step by step (tool activity), so that automation is never a black box.

Acceptance criteria:
- Tool calls/results are shown live; invalid tool results are treated as errors, never shown as success

### E6-S3 · 8 points · Implemented

As a user, I want to approve or reject sensitive actions (delete, publish, spend) before they happen, so that the agent can never harm my work or wallet on its own.

Acceptance criteria:
- Approval gate on delete/publish/spend; AI-drafted automations never auto-activate (J31); email never auto-sends

### E6-S4 · 8 points · Implemented

As a user, I want to undo what the agent did from a persistent undo journal, so that any mistake is reversible.

Acceptance criteria:
- Journal lists actions and undo-last works (J32)

### E6-S5 · 13 points · Implemented

As a user, I want to create my own custom agents and multi-agent teams with tools, budgets and run history, so that specialists can work for me in parallel.

Acceptance criteria:
- Agent Hub + Teams with per-expert streaming, steering and async approvals

### E6-S6 · 8 points · Implemented

As a user, I want to have any capable model drive every Sangam feature live from a prompt, so that I am never locked to one provider.

Acceptance criteria:
- Tool calling is model-agnostic; a tool-less model is refused plainly with guidance instead of failing silently

**LLD notes.** 94 agent tools (`backend/tools/registry.py`, `builtin.py`, `feature_tools.py`, executor with result-schema validation and fallbacks); agent runtime with per-turn tool selection; tables `agent_runs`, `agent_approvals`, undo journal. Frontend `features/agents/`, `features/approvals/`, activity/inspector surfaces. Approval gate on delete/publish/spend; email has no send tool.

## Epic 7 — Voice — two-way, and Sangam tells me  ·  5 stories · 45 points

**Goal (plain words).** Sangam is two-way: I tell Sangam, and Sangam tells me — speaking replies, reporting what is done, reminding and warning. Voice goes through the same tools as typing.

**Customer evidence.** FIX7 J16–J19, J33 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E7-S1 · 8 points · Implemented

As a user, I want to speak to Sangam and hear spoken answers, with voice able to use the same tools as chat, so that hands-free work is real work.

Acceptance criteria:
- Voice-to-tool spoken answers exist; with no engine configured, TTS refuses plainly — no fake audio (J19)

### E7-S2 · 8 points · Implemented

As a user, I want to have Sangam proactively tell me what needs me — briefing, reminders, warnings, morning report — so that I do not have to remember to ask.

Acceptance criteria:
- Today briefing answers with no model (J16); what-needs-me + collect work (J17, J33)

### E7-S3 · 8 points · Implemented

As a user, I want to dictate and transcribe recordings with summaries, so that meetings and voice notes become usable text.

Acceptance criteria:
- Transcript summary works (C12); staged recording summarization exists

### E7-S4 · 13 points · Partial — SG-0676

As a user, I want to hold a real-time two-way voice conversation where supported.

Acceptance criteria:
- Needs a live real-time voice engine; not implemented and not faked

### E7-S5 · 8 points · Not shipped (honest gap)

As a user, I want to wake Sangam with a wake word.

Acceptance criteria:
- Proved in lab only; deliberately not shipped or faked — push-to-talk/typed entry is the honest path today

**LLD notes.** Backend `api_routes/voice_routes.py`; local-first TTS/STT with pluggable engines, deterministic local VAD, audio-language detection; telling engine + `features/telling/`, `features/voice/`, notifications. Tables `briefing_deliveries`, `gotify_channels` family.

## Epic 8 — Documents and office  ·  5 stories · 55 points

**Goal (plain words).** A full office inside Sangam that works with no AI at all: documents, spreadsheets, slides and PDFs I can create by hand, edit, import and export in real office formats — so a weak laptop with no model is still fully useful.

**Customer evidence.** FIX7 J08–J09; FIX8 C06–C09 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E8-S1 · 13 points · Implemented

As a user, I want to create and edit a document with templates (letter, leave, notice, resume) and version history, then export DOCX/ODT/PDF/HTML/Markdown/text, so that my writing is real office output.

Acceptance criteria:
- Real office bytes on export, no AI needed (J08–J09, C06)
- Exported HTML carries no live script/onerror/javascript: links (C08)

### E8-S2 · 13 points · Implemented

As a user, I want to build a spreadsheet with formulas, charts, freeze panes, sort/filter and templates, import CSV/Excel and export XLSX/ODS/CSV/PDF, so that marks/budget/inventory work is done inside Sangam.

Acceptance criteria:
- CSV-in → XLSX-out round-trip; junk XLSX refused plainly (C07)
- Formula cells are neutralised on CSV export (C09)

### E8-S3 · 13 points · Implemented

As a user, I want to make slides in a drag editor with Present mode, speaker notes and a printable handout, export PPTX/ODP/PDF, so that I can present without other software.

Acceptance criteria:
- Slides create + export verified with no AI (C06)

### E8-S4 · 8 points · Implemented

As a user, I want to open and work with PDFs and uploaded office files (extract, summarise, convert), so that Sangam is my one place for files.

Acceptance criteria:
- Document upload + text extraction (PDF/DOCX/XLSX/code); dangerous types refused plainly (C20)

### E8-S5 · 8 points · Implemented

As a user, I want to ask the agent to draft or fix a document/sheet/slides for me and edit the result by hand, so that AI help and manual control combine.

Acceptance criteria:
- Agent-created sheet/slides are real stored artifacts I can open and edit (J30)

**LLD notes.** Create Hub typed artifacts with version history (`artifacts_routes.py`, tables `artifacts`, `artifact_versions`); document/spreadsheet/slide editors in `features/create/`; import/export incl. DOCX/XLSX/PPTX/PDF and LibreOffice ODT/ODS/ODP both ways; formula engine with Excel-compatible functions.

## Epic 9 — Design, poster and diagram  ·  4 stories · 32 points

**Goal (plain words).** Design by hand or by prompt: posters, diagrams and UI prototypes with real exports, measured critique and a no-slop design law (minimal, clean, beginner-friendly).

**Customer evidence.** FIX7 J08, J10; FIX8 C10–C11 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E9-S1 · 8 points · Implemented

As a user, I want to design a poster by hand on a canvas and download PNG/JPG/SVG, so that event/college posters need no other app.

Acceptance criteria:
- SVG + PNG export bytes verified; script text escaped; bad design refused plainly (C10, J10)

### E9-S2 · 8 points · Implemented

As a user, I want to create diagrams (flowchart and other types) from a typed model or Mermaid import and export SVG, so that project diagrams are accurate, not pictures of text.

Acceptance criteria:
- Mermaid import → SVG export; type catalogue listed (C11)

### E9-S3 · 8 points · Implemented

As a user, I want to generate a UI prototype/design with a sandboxed live preview and measured critique, so that I can see and refine a design before building it.

Acceptance criteria:
- Design generation with sandboxed preview; design-guide import/lint/token export exist

### E9-S4 · 8 points · Implemented

As a user, I want to trust the design law — minimal, clean, no AI slop, plain language first, developer depth one click deeper — on every screen, so that Sangam always feels calm and professional.

Acceptance criteria:
- UI/UX/accessibility fix scope applied every screen desktop+mobile; contrast measured WCAG AA in both themes

**LLD notes.** Backend `posters_routes.py`, `diagrams_routes.py`, `figures_routes.py`; tables `design_projects`, `diagram_brands`; frontend `features/design/`, `features/create/`. Typed diagram IR with verifier; sandboxed design preview.

## Epic 10 — Image, audio, video and media  ·  4 stories · 37 points

**Goal (plain words).** Create and work with media inside Sangam: image generation/editing, voice studio, video/audio tools and multi-step media pipelines — honestly refusing in plain words when no engine/key is configured instead of faking output.

**Customer evidence.** FIX7 J20–J21; FIX8 C12 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E10-S1 · 13 points · Implemented (engine-dependent)

As a user, I want to generate images with style presets and edit them (vary/upscale/inpaint/describe) when an engine is configured, so that visuals are created where I work.

Acceptance criteria:
- With no engine, generation refuses plainly (503), never a fake image (J20, C12); generation itself needs a real engine/key and is not claimed without one

### E10-S2 · 8 points · Implemented

As a user, I want to analyse an image locally (structure/facts) and do small mapped edits with no engine, so that basic image work always works.

Acceptance criteria:
- Local image analyze works; junk input refused plainly (C12)

### E10-S3 · 8 points · Implemented (engine-dependent)

As a user, I want to use the voice studio — chunked TTS, audiobook, dubbing — when an engine is configured, so that text becomes listenable audio.

Acceptance criteria:
- Status is honest configured/not-configured (J21); no fake audio without an engine (J19)

### E10-S4 · 8 points · Implemented

As a user, I want to work with video/audio: upload, probe, frames, summaries and media jobs, so that media is understood inside Sangam.

Acceptance criteria:
- Video upload/probe/frame inventory and transcript summary work (C12); open-ended visual interpretation needs a live vision provider and is not claimed

**LLD notes.** Backend `image_routes.py`, `media_routes.py`, `media_jobs_routes.py`, `media_pipeline_routes.py`, `motion_routes.py`; `backend/vision/` deterministic local analysis; tables `chat_generated_media` family. Pluggable generation engines.

## Epic 11 — Code and engineering  ·  4 stories · 37 points

**Goal (plain words).** Sangam is also an engineering workspace: an agentic coding assistant with approvals and sandboxing, code maps/search, specs-to-tasks, quality checks and security review of my own systems.

**Customer evidence.** FIX8 C13; FIX7 J08 (code leg) (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E11-S1 · 13 points · Implemented

As a user, I want to ask the code agent to write/edit/run code with my approval on risky steps, in a per-run sandbox with a verify exit gate, so that coding help is powerful but controlled.

Acceptance criteria:
- Sandbox prints result; unsafe imports refused plainly (C13)
- Write/edit/run go through approvals

### E11-S2 · 8 points · Implemented

As a user, I want to explore a codebase with a code map and symbol search, so that I understand before I change.

Acceptance criteria:
- AST code graph + BM25 symbol search; blast-radius analysis exists

### E11-S3 · 8 points · Implemented

As a user, I want to turn a spec into tasks and run an engineering chain (spec → plan → build → verify), so that big work is structured.

Acceptance criteria:
- Spec build/to-task and engineering chain routes exist

### E11-S4 · 8 points · Implemented

As a user, I want to run quality and own-system security checks behind hard scopes and per-run approval, so that I can verify my own software safely.

Acceptance criteria:
- Quality preview/loop and scoped security runs; autonomous exploitation is never built

**LLD notes.** Backend `code_agent_routes.py`, `code_graph_routes.py`, `engineering_routes.py`, `spec_routes.py`, `spec_workflow_routes.py`, `quality_routes.py`, `security_review_routes.py`; `code_agent.py`, `code_graph.py` (AST). Frontend `features/code-agent/`. Tables `engineering_pipelines`, `engineering_stages`.

## Epic 12 — Automation, workflows and night work  ·  4 stories · 37 points

**Goal (plain words).** A visual, node-based automation builder inside Sangam: hand-build workflows with no AI, let AI draft them (never auto-activated), schedule agent work, and let Sangam work at night and report in the morning.

**Customer evidence.** FIX7 J11–J12, J31; FIX8 C14 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E12-S1 · 13 points · Implemented

As a user, I want to build a workflow by hand from a grouped, searchable step palette on a DAG canvas — triggers, conditions, human-input pause/resume, retries, rescue paths — with no AI needed, so that automation is mine to control.

Acceptance criteria:
- Builder create+run verified; cycle and bad trigger refused plainly (C14)
- Run history inspection + re-run from a step; export/import scrubs credentials

### E12-S2 · 8 points · Implemented

As a user, I want to ask AI to draft an automation from plain language and review it before it ever runs, so that AI help can never switch something on behind my back.

Acceptance criteria:
- AI-drafted automation is created paused, never auto-on (J11, J31)

### E12-S3 · 8 points · Implemented

As a user, I want to schedule automations and check-first jobs that only call a model when something changed, so that routine work happens without wasting money.

Acceptance criteria:
- Scheduled agent tasks/chat messages; check-first automations exist

### E12-S4 · 8 points · Implemented

As a user, I want to queue night work and read a morning report, so that Sangam works while I sleep and tells me what it did.

Acceptance criteria:
- Night queue + morning report; quota-aware handoff recorded in requirements (REQ-I)

**LLD notes.** Backend `automations_routes.py`, `workflows_routes.py`, `automation_integrations_routes.py`, `durable_tasks_routes.py`; tables `automations`, `automation_runs`, `durable_tasks`. Frontend `features/automations/`, `features/workflows/`, `features/night/`. 47-step palette (46 engine step types + subgraph), DAG canvas, templates start paused.

## Epic 13 — Knowledge, RAG, memory and search  ·  5 stories · 45 points

**Goal (plain words).** Sangam remembers and finds: typed memory, my documents and notes, hybrid search over everything, cited grounded answers, and a knowledge graph with provenance — all owner-scoped.

**Customer evidence.** FIX7 J15, J33; FIX8 C18–C19 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E13-S1 · 8 points · Implemented

As a user, I want to have Sangam remember facts about me and my work (typed memory) and recall them in later chats, so that I do not repeat myself.

Acceptance criteria:
- Memory is searchable by its text (C18); recall is owner-scoped

### E13-S2 · 13 points · Implemented

As a user, I want to upload documents/notes and ask questions answered from them with citations (RAG), so that answers come from my material, not guesses.

Acceptance criteria:
- Uploaded file searchable by its text (C18)
- Grounded answer cites, abstains, or refuses plainly with no model — never fabricates (C19)

### E13-S3 · 8 points · Implemented

As a user, I want to search everything — chats, notes, files, memory — from one place, so that finding is faster than filing.

Acceptance criteria:
- Quick-note found by its text (J15, after fix); chat history searchable (J33)

### E13-S4 · 8 points · Implemented

As a user, I want to see a knowledge graph of memories, docs, code and chats with provenance, so that I can see how my knowledge connects and where it came from.

Acceptance criteria:
- Unified graph with provenance (`/knowledge/graph`)

### E13-S5 · 8 points · Partial — SG-0095

As a user, I want to keep project knowledge boundaries correct — a project's tabs/data stay consistent with project ownership.

Acceptance criteria:
- Stays Partial by re-decision; recorded honestly rather than claimed complete

**LLD notes.** Backend `knowledge_routes.py`, `memory_routes.py`, `memory_v2_routes.py`, `memory_research_routes.py`, `notebooks_routes.py`; `knowledge_graph.py`; hybrid retrieval (vector + BM25, corrective loop). Tables include memory/observation family. Frontend `features/knowledge/`, `features/library/`.

## Epic 14 — Calendar, email, tasks, goals, projects and life  ·  4 stories · 42 points

**Goal (plain words).** The personal-life layer: calendar, email that never auto-sends, tasks/goals/projects, habits and everyday life records — so Sangam manages my day, not only my prompts.

**Customer evidence.** FIX7 J13–J14; FIX8 C15–C17, C22 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E14-S1 · 13 points · Implemented

As a user, I want to manage calendar events with recurrence, reminders, iCal import/export and CalDAV sync, so that my schedule lives in Sangam and round-trips safely.

Acceptance criteria:
- Weekly recurrence stored; iCal escaped, RRULE present, re-importing Sangam's own export dedupes (C15, after fix)
- Bad timezone / end-before-start refused plainly (C16)

### E14-S2 · 13 points · Implemented

As a user, I want to read and triage email (IMAP), save reply drafts, and always confirm before sending — email never auto-sends and never fake-sends, so that I stay in control of my words.

Acceptance criteria:
- No account → honest state; draft saves; send needs confirmation (J14, C17)
- Bad address refused plainly; live mailbox leg needs a real account and is not claimed without one

### E14-S3 · 8 points · Implemented

As a user, I want to track goals, tasks and projects with milestones, linked sources and export, so that long work stays organised and resumable.

Acceptance criteria:
- Goal+task and project export verified (C22)

### E14-S4 · 8 points · Implemented

As a user, I want to record life data — expenses, habits with check-ins — and export it, so that daily life is tracked in the same place.

Acceptance criteria:
- Life expense + export and habit create+check verified (C21–C22)

**LLD notes.** Backend `calendar_routes.py`, `email_routes.py`, `goals_routes.py`, `projects_routes.py`, `life_routes.py`, `deferred_routes.py` (quick notes/habits); tables `calendar_events`, `caldav_accounts`, `email_accounts`, `email_drafts`, `goals`, `habits`, `habit_checkins`. Frontend `features/calendar/`, `features/email/`, `features/work/`.

## Epic 15 — Everyday no-AI tools  ·  3 stories · 26 points

**Goal (plain words).** Dozens of small, exact tools that need no model and no internet: calculator, converters, text tools, dates, money, password and JSON tools — the weak-laptop, no-money guarantee in daily form.

**Customer evidence.** FIX8 C21; FIX7 J08, J16, J18 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E15-S1 · 8 points · Implemented

As a user, I want to use calculator, unit/money conversion, text counting, date math, password generation and JSON tidying with exact correct answers and no AI, so that small jobs are instant and free.

Acceptance criteria:
- All verified correct; calculator code-injection refused plainly (C21)

### E15-S2 · 5 points · Implemented

As a user, I want to get instant answers (time, briefing, what-needs-me) with no model, so that Sangam is useful the second it opens.

Acceptance criteria:
- Instant commands and briefing pass with no model (J16, J18)

### E15-S3 · 13 points · Implemented

As a user, I want to do core work — documents, sheets, slides, diagrams, automations, calendar — fully with no AI provider at all, so that Sangam is never useless without a key.

Acceptance criteria:
- No-AI create+export across office/diagram/code verified (J08, C06, C14)

**LLD notes.** Backend `everyday_routes.py` (+ deferred tools); deterministic local computation only, injection-safe. Frontend tool surfaces in the tab picker / Create and Work destinations.

## Epic 16 — Mobile QR pairing  ·  3 stories · 29 points

**Goal (plain words).** Use Sangam on my phone on the same Wi-Fi: opt-in QR pairing with host approval and revocable device tokens — proved on a real phone; mobile layout is first-class, not an afterthought.

**Customer evidence.** FIX7 J06, J23–J24; FIX8 C30 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E16-S1 · 13 points · Implemented

As a user, I want to pair my phone by scanning a QR code on the same Wi-Fi and approve it on the host, so that Sangam follows me around the house.

Acceptance criteria:
- Full lifecycle owner-proved on a real phone (2026-12-16); in the test VM only virtual adapters exist, so the plain 'phone cannot reach those addresses' refusal is the honest result there (J24)

### E16-S2 · 8 points · Implemented

As a user, I want to have pairing off and safe by default, and revoke a device any time, so that my workspace is never open to the network by accident.

Acceptance criteria:
- LAN off refuses plainly (J23); device tokens are revocable

### E16-S3 · 8 points · Implemented

As a user, I want to use key surfaces comfortably on a 390px phone with no overflow, so that mobile is a real way to use Sangam.

Acceptance criteria:
- Sign-in + key tabs clean on mobile, filled data included (J06, C30); mobile quality/latency on the owner's phone is his retest, not claimed perfect here

**LLD notes.** Backend `devices_routes.py` + LAN gate (opt-in, host approval, device tokens, TLS optional); QR carries the best-ranked real LAN address, never loopback; pairing refuses plainly with steps when provably unreachable. Frontend responsive shell (390px verified).

## Epic 17 — Settings, customization and accessibility  ·  4 stories · 32 points

**Goal (plain words).** Everything is customizable within honest limits: themes and backgrounds everywhere, chat-box and tab behaviour, language, accessibility — plain language first, depth one click deeper. Literal '100% customizable' is not claimed.

**Customer evidence.** FIX7 J03, J22; FIX8 C23, C29–C30 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E17-S1 · 8 points · Implemented

As a user, I want to change theme/background and have it apply everywhere (not only chat) and persist, so that Sangam looks like mine on every screen.

Acceptance criteria:
- Theme persists; invalid theme refused and old value kept (J22, C23)
- Paper/Ink/system/high-contrast/OLED themes; transparent tab bar by default

### E17-S2 · 8 points · Implemented

As a user, I want to customize the chat box, tabs and layout (browser-style tabs, right-side artifact panel, compact sidebar), so that my workspace fits how I work.

Acceptance criteria:
- All 21 probed tabs open clean desktop+mobile with filled data (J03, C29–C30); 30 feature tabs in the picker per README

### E17-S3 · 8 points · Implemented

As a user, I want to use Sangam accessibly — keyboard paths, focus management, WCAG AA contrast, comfortable hit areas — so that it is usable by beginners and developers alike.

Acceptance criteria:
- Contrast measured AA in both themes; focus lives with the stage on welcome/sign-in

### E17-S4 · 8 points · Implemented (foundation); expansion held

As a user, I want to choose my language (22 scheduled languages plus English: 12 scheduled languages and English translate the full core catalogue, the other 10 carry a core pack), so that Sangam meets me in my language; full all-Indian-languages expansion is held by owner decision, not forgotten.

Acceptance criteria:
- Foundation landed; expansion parked until the owner reopens it — recorded, not claimed complete

**LLD notes.** Backend `settings_routes.py`, `preferences_routes.py`, `features_routes.py`; ~181 settings (approx., fix-round count); frontend `features/settings/`, `features/sidebar/`, `features/tabs/`, shared `settings_schema.js`. Sidebar keeps only New chat + Search + profile, every removed destination keeping a surviving path.

## Epic 18 — Data, backup, export/import and gateway API  ·  4 stories · 34 points

**Goal (plain words).** My data is mine: back it up, export and re-import it, and use one Sangam key from other tools against Sangam's models/agents — budget-checked and authenticated.

**Customer evidence.** FIX8 C24–C25, C28 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E18-S1 · 8 points · Implemented

As a user, I want to back up my data and see backup history, so that a disk failure does not erase my work.

Acceptance criteria:
- Backup runs and lists (C24)

### E18-S2 · 8 points · Implemented

As a user, I want to export my data and re-import it round-trip, with no secrets inside the export, so that I can move machines safely.

Acceptance criteria:
- Data export→import round-trips; no sentinel secret in export (C24)
- Honest limit: data export carries settings+chats; artifacts/calendar/memory move via their own exports and backups — there is no single-file whole-workspace export

### E18-S3 · 13 points · Implemented

As a user, I want to use one Sangam key + base URL from other tools (OpenAI/Anthropic/Gemini-shaped APIs) over Sangam models/agents/combos, budget-checked, so that keys are added once and reused everywhere.

Acceptance criteria:
- `/v1/models` and chat require the Sangam key — plain 401 for external tools, not CSRF/500 (C25)
- OpenAPI served (2,374 paths in FIX8 probe, C28)

### E18-S4 · 5 points · Implemented

As a user, I want to see proof/egress ledgers of what was claimed and sent where, so that Sangam's outward actions are auditable.

Acceptance criteria:
- Proof Ledger and Egress Ledger record chat turns; other network paths catalogued

**LLD notes.** Backend `gateway_routes.py`, `gateway_v1_routes.py` (`/v1/models`, `/v1/chat/completions`, `/v1/embeddings`, `/v1/responses`, `/v1/messages` + count_tokens, `/v1beta/models…`), backup/data routes; tables `backup_runs`, `egress_events`, Proof/Egress ledgers. PAT-auth, budget-checked.

## Epic 19 — Reliability, security and performance (cross-cutting)  ·  5 stories · 47 points

**Goal (plain words).** The quality floor under every epic: fast, smooth, reliable, secure — fix-only rounds until the owner says next phase. No zero-defect claim is made; the owner's laptop/phone retest after a push he instructs is the real proof.

**Customer evidence.** FIX7 J01, J25, J29; FIX8 C01, C26–C32 (FIX7 = `docs/planning/fix7/FIX7-CUSTOMER.md`, FIX8 = `docs/planning/fix8/FIX8-CUSTOMER.md`).

### E19-S1 · 13 points · Implemented

As a user, I want to open Sangam fast and calm — healthy startup, no warning flood, small first load, minimal layout shift — so that it feels like a finished product.

Acceptance criteria:
- Startup healthy in probe (C01); first-load and layout-shift numbers recorded in fix rounds — measured here, owner's laptop is the proof

### E19-S2 · 13 points · Implemented

As a user, I want to trust that secrets never leak — keys encrypted at rest, scrubbed from logs/exports/errors, host/CSP hardening — so that using Sangam never exposes me.

Acceptance criteria:
- Sentinel secret absent from responses and log (C31–C32); unauthenticated sweep all 401 (C26)

### E19-S3 · 8 points · Implemented

As a user, I want to have failures explained in plain words with my work and typed prompt preserved, so that an error is a detour, never data loss.

Acceptance criteria:
- No-model/no-engine refusals are plain across chat, image, voice, email (J04–J05, J14, J19–J20)

### E19-S4 · 8 points · Implemented

As a user, I want to rely on verified quality gates — customer E2E journeys, white-box and black-box sweeps, regression pins — before any 'done' claim, so that green numbers mean something.

Acceptance criteria:
- FIX7 48/48 checks, FIX8 37/37 checks; 733 traceability rows sampled by journey family, not each re-run individually — stated honestly

### E19-S5 · 5 points · Implemented (honesty)

As a user, I want to know the honest limits: 4 Partial requirements, wake word not shipped, live-provider/mailbox/engine legs need real keys/devices, packaging/desktop-app form waits for the owner's word, so that I am never sold a lie.

Acceptance criteria:
- Partials: SG-0095, SG-0184, SG-0189, SG-0676 — placed in Epics 13, 4, 4 and 7 respectively

**LLD notes.** FastAPI backend (`mainfiles/backend/main.py`: lifespan, CORS, security headers, Host validation, CSP), 111 route modules, 188 tables, async SQLAlchemy/SQLite; secret scrubbing, token encryption/hashing at rest; lazy routes and small first-load bundle (approx. counts from fix-round records). Evidence: FIX7/FIX8 customer probes + white/black-box verification.

## Appendix — where the detail lives

- Requirements extraction: `docs/planning/requirements/REQ-A…REQ-L` (given projects, big AI apps, agents audit, and each later reference).
- Requirement-by-requirement status/evidence/tests: `docs/planning/FEATURE_TRACEABILITY.json` (729/4/0).
- System design: `ARCHITECTURE.md`; visual/design law: `DESIGN.md`; user-facing summary + demo path: `README.md`.
- Customer proof: `docs/planning/fix7/FIX7-CUSTOMER.md` (J01–J34), `docs/planning/fix8/FIX8-CUSTOMER.md` (C01–C35), white/black-box report `docs/planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md`.
- Resume/state source of truth: `docs/planning/RESUME.md`; history: `docs/planning/CODEX_PROGRESS.md`, `CHANGELOG.md`.

