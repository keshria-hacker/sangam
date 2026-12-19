<div align="center">

Latest milestone (fix-and-perfect round 22, 2026-12-19): 19 defect groups, 10,355 passed-equivalent / 0 genuine / 112 skipped (delta-verified, no full rerun claimed), first-load 449,999 B gz source (budget 455,000), journeys 18/18, tabs PASS (smoke blocked: @playwright/test missing here), EPICS.md 19 epics/90 stories/761 points, counts 729/4/0, local only, no push. Earlier milestone (fix-and-perfect round 8, 2026-12-18): 737 test files (731 top-level), first-load 454,873 B gz source, 9,754 passed-equivalent / 0 genuine / 112 skipped.

<p align="center">
  <img
    src="docs/header.png"
    alt="Sangam — All-in-one AI workspace"
    width="100%"
  />
</p>

**One app. Every model. Every task. Your tabs.**

A privacy-first, self-hosted AI workspace: chat, agents, code, research, knowledge,
creation, voice, images, diagrams, workflows and QA — all in one polished interface.

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Status](https://img.shields.io/badge/Status-Active%20Development-orange)]()
[![Version](https://img.shields.io/badge/Version-v1.0.0-3A342B)]()

</div>

---

## ✨ What Sangam is

An all-in-one, local-first, self-hosted workspace that unifies cloud and local LLMs with
the tooling around them. Everything lives behind one browser-style tab system:

- **Chat** is the pinned home tab — streaming, every provider, RAG, web search, voice,
  images, multi-model compare, Council deliberation mode, agent and team runs.
- **Independent feature tabs** — every tool is its own closable tab (like browser tabs):
  no dashboard burial, no lost state. Open *Agents*, *Code*, *Workflows*,
  *Activity*, *Saved outputs*, *Security*, *Engineering*, *Calendar*, *Email*,
  *Quality & checks*, *Documents*, *Diagrams*, *Image*, *Voice*,
  *Design*, *Poster*, *Video & audio*, *Multi-step media*, *Data*, *Files*, *Research*, *Projects*,
  *Models*, *Skills*, *Tool servers*, *Extensions*, *Prompts*, *Reference*,
  *Automations*, *Night work* (30 feature tabs) — each one
  directly, mounted once, state surviving switches. Plus destination pages (Overview, Work,
  Create, Knowledge, Library, Settings) when you want to browse the whole area.
- **"+" new-tab picker** opens with a plain-words "Start here" group (Documents, Automations, Email, Calendar, Image, Files), then groups all features by destination, plus destination pages.
- Middle-click closes tabs; the pinned Chat tab never closes.

Providers: OpenAI-compatible cloud APIs, Anthropic, Gemini, NVIDIA NIM, Groq,
Mistral, DeepSeek, Together, OpenRouter, plus local models via **Ollama** and any
OpenAI-compatible gateway.

> Honest scope: local-first, with owner-scoped local accounts. Multi-tenant RBAC, OAuth/SCIM, horizontal
> scaling and public-internet exposure are not design goals today.
> See [`docs/ALL_IN_ONE_COVERAGE.md`](docs/ALL_IN_ONE_COVERAGE.md) for the verified
> capability map. Autonomous exploitation and AI-detection evasion are never
> built; voice cloning, FaceSwap, own-app analytics and OS tweaking are not
> built and stay flagged for the owner's decision.

The full user journey as epics and stories — welcome → account → login → chat → everything inside, with story points and low-level design — is in [docs/planning/EPICS.md](docs/planning/EPICS.md). Release changes and upgrade notes are in the [changelog](CHANGELOG.md). The
[development history](docs/planning/CODEX_PROGRESS.md#working-history) links the
research, implementation checkpoints, test results, and current handoff.

---

## 🚀 Highlights

| Area | What you get |
|------|--------------|
| **Chat** | Token streaming, attachments, RAG, web search, prompt quality controls, per-message writing checks, natural rewrite, Council mode, model compare & Arena, routes/combos |
| **Agents** | Custom agents with tools, approval policies, cost budgets; multi-agent teams with live per-expert streaming, steering, async approvals; debate mode. In chat, any capable model can drive Sangam live through 94 tools (create/read/update/delete your work, automations on/off, projects/goals/tasks) with visible activity, undo, and an approval gate on deletes/publish/spend — email has no send tool |
| **Code** | Agentic coding (write/edit/run with approvals), TDD mode, deferred approvals, per-run workspace sandbox with verify-style exit gate, code map + BM25 symbol search |
| **Research** | Deep-research jobs with cited reports (uncited claims are refused, 422), source graph, workspace packs, incremental code-memory refresh |
| **Knowledge** | Typed memory plus entities/time windows, observation ledger with verbatim evidence, Markdown note store, hybrid retrieval (vector + BM25, corrective loop), unified graph with provenance |
| **Projects** | Separate Chat defaults, memory, linked sources, reusable reply Documents, milestones and resume checkpoints. Version 2 snapshots carry saved source text and project plans. |
| **Create** | Documents with version history and letter/leave/notice/resume templates, a spreadsheet grid with formulas, charts, freeze panes, sort/filter and budget/marks/inventory templates (CSV/Excel round-trip), a drag slide editor with Present mode and a printable handout, a poster canvas you design by hand (PNG/JPG/SVG download), typed diagram IR with verifier, design systems with measured critique, image generation with style presets + ops (vary/upscale/inpaint/describe), voice studio (chunked TTS, audiobook, dubbing); LibreOffice ODT/ODS/ODP files open and save both ways (ODS as an editable workbook with charts, saved filter and print areas kept; documents/slides export to ODT/ODP with formatting, formulas, speaker notes and cropped pictures kept) — documents, spreadsheet, slides, poster, diagrams and automations all work with no AI provider at all |
| **Workflows** | Plain-language automation builder: 47 steps in a grouped, searchable palette (46 engine step types plus the subgraph step) (try "sleep", "picture", "mail"), DAG canvas, `human_input` pause/resume, variable-pool validation, cycle detection, per-step retry with backoff, continue-on-error and rescue-path wires, run-history inspection + re-run from a step, 16 templates (start paused), credential-scrubbing export/import. Hand-building needs no AI; AI drafting never auto-activates |
| **QA & Security** | Writing lint with deterministic rules, cassette-to-test, suite tags, JS rules; own-systems security runs behind hard scopes and per-run approval; platform health checks (read-only) |
| **Vault** | Encrypted provider keys at rest, scrypt auth, CSRF, login lockout, personal API tokens + TOTP 2FA, opt-in LAN/QR pairing with device tokens + revocation |
| **One Sangam key** | Add provider/local keys once inside Sangam, then use one Sangam key + base URL from other tools: OpenAI-compatible `/v1/models`, `/v1/chat/completions`, `/v1/embeddings`, `/v1/responses`, Anthropic-shaped `/v1/messages` (+ `count_tokens`) and Gemini-shaped `/v1beta/models…`, over Sangam models/agents/combos/aliases, budget-checked |
| **Calendar, email, automations** | Events with recurrence/reminders/iCal + CalDAV sync; IMAP inbox with triage and reply drafts — sending always asks first, never auto-sends; check-first automations that call a model only on change |
| **Budgets & ledgers** | Soft/hard daily+monthly spend caps, usage analytics; Proof Ledger and Egress Ledger record what was claimed/sent where (chat turns recorded; other network paths catalogued) |

### 🧩 Skills
Sandboxed, lockfile-verified, stack-aware skill registry with curated packs
(agent-loop, diagramming, document creation, engineering, science, spec-driven, taste-quality). Skill scripts run behind
the same approval gate as the code agent. Installable via Library; packs can be pinned.

### 🖥️ Model Fit Advisor
Hardware-aware model recommendations: VRAM detection, quantization math, fit scoring,
real benchmarking via the provider stream, Ollama pull/delete management.

### 🆕 New in December 2026 (API-first platform surfaces)

These arrived in the December 2026 programme batches. They are real, tested API
surfaces; several have no dedicated frontend yet — the table says so in one place.

| Surface | Routes | Frontend? |
|---|---|---|
| Voice activity detection | `POST /voice/vad` (20 ms frames, adaptive threshold; non-WAV is a 422) | No — API only |
| Recording summarization | `POST /voice/summarize`, `POST /voice/summarize-text` (staged STT + deterministic extractive summary; live-model narrative stays blocked) | No — API only |
| Audio-language detection | `POST /voice/detect-language` (engine language first, else local stopword detector over en/fr/de/es/it/pt/nl) | No — API only |
| Voice-to-tool answers | `POST /voice/ask` (transcribe → read-only tool via the shared guarded `ToolExecutor` → spoken answer; other tools are a 422) | No — API only |
| Image analysis | `POST /image/analyze` (Pillow structural facts: format, dimensions, brightness, contrast, dominant colours, EXIF subset; unreadable bytes are a 422) | No — API only |
| Local image editing | `POST /image/edit` (engine-free Pillow ops: rotate/flip/grayscale/crop/resize for a small mapped instruction vocabulary; anything else is a 422) | No — API only |
| Connector platform | `POST /connectors`, `GET /connectors/search`, per-connector search/items/actions/permissions/health/audit (`docs/connectors/CUSTOM_CONNECTOR.md`); OAuth proven against a local mock server; live external-service acceptance stays blocked | Yes — Settings lists connectors (`GET /connectors`); no per-connector management UI |
| Notifications inbox | `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/reconcile` | Yes — header bell + popup panel |
| Skills discovery & provenance | `GET /skills/discover` (every `SKILL.md` with load status + license), `GET /skills/provenance` (per-skill review) | Discover: yes — Library Skills tab. Provenance: no |
| Compare analysis | `POST /api/compare/analyze` | Yes — Compare tab |
| Structured-output repair | `POST /api/chat/repair-structured-output` (transport failures are a 502, never a stitched fallback) | No — API only |
| Output validation | `POST /api/output/validate` | No — API only |

Real-time two-way voice conversation (`SG-0676`) stays Partially implemented: no
live real-time voice engine is installed or reachable here. The 4 Partial rows are
SG-0095 (stays by re-decision), SG-0184 and SG-0189 (live-provider runs only) and
SG-0676. The full endpoint list is `ARCHITECTURE.md` §13.2 (1,352 `/api` routes).

**Welcome, languages, no-AI use:** first screen is a welcome page (chalk Sri Krishna
artwork, Namaste + daily shloka; empty-scene backgrounds by default, devotional
artwork — Sri Ram, Hanuman, Maa Saraswati, Maa Kali, Vishnu Bhagawan, Shiv ji,
Ganesh ji, Maa Durga, Maa Lakshmi — a secondary option; 20 artwork images /
68 responsive variants, fetched only when chosen) → click → sign in. All 22 scheduled Indian languages
are in the picker: 12 plus English translate the full core catalogue, the other 10
carry a core pack and fall back to English — further language work is held by the
owner for now, and coverage is shown honestly in the picker. With no model and no
keys, Sangam is still useful: documents/spreadsheet/slides/poster/diagrams,
automations, human coding and photo editing need no AI. Poster PNG/JPG export
draws the real vendored fonts (Sora/Inter/JetBrains Mono/serif, plus bundled
Noto Devanagari so Hindi/₹ lines render properly); one honest limit: scripts
other than latin/Devanagari still fall back to a system font when present in
raster export (SVG keeps font names).

### 🎯 Goals, tasks & project plans

Goals are durable outcomes with tasks under them: `POST /goals`, `GET /goals`,
`GET /goals/{id}`, `PATCH /goals/{id}`, `DELETE /goals/{id}` (tasks detach),
`DELETE /tasks/{id}`, `POST /goals/{id}/tasks`,
`GET /goals/{id}/tasks`, plus a cross-goal `GET /tasks` list and per-task
`GET /tasks/{id}` / `PATCH /tasks/{id}` (status advance). Project plans are the
per-project equivalent: `GET /projects/{id}/plan`, `POST /projects/{id}/plan`,
`PUT /projects/{id}/plan/{item_id}`, `DELETE /projects/{id}/plan/{item_id}` —
and project tasks live at `POST /projects/{id}/tasks` (owner-only create,
members read; delete detaches the task). In the UI, the Agents page has a Tasks
sub-view (tasks across goals and projects, with per-row status advance — changing
a status never starts a run) with a Goals list/create section inside it (list
goals with open/total task counts, create a goal, select a goal to see only its
tasks; each task row links its goal to that goal), and project plans render in the Knowledge project
view. See `docs/planning/RESUME.md` for the goal model; the API contract is
`ARCHITECTURE.md` §13.2.

---

## ⚡ Quick Start

**You need:** Python 3.11–3.14 (from python.org; on Windows tick
"Add python.exe to PATH"), a modern browser, and an internet
connection for the first start only (packages install once into a
local `venv` folder). No API key is needed to open Sangam or to use
documents, automations, diagrams and the other no-AI tools.

```bash
git clone https://github.com/keshria-hacker/sangam.git
cd sangam
python start.py        # creates .env, venv, installs deps, launches both servers
```

On Windows you can instead double-click `start.bat`; on Linux/macOS
`./start.sh` does the same. Keep that window open while you use
Sangam; your browser opens by itself when Sangam is ready (first
start takes longer). The first screen is a welcome page — tap
**Begin**, then create your local account (username + a password of
10+ characters with upper, lower and a digit). That account lives
only on this computer. To chat with a model, either run a local
model with [Ollama](https://ollama.com) (free, e.g.
`ollama pull qwen2.5:0.5b`) or add a provider key in
**Settings → Provider API Keys**; with no model, chat says so in
plain words and everything else still works.

Evaluating / demonstrating Sangam? Follow the short, honest demo
script in [`docs/planning/fix7/FIX7-SUBMIT.md`](docs/planning/fix7/FIX7-SUBMIT.md).

| Service | Address |
|---|---|
| App | `http://127.0.0.1:5500` |
| Backend API | `http://127.0.0.1:8001` |
| OpenAPI docs | `http://127.0.0.1:8001/docs` |

`start.bat` (Windows) / `./start.sh` (Unix) do the same. Docker:

```bash
docker compose -f docker-compose.all.yml up -d
```

### 🪟 On a Windows laptop (plain steps)

- **Run Sangam:** double-click `start.bat` in the Sangam folder (or run
  `python start.py` there). Keep that window open while you use Sangam.
  Wait a little — on a cold start Sangam can take up to about a minute to
  be ready, and **your browser opens by itself** when it is ready; you do
  not need to type an address. If the browser does not open, open
  `http://127.0.0.1:5500` yourself. The first start creates the `venv`
  folder and installs what Sangam needs, so it takes longer. **After
  pulling/updating Sangam, press `Ctrl+Shift+R` once** in the Sangam tab
  (hard refresh) so the browser drops any old cached page from before the
  update; after that once, normal opening is fine.
- **Link your phone:** phone and laptop on the **same Wi-Fi** (not guest
  Wi-Fi, not mobile data, no VPN on either). In Sangam go to
  **Settings → Devices**: the **Link your phone** card is always at the
  top and tells you the one next step in plain words. If it says phone
  linking is off, tap **Turn on phone linking**. If it then says **one
  restart needed**, close Sangam and start it again the usual way
  (`start.bat`) once — the first time only, so Sangam can listen on your
  Wi-Fi; no special command is needed — then come back to that page. If
  it says no Wi-Fi address / only virtual adapters were found, or that
  encrypted LAN is required but not serving, no QR is shown on purpose
  (it would not open): do the step named on the card, then **Check
  again**. When linking is reachable the QR code appears on that card
  (or tap **Pair a new device**); scan it with the phone camera. If
  scanning fails, type the exact address shown under the QR code into the phone browser instead. If Windows asks
  whether Python may use the network, allow it on **Private networks**
  only (you can also check later in Windows Security → Firewall →
  Allow an app). Approve the phone in Sangam when it appears; the code
  is single-use and expires in 5 minutes. If the page still does not
  open, follow the "Phone page not opening?" checklist under the QR
  code. QR pairing itself works on a real phone (first success
  2026-12-16); the phone view and speed were then improved, and
  that mobile-quality retest is still pending — so a failure there
  is a bug to report, not something you did wrong.
- **Updating from GitHub:** `git pull` as instructed, start Sangam
  the usual way, then press `Ctrl+Shift+R` once (above). If GitHub
  shows far fewer commits than you expect, that is normal: pushes
  travel as snapshots, so many small build commits are compressed
  into a few large ones on GitHub — the code is the same, only
  the history is compressed. If approval cards appear one by one
  during a push, that is also normal: the GitHub permission offers
  only **Ask** and **Deny** (there is no Allow setting to switch
  on), so each chunk of the one push asks once. Plain detail:
  `docs/OPERATOR_RUNBOOK.md` §10. Latest push state: Phase 50
  is on GitHub (remote `bf07a074`, pushed 2026-12-17) and was
  pulled and retested on the owner's laptop; the fix-and-perfect
  rounds after Phase 50 are local only until the owner says push.
- **Run the tests safely:** from the Sangam folder,
  `venv\Scripts\python.exe -m pytest tests -v`. Since the Phase 23
  Windows QA fix, tests are forced onto a temporary in-memory database
  and temporary settings before any app code loads, and the run refuses
  to start if anything still points at your live data — running the
  tests can no longer touch your real Sangam data. (Before that fix it
  could; do not run tests on an older copy.) A test failure on Windows
  is still possible and worth reporting with the failing test name.

Settings → General shows the running version. The version is `APP_VERSION` in
`mainfiles/backend/config.py` (currently `1.0.0` — the same value `GET /api/about`
reports). **Version story:** v1.0.0 is the shipped stable version now that the
implementation programme is complete (729 of 733 requirements Implemented, 4
honestly Partially implemented — see the changelog) and the Phase 2–8
stabilisation, reference-project, perfection, refine/optimize, full-extraction
(Phase 7: one Sangam key, QR pairing, calendar/email/automations/budgets) and
gap-closing/UI-perfection (Phase 8) and Phase 9 "Refine more" (welcome screen,
Indian-language foundation, no-AI completeness, automation builder, agent-live)
passes are complete. Phase 10 is complete (spreadsheet grid + formulas, drag
slide editor, poster canvas, automation depth, 62 agent tools, cold-start
field-cache), Phase 11 is complete (more devotional artwork, poster
fonts/layouts/JPG, sheet charts/sort/templates, slide handout, grouped
automation palette) and Phase 12 is complete (daily-driver depth: multi-series
sheet charts, saved filter/print area, document Contents, prompt automation
pause/cancel, bundled Devanagari poster fonts, UI round 5, first-load
447,330 B gzipped) and Phase 13 is complete (office depth, measured
performance with exact-semantics chat-search FTS, automation/agent
reliability with the sub-workflow step, capability gaps, UI round 6,
stress bounds, docs accuracy) and Phase 14 is complete (slides
table/crop, document footnotes, diagram save-as-new, global request-body
cap, resume-after-edit honesty, UI round 7, Font Awesome font subsets,
chat-search clause shape), Phase 15 is complete (document change
review with tracked Word export, automation/agent bounded
idempotency, UI round 8, opt-in files/email fast search, DNS-rebinding
pinning, older-things-findable search/paging, local creative
finishing, semantic `DESIGN.md`, chalk-flame loading, local pixel
art) and Phase 16 is complete (Tulsi at sandhya artwork, Settings
fast-search toggles, calendar/memory paging, `edit_photo` agent tool,
UI round 9, automation/agent reliability, measured perf/stress wins,
local no-AI video/audio editing via system ffmpeg; shape 1,307
`/api` routes, 110 route modules, 180 tables, Alembic 63, 155
frontend JS, 449 test files, 29 feature tabs, 135 schema settings,
63 agent tools, 20 artwork images / 68 variants, first-load
452,049 B gzipped); Phase 17 is complete (plan annotation, local web
extraction, everyday tools, UI round 10, reliability + perf; shape
1,317 `/api` routes, 111 route modules, 182 tables, Alembic 64, 155
frontend JS, 455 test files, 65 agent tools, 46 step types, first-load
452,367 B gzipped; milestone-verified 6,728 passed-equivalent / 0
genuine / 112 skipped of 6,840 collected, reconciled in sections) and Phase 18 is complete (research-plan
review, deeper structured extraction, everyday money/dates/text/
colour/photo tools, automation/agent reliability, UI round 11,
measured perf/stress; shape 1,323 `/api` routes, 111 route
modules, 182 tables, Alembic 64, 155 frontend JS, 461 test files,
65 agent tools, 46 step types, first-load 453,383 B gzipped;
milestone-verified 6,794 passed-equivalent / 0 genuine / 112
skipped of 6,906 collected, reconciled in sections) and Phase 19 is complete (chat Agent
"Plan first" approval, office import fidelity, automation/agent
reliability incl. database-enforced idempotency, UI round 12 honest
feedback, measured perf/stress, everyday lists findable +
export/import; shape 1,327 `/api` routes, 111 route modules, 182
tables, Alembic 65, 155 frontend JS, 467 test files, 65 agent
tools, 46 step types, first-load 453,988 B gzipped;
milestone-verified 6,852 passed-equivalent / 0 genuine / 112
skipped of 6,964 collected, reconciled in sections; smoke 155
PASS, tabs 406 PASS) and Phase 20 is complete (LibreOffice
ODT/ODS/ODP files open in Sangam, Word comments/endnotes kept,
extraction keeps every post on listing pages, automation
schedules fire on the right days, UI round 13, colour palettes
and photo touches, spreadsheet slowness fixed; shape 1,327
`/api` routes, 111 route modules, 182 tables, Alembic 65, 155
frontend JS, 473 test files, 65 agent tools, 46 step types,
first-load 454,520 B gzipped; milestone-verified 6,882
passed-equivalent / 0 genuine / 112 skipped of 6,994 collected,
reconciled in sections; smoke 155 PASS, tabs 406 PASS) and Phase 21 is complete (OpenDocument
export both ways with inline formatting and speaker notes,
long-document chunking made whole, Unicode keyword search,
automation/approval duplicate-and-leak guards, UI round 14 calm
loading, photo colours/rounded-fit, transcript tidy, measured
perf/stress; shape 1,327 `/api` routes, 111 route modules, 182
tables, Alembic 65, 155 frontend JS, 479 test files, 65 agent
tools, 46 step types, first-load 454,891 B gzipped;
milestone-verified 6,944 passed-equivalent / 0 genuine / 112
skipped of 7,056 collected, reconciled in sections; smoke 155
PASS, tabs 406 PASS) and Phase 22 is complete (ODS charts/
filter/print areas and ODP picture crop both ways, safe
resumable search-index refresh, multi-process automation run
lease, UI round 15 slide/Create keyboard journeys, colour-vision
check, subtitles, pattern tester, photo-details check, text
watermark, measured perf/stress; shape 1,327 `/api` routes, 111
route modules, 182 tables, Alembic 66, 155 frontend JS, 485 test
files, 65 agent tools, 46 step types, first-load 454,972 B
gzipped; milestone-verified 7,027 passed-equivalent / 0 genuine /
112 skipped of 7,139 collected, reconciled in sections; smoke 155
PASS, tabs 406 PASS) and Phase 23 is complete (sheets keep
links/notes/hidden/times/codes, accent search, secret
scrubbing, dialog focus, compact composer + sidebar toggle +
no duplicate title bar, Windows QA fixes, link-device QR
fixed (one restart after first enabling LAN mode; real-phone
retest still pending); shape 1,327 `/api` routes, 111 route modules, 182
tables, Alembic 66, 155 frontend JS, 494 test files, 65 agent
tools, 46 step types, first-load 454,951 B gzipped;
verified 7,101 passed-equivalent / 0 genuine / 112 skipped of
7,213 collected; smoke 155 PASS, tabs 406 PASS) and Phase 24 is complete (sheet
merged cells/hidden rows-columns/validation/conditional formatting
survive import and export, extraction keeps bare inline runs with
one cp1252-correct decoder and CJK search, automation DST/secret/
Windows-file reliability, UI round 17 validation focus, amount in
words/plain percents/subtitle check/pencil sketch, runaway-pattern
bounds; shape 1,327 `/api` routes, 111 route modules, 182 tables,
Alembic 66, 155 frontend JS, 500 test files (494 top-level), 65
agent tools, 46 step types, first-load 454,951 B gzipped;
verified 7,182 passed-equivalent / 0 genuine / 112 skipped of
7,294 collected; smoke 155 PASS, tabs 406 PASS) and Phase 25 is complete (colour
scales/data bars/icon sets/top-10/average highlight rules survive import, grid,
print/PDF and export, spaceless-script search and structured-data shells,
privacy filters fail closed, UI round 18 submit guards and validation focus,
Indian/binary units, ratio/picture size, Roman numerals and photo finishing,
sheet-rule/scrub quadratics cut and regex bounded; shape 1,327 `/api` routes,
111 route modules, 182 tables, Alembic 66, 155 frontend JS, 506 test files
(500 top-level), 65 agent tools, 46 step types, first-load 454,951 B gzipped;
verified 7,202 passed-equivalent / 0 genuine / 112 skipped of 7,314 collected;
smoke 155 PASS, tabs 406 PASS) and Phase 26 is complete (harness
fragilities fixed, highlight rules authorable in the grid + theme
colours on import, search folding depth + structured shells,
automation sentinel/fake-success/spend-cap honesty, UI round 19,
everyday SIP/clock/fractions/warmer-cooler, lazy Inspector/share
first-load headroom; shape 1,327 `/api` routes, 111 route modules,
182 tables, Alembic 66, 155 frontend JS, 513 test files (507
top-level), 65 agent tools, 46 step types, first-load 444,695 B
gzipped; verified 7,326 passed-equivalent / 0 genuine / 112
skipped of 7,438 collected; smoke 155 PASS, tabs 406 PASS) and Phase 27 is complete (formula/icon-set
and checking rules authorable in the grid + indexed colours,
mark-inserted Arabic/Hebrew search, daily run cap on every entry
path, UI round 20 duplicate-submit guards, exact paise money +
fuel/electricity/marks/scan-look, lazy routes cutting import CPU
median 3.88→3.29 s with OpenAPI byte-identical; shape 1,327 `/api`
routes, 111 route modules, 182 tables, Alembic 66, 155 frontend
JS, 519 test files (513 top-level), 65 agent tools, 46 step types,
first-load 444,695 B gzipped; verified 7,409 passed-equivalent / 0
genuine / 112 skipped of 7,521 collected; smoke 155 PASS, tabs 406
PASS) and Phase 28 is complete (cross-sheet choice sources, expression
bounds and newer icon sets authorable + LibreOffice round-trip,
ligature/soft-hyphen search forms, atomic daily-cap claim on every
entry path, UI round 21 unseen-state honesty, recipe/paint/travel/
pay/tip/subtitle-convert/passport everyday tools, lazy routes
extended to 53 modules / 584 routes cutting import CPU median
4.21→3.63 s with OpenAPI byte-identical; shape 1,327 `/api` routes,
111 route modules, 182 tables, Alembic 66, 155 frontend JS, 525 test
files (519 top-level), 65 agent tools, 46 step types, first-load
444,695 B gzipped; verified 7,481 passed / 0 failed / 112 skipped of
7,593 collected reconciled in sections; smoke 155 PASS, tabs 406
PASS) and Phase 29 is complete (colour-scale/data-bar custom bounds authorable, compound/kana search + lying charsets, atomic automation model caps, UI round 22 honesty, print/fabric/knitting/garden/tempo/tank/mirror tools, lazy routes 72 modules / 789 routes, design-guide import/lint/token export from the @python4dev references (credit A130), calm startup banner with exactly-once tool registration, link-device QR card in every state; shape 1,329 `/api` routes, 111 route modules, 182 tables, Alembic 66, 155 frontend JS, 534 test files (528 top-level), 65 agent tools, 46 step types, first-load 444,790 B gzipped; verified 7,582 passed-equivalent / 0 genuine / 112 skipped of 7,694 collected reconciled in sections; smoke 155 PASS, tabs 406 PASS) and Phase 30 is complete (daily-driver formula parity — COUNTIF/SUMIF/VLOOKUP/XLOOKUP/MEDIAN/TEXTJOIN and 30+ functions in both engines with Excel `_xlfn.` spellings; atomic budget reservations closing estimate-then-record on every entry path (183 tables, Alembic 67); digraph/chillu/anusvara search folds + wrong-legacy charset recovery + devalue extraction shells; UI round 23 unseen-state honesty; unit-price/margin/cash-change/inverter/download/bricks/wallpaper everyday tools + halftone; lazy routes 77 modules / 855 routes (405 eager, import CPU median 3.575→3.380 s, OpenAPI byte-identical) + 98-reader corrupt-blob sweep; shape 1,329 `/api` routes, 111 route modules, 183 tables, Alembic 67, 155 frontend JS, 540 test files (534 top-level), 65 agent tools, 46 step types, first-load 444,790 B gzipped; verified 7,654 passed-equivalent / 0 genuine / 112 skipped of 7,766 collected reconciled in sections; smoke 155 PASS, tabs 406 PASS). The owner-approved full white-box/black-box verification after Phase 30 is complete (2026-12-16: cold-open/launcher root cause fixed so the browser opens by itself, malformed-input 500s 68 → 0, 164 tab/settings opens clean, requirements sample 179/733 with 0 feature FAILs, Q1 calm no-provider/plain transcript, Q2 quiet console/plain-name discovery/mobile/a11y, Q3 bounded slow paths + SSRF pinning + lazy routes 79 modules / 916 routes (344 eager) + coverage 86.39% union; final tabs 406 PASS + smoke 155 PASS, first-load 448,144 B gzipped; shape then 1,329 `/api` routes, 111 route modules, 183 tables, Alembic 67, 155 frontend JS, 548 test files (542 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills; report `docs/planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md`; real Windows/phone retest still pending, pairing not claimed working). Phase 31 is complete (2026-12-16: OFFSET/INDIRECT/TEXT/IFS/financial/dynamic-array formula parity in both engines, hyphenation/inflection search + metadata-honest extraction, workflow idempotency on every remaining run path + budget-reservation release, UI round 24 unseen-state honesty, concrete/solar/appliance/field/list/numbers/music no-AI tools + drawing grid, lazy routes 84 modules / 1,037 routes (233 eager shared) + devices/voice bounds, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 183 tables, Alembic 67, 155 frontend JS, 554 test files (548 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, first-load 448,144 B gzipped; verified 7,762 passed-equivalent / 0 genuine / 112 skipped of 7,899 collected reconciled in 24 sections + integration (raw 7,754 passed / 33 failed / 112 skipped: 8 genuine seam pins fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0, local only). Phase 32 is complete (2026-12-16: defined names + LET + visual spill in both sheet engines with LibreOffice round-trip, spelling/number/abbreviation search + metadata-honest extraction + reindex-to-empty, idempotency claims on automation run-now/agent delegate/crew start (184 tables, Alembic 68), UI round 25 unseen-state honesty, rainwater/LPG/stairs/power-bank/video-size/typing/rent-rise no-AI tools + contact sheet, lazy routes 90 modules / 1,132 routes (170 eager shared) + settings-race fixes, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 155 frontend JS, 560 test files (554 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, first-load 448,154 B gzipped; verified 7,832 passed-equivalent / 0 genuine / 112 skipped of 7,969 collected reconciled in 24 sections + integration (raw 7,826 passed / 31 failed / 112 skipped: 6 genuine seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0, local only). Phase 33 is complete (2026-12-16: Named ranges manager + name-fed dropdown lists/charts + bounded LAMBDA in both sheet engines with LibreOffice round-trip, lakh/crore/amount/clock-time search + mislabelled-type/date-honest extraction, exactly-once idempotency on streaming agent/code-agent/team runs + crew review rerun, UI round 26 unseen-state honesty, slab-bill/CGPA/steel/plaster/EV/recharge/grain/dilution no-AI tools, lazy routes 94 modules / 1,169 routes (147 eager shared) + bounded persisted JSON, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 155 frontend JS, 566 test files (560 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, first-load 448,154 B gzipped; verified 7,907 passed-equivalent / 0 genuine / 112 skipped of 8,044 collected reconciled in 24 sections + integration (raw 7,900 passed / 32 failed / 112 skipped: 7 genuine seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0, local only). Phase 34 is complete (2026-12-16: LAMBDA helpers MAP/REDUCE/SCAN/BYROW/BYCOL/MAKEARRAY in both sheet engines + chart-name re-link on XLSX/ODS import with LibreOffice round-trip, spoken-time/k-amount/phone/period/acronym search + metadata-honest extraction, exactly-once idempotency + budget gate on debate and council runs, UI round 27 unseen-state honesty, gold/wage/printing/milk/sheet/yarn/pump/bus-pass no-AI tools, lazy routes 98 modules / 1,220 routes (97 eager shared) + audit/KV stress bounds, docs accuracy incl. snapshot-push/Ask-Deny explanation; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 155 frontend JS, 572 test files (566 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, first-load 448,751 B gzipped; verified 7,975 passed-equivalent / 0 genuine / 112 skipped of 8,112 collected reconciled in 24 sections + integration (raw 7,970 passed / 30 failed / 112 skipped: 4 genuine seam pins fixed + 1 artifact delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0, local only). Phase 35 is complete (2026-12-16: Excel `_xlpm.` LET/LAMBDA spelling + ODS hidden/dotted defined names + literal-title chart re-link, spoken-year/STD-landline/frequency/night-time search + form-controls/metadata-honest extraction, exactly-once + budget gate on compare runs and approval transitions, UI round 28 canvas-editor unseen-state honesty (download is not save), auto/parcel/catering/fees/frame/timelapse/voiceover/chmod no-AI tools, lazy routes 100 modules / 1,267 routes (51 eager shared, 0 eager public) + audit/lock stress bounds, docs accuracy incl. first-load corrected to 448,751 B; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 155 frontend JS, 578 test files (572 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, first-load 448,751 B gzipped; verified 8,041 passed-equivalent / 0 genuine / 112 skipped of 8,178 collected reconciled in 24 sections + integration (raw 8,037 passed / 29 failed / 112 skipped: 4 genuine seam pins fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0, local only). Phase 36 is complete (2026-12-16: 70 everyday spreadsheet functions evaluating identically in both engines with Excel `_xlfn.` + ODS `COM.MICROSOFT.*` spellings, glued-unit/Indian-form/military-time search + markdown-table/meter-label extraction, eval/proposal/task exactly-once + worst-case budget reserve, UI round 29 Create-tools unseen-state honesty, newspaper-bill/parking/cricket/SMS/candle/bread/slow-motion/subnet no-AI tools, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public) + media-job race fixes, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 155 frontend JS, 584 test files (578 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, first-load 448,751 B gzipped; verified 8,112 passed-equivalent / 0 genuine / 112 skipped of 8,249 collected reconciled in 24 sections + integration (raw 8,110 passed / 27 failed / 112 skipped: 2 genuine seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0, local only). Phase 37 is complete (2026-12-16: dotted formula spellings/YEARFRAC/TEXTSPLIT/bounded REGEX/honest RAND in both sheet engines with LibreOffice round-trip, period-adverb/acronym search + metadata-honest extraction, Learn/PBL exactly-once with budget reserve, UI round 30 unseen-state honesty, tiffin/coffee/resin/drip/library/baggage/barcode/cron no-AI tools, startup deferral + durable-task conditional transitions, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 155 frontend JS, 590 test files (584 top-level), 65 agent tools, 46 step types, 135 settings, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 448,751 B gzipped; verified 8,202 passed-equivalent / 0 genuine / 112 skipped of 8,314 collected reconciled in 24 sections + integration (raw 8,177 passed / 25 failed / 112 skipped: 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0; Phase 36 was pushed to GitHub (remote `3f464983`), Phase 37 is local only). Phase 38 is complete (2026-12-16: A-variant/MIRR/EFFECT/DAYS360/omitted-argument formula parity in both engines, date/renamed-city/finance search + cancelled-event-honest extraction, fit/distribution/code-graph/image/knowledge single-call exactly-once, UI round 31 unseen-state honesty, room-rent/wage/tanker/spray/poultry/tailor/biogas/chit no-AI tools, startup table-split deferral + cancel-race fixes, docs accuracy, and the customization set — see-through tab bar by default, line spacing/corner/heading/sidebar/message customization with Theme Studio 49 tokens, customizable composer with queue Put back, compact sidebar edge line, artifacts/documents/code opening in a side panel beside chat by default; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 156 frontend JS, 601 test files (595 top-level), 65 agent tools, 46 step types, 164 settings, 49 Theme Studio tokens, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 448,665 B gzipped, coverage 86.39% last measured; verified 8,267 passed-equivalent / 0 genuine / 112 skipped of 8,404 collected reconciled in 24 sections + integration (raw 8,245 passed / 47 failed / 112 skipped: 22 seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0; Phase 36 was pushed to GitHub (remote `3f464983`), Phase 37–38 are local only). A post-milestone local-model fix (2026-12-16, still Phase 38, local only) followed: a proxy in the environment no longer hides local engines (loopback bypass), an absent engine or undownloaded model now gets plain words with the one next step instead of raw errors, Ollama auto-start finds the standard Windows install folders, and a free local call is never refused by a crossed budget cap; then 602 test files (596 top-level), 9 delta tests passed, real Windows + real Ollama retest still pending. Phase 39 is complete (2026-12-16: classic financial/statistical spreadsheet tail + IPMT type-1 fix in both engines with LibreOffice round-trip, renamed-place/acronym search + upload/link/caption/frontmatter/structured-field extraction, image vary/upscale/inpaint/outpaint/edit/generate/rerun exactly-once with budget gate, UI round 32 Email/Calendar unseen-state honesty, picker Start-here/hidden per user + saved themes capture the tab bar + letter spacing + exact chat width, laundry/generator/tent/crochet/pickle/tractor/flour-mill/borewell no-AI tools, startup table-split deferral + email/ledger/hunt/team/crawl exactly-once races, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 156 frontend JS, 608 test files (602 top-level), 65 agent tools, 46 step types, 168 settings, 49 Theme Studio tokens, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 449,895 B gzipped, coverage 86.39% last measured; verified 8,344 passed-equivalent / 0 genuine / 112 skipped of 8,481 collected reconciled in 24 sections + integration (raw 8,339 passed / 30 failed / 112 skipped: 5 seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, pairing not claimed); smoke 155 PASS, tabs 406 PASS; counts 729/4/0; Phase 38 was pushed to GitHub (remote `5152b7be`, 2026-12-16) and pulled by the owner, Phase 39 is local only). Late defect fixes followed the same evening from the owner's real Phase 38 laptop/phone evidence (still Phase 39, local only): Auto chat falls back to a working/local model instead of dying on a dead online pick, plain one-line model box, calm composer with secondary controls behind More, chat history survives an upgraded database, background artwork everywhere (169 settings), phone 44px touch targets / 16px form text / calmer layout / artwork first-load −54% / warm-reload revalidation; QR pairing works on a real phone (2026-12-16), mobile-quality and laptop chat retests still pending — chat is not claimed fixed for him until he confirms; desktop-app end-stage requirement recorded only, packaging gate stands; then 610 test files (604 top-level), first-load 453,796 B gzipped, delta new 20 + neighbours 356 passed, smoke 155 PASS, tabs 406 PASS. Phase 40 is complete (2026-12-17: regression/hyperbolic/math-text spreadsheet tail in both engines, extraction depth, automation/workflow exactly-once + AI-assist budget, UI round 33 Voice/Media/Teams honesty + inspector panel width (170 settings), 8 everyday tools, conditional polls/hidden-tab guards + chart lazy-load, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 156 frontend JS, 618 test files (612 top-level), 65 agent tools, 46 step types, 170 settings, 49 Theme Studio tokens, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 452,364 B gzipped, coverage 86.39% last measured; verified 8,429 passed-equivalent / 0 genuine / 112 skipped of 8,568 collected reconciled in sections (raw 8,418 passed / 38 failed / 112 skipped: 11 seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, 2 Ollama-environment); smoke 155 PASS, tabs 406 PASS; counts 729/4/0). Whole-night A-to-Z testing followed (white box 1,329 operations 0 server errors, black box 15 destinations 0 page errors; rate-limiter double-count, limiter leak and search-cap defects fixed), then live testing with a very mini local model (Ollama + qwen2.5:0.5b, 491 MB; 54 checks, 49 pass, rest explained; agent/automation runs on a local model and free-local budget pricing fixed); consolidation delta new + neighbours 100 passed. Phase 41 is complete (2026-12-17: distribution/DOLLAR/FIXED spreadsheet family in both engines, extraction/search depth, trigger/integration/budget exactly-once + spend gates, UI round 34 + message spacing (171 settings), 8 everyday tools, registry-fsync/startup/ETag-poll/crew-merge perf, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 156 frontend JS, 624 test files (618 top-level), 65 agent tools, 46 step types, 171 settings, 49 Theme Studio tokens, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 452,594 B gzipped, coverage 86.39% last measured; verified 8,501 passed-equivalent / 0 genuine / 112 skipped of 8,640 collected reconciled in 24 sections + integration (raw 8,490 passed / 38 failed / 112 skipped: 11 seam failures fixed and delta-verified, 25 known virtual-adapter LAN environment failures, 2 Ollama-environment); smoke 155 PASS, tabs 406 PASS; counts 729/4/0). Phase 42 is complete (2026-12-17: bond-coupon spreadsheet family in both engines (ODDF* LibreOffice-unverified), extraction/search depth, group/podcast/typed/two-axis/media-graph/engineering exactly-once + local/free never cap-refused, UI round 35 + code-lines-wrap (172 settings), 8 everyday tools, bounded web search + cached OpenAPI + conditional polls, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 156 frontend JS, 630 test files (624 top-level), 65 agent tools, 46 step types, 172 settings, 49 Theme Studio tokens, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 452,886 B gzipped, coverage 86.39% last measured; verified 8,563 passed-equivalent / 0 genuine / 112 skipped of 8,700 collected reconciled in 24 sections + integration (raw 8,558 passed / 30 failed / 112 skipped: 4 seam failures fixed and delta-verified, 1 split-run artifact proven standalone, 25 known virtual-adapter LAN environment failures); smoke 155 PASS, tabs 406 PASS; counts 729/4/0). Phase 43 is complete (2026-12-17: SUBTOTAL/AGGREGATE/AMORDEGRC/AMORLINC/ISERR/ERROR.TYPE formula parity in both engines with LibreOffice round-trip, renamed-place/food/acronym search + metadata-honest extraction, spec-workflow exactly-once + verified-bug terminal + Windows test-command paths, UI round 36 Analytics/Setup/Workspace honesty + usage-range setting (173 settings), samosa/kite/leaf-plate/broom/wick/jute/metro/filter-candle no-AI tools, settings-schema lazy first-load cut + single-flight mobile polls + crew-rerun exactly-once, docs accuracy; shape 1,329 `/api` routes, 111 route modules, 184 tables, Alembic 68, 157 frontend JS, 636 test files (630 top-level), 65 agent tools, 46 step types, 173 settings, 49 Theme Studio tokens, 20 artwork / 68 variants, 179 icons, 46 skills, lazy routes 102 modules / 1,281 routes (37 eager shared, 0 eager public), first-load 440,908 B gzipped, coverage 86.39% last measured; verified 8,576 passed-equivalent / 0 genuine / 112 skipped of 8,713 collected reconciled in 24 sections + integration (raw 8,559 passed / 36 failed / 6 errors / 112 skipped: 11 seam failures fixed and delta-verified, 6 disk-full split-run errors proven standalone, 25 known virtual-adapter LAN environment failures); smoke 155 PASS, tabs 406 PASS; counts 729/4/0). Phase 38 was pushed to GitHub (remote `5152b7be`, 2026-12-16) and pulled by the owner; QR pairing works on a real phone, laptop chat and mobile-quality retests still pending. Phase 44 is complete (2026-12-17: database+matrix formula parity, extraction/search depth, agent exactly-once + annotate/crew races, UI round 37 + calendar view setting (174 settings), 8 everyday tools, conditional crew poll + gzip exactly-once, docs accuracy; shape 1,329 routes / 111 modules / 184 tables / Alembic 68 / 157 JS / 642 test files (636 top-level) / 29 tabs / 65 tools / 46 step types / 174 settings / 49 tokens / 20 artwork / 68 variants / 179 icons / 46 skills / lazy 102/1,281 / first-load 441,144 B gz; verified 8,634 passed-equivalent / 0 genuine / 112 skipped of 8,771 reconciled in 24 sections + integration; browser release PASS; counts 729/4/0; local only). Phase 45 is complete (2026-12-17: engineering conversion formula parity in both engines (454 functions, LibreOffice round-trip), renamed-place/food/acronym/compound search + details/table/longdesc/FAQ extraction honesty, notebook create/source/note exactly-once + default-transform budget reserve, UI round 38 Library/Files/Code honesty + files-default-sort setting (175 settings) + Files stale-row inert/focus-restore seam fixes, clay-pot/notebook-bundle/cycle-repair/milk-packet/invitation/seed-packet/vegetable-crate/soap no-AI tools, ops-poll/skill-run off event loop + calendar SQL prefilter, docs accuracy; shape 1,329 routes / 111 modules / 184 tables / Alembic 68 / 157 JS / 648 test files (642 top-level) / 29 tabs / 65 tools / 46 step types / 175 settings / 49 tokens / 20 artwork / 68 variants / 179 icons / 46 skills / lazy 102 modules / 1,281 routes / first-load 441,473 B gz, coverage 86.39% last measured; verified 8,727 passed-equivalent / 0 genuine / 112 skipped of 8,864 reconciled in 24 sections + integration; tabs 406 PASS, smoke 155 PASS; counts 729/4/0; Phase 44 was pushed to GitHub (remote `805c5ee4`, 2026-12-17), pulled and retested on the owner's laptop — chat answered, and the experience defects he found (Thinking not expandable, double animation, no streaming, cluttered composer) drove Phase 46; Phase 45 is local only). Phase 46 is complete (2026-12-17: chat experience priority #1 — real token streaming on every provider path (64 KiB httpx buffering root cause fixed), one expandable Thinking/activity panel showing actual work, calm one-box composer with Mode/Tools/Tune behind More, 820px column, honest ChatGPT/Claude/Muse benchmark; SUMX/RANDARRAY/ARRAYTOTEXT/VALUETOTEXT/NUMBERVALUE formula parity in both engines (461 functions); extraction/search depth; project/task/member exactly-once; UI round 39 + design-preview-width setting (176 settings); 8 everyday tools; reminder/trigger perf; docs accuracy; Jarvis requirements programme REQ-A..REQ-K covering 114 given links verified; shape 1,329 routes / 111 modules / 184 tables / Alembic 68 / 157 JS / 655 test files (649 top-level) / 29 tabs / 65 tools / 46 step types / 176 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102 modules / 1,281 routes / first-load 444,427 B gz, coverage 86.39% last measured; verified 8,796 passed-equivalent / 0 genuine / 112 skipped of 8,933 reconciled in 24 sections + integration; tabs 406 PASS, smoke 155 PASS; counts 729/4/0; Phase 45–46 local only, chat not claimed fixed for the owner until his laptop retest). Phase 47 is complete (2026-12-17): Jarvis core slices landed in code — workflow graph tools for the agent (get/create/update/enable/delete/run/test-node, tools 65→72), capability manifest + open_surface/list_surface_actions/get_setting/set_setting/switch_model with deterministic pre-routing, visible execution and Open/Undo cards (→77), proactive telling engine (telling_events queue, quiet hours, collectors, what_needs_me, digest/strip, spoken-once; →78 tools, +8 routes, Alembic p47tell1a2b3), voice = chat (same registry/tools/approval gate, captions, barge-in, dictation anywhere, spoken approval with sensitive tap-only; /voice/ask labelled small utility; +2 routes; wake word and SG-0676 honestly still open), REQ-L Open Ultron extraction (116 given links), UI round 40 chat parity + mobile latency (177 settings), spreadsheet BESSELI/J/K/Y, DELTA, GESTEP, FREQUENCY, REPLACE, EXPAND, ENCODEURL both engines (471 functions), 8 everyday tools, formula parse cache (~28% large-sheet recalc measured); milestone 8,900 passed-equivalent / 0 genuine / 112 skipped of 9,037 (24 round-robin sections over 657 top-level files + integration 42/42 reconciled: raw 8,796 passed / 87 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 62 seam failures fixed and delta-verified; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS fresh-DB desktop+mobile zero page errors, real local model qwen2.5:0.5b streaming probe (cold TTFT 4.30s, 64 incremental chunks over 7.51s; warm TTFT 0.23s), gates green (slop 0 FAIL/1 deliberate WARN, modules 160/160, icons clean, skills 46, reference 95, ruff tests clean). Shape 1,339 routes / 111 modules / 185 tables / Alembic 69 / 160 JS / 663 test files (657 top-level) / 29 tabs / 78 tools / 46 step types / 177 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,291 / first-load 448,426 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop (chat answered; experience defects found there drove Phase 46); Phase 45–47 local only, no further push without fresh explicit instruction. Chat not claimed fixed for him until his laptop retest, and workflow/surface/telling/voice are landed in code with his retest pending; QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched. Phase 48 is complete (2026-12-17: undo journal (persistent journal with real restore, soft-delete and file snapshots; list_undoable/undo_action tools 78→80, +3 routes), delegation x4 (list_agents/delegate_to_agent/get_delegation/cancel_delegation, →84), night queue + morning report (queue_for_night/night_report, →86 tools, +7 routes, night_items/night_reports, Alembic p48night1a2b3, explicit per-item/per-night caps, exactly-once runner, quiet-hours hold; nothing auto-activates/publishes/sends, no vendor-quota claim), wake-word feasibility verdict honestly not shipped (disabled setting + push-to-talk, SG-0676 stays Partial) + instant no-model commands + per-mode egress table (+2 voice routes), UI round 41 chat parity (Thinking Expand choice no longer overwritten by auto-collapse — the P1 fix, homeRecentChats setting 178, telling conditional poll), office reference-inspection HYPERLINK/AREAS/ISFORMULA/FORMULATEXT/SHEET/SHEETS in both engines (477 functions; CELL/INFO stay #NAME?, no faked platform identity) + 8 everyday tools, perf startup one-scan column upgrade (201→2 statements) + telling read-only conditional poll; milestone 9,002 passed-equivalent / 0 genuine / 112 skipped of 9,139 (24 round-robin sections over 665 top-level files + integration 42/42 reconciled: raw 8,892 passed / 93 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 1 split-run artifact standalone-green, 62 shape pins + 5 genuine fixed and delta-verified 260 passed / 0 failed / 1 skipped over the 24 previously-failing non-LAN files; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS, gates green. Shape 1,351 routes / 111 modules / 188 tables / Alembic 71 / 161 JS / 671 test files (665 top-level) / 29 tabs / 86 tools / 46 step types / 178 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 450,075 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop; Phase 45–48 local only, push offer pending his answer, no further push without fresh explicit instruction. Owner retest pending (chat not claimed fixed for him, undo/delegation/night/instant-commands/UI41 landed in code only); QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.) Phase 49 is complete (2026-12-17: undo coverage depth with conflict guards + bell-panel undo list, night idea mining (suggestion-only, no model/spend/write) + Night work surface (tabs 29→30, +1 route GET /night/suggestions), wake detector lab-proven but product wake word honestly not shipped (SG-0676 stays Partial), UI round 42 chat parity (copy works on LAN phone, typed draft never replaced, copyMessageFormat setting 179), office DBCS/width text family in both engines (488 functions; CELL/INFO stay #NAME?) + 8 everyday tools, perf startup init_db 210→11 statements + conditional chat-list reload + chat/artifact exactly-once, docs accuracy + search/extraction depth; milestone 9,078 passed-equivalent / 0 genuine / 112 skipped of 9,215 reconciled in 24 sections + integration (raw 9,016 passed / 87 failed / 112 skipped: 25 known virtual-adapter LAN environment failures, 62 shape/genuine failures fixed and delta-verified; no single green full run claimed), browser tabs 406 PASS + smoke 155 PASS, gates green. Shape 1,352 routes / 111 modules / 188 tables / Alembic 71 / 162 JS / 679 test files (673 top-level) / 30 tabs / 86 tools / 46 step types / 179 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 452,642 B gz (budget 455,000). Counts 729/4/0. Phase 44 pushed `805c5ee4` and pulled/retested on his laptop; Phase 45–50 local only; Phase 50 Jarvis tools 90/UI43/office 492 functions/perf/extract/workflow/docs, shape 686 test files (680 top-level), 180 settings, first-load 454,510 B gz, milestone 9,150 passed-equivalent / 0 genuine / 112 skipped of 9,287, push offer pending his answer, no further push without fresh explicit instruction. Owner retest pending (chat/undo/night/UI42 not claimed fixed for him); QR pairing works on real phone, mobile-quality retest pending. Desktop-app requirement recorded only, packaging gate stands; language held, flagged untouched.) Fix-and-perfect round 3 is complete (2026-12-18; phases stopped, 41 numbered defects merged + seam fixes, milestone 9,346 passed-equivalent / 0 genuine / 112 skipped of 9,483 collected (24 round-robin sections over 696 top-level files + integration 42/42 reconciled: raw 9,290 passed / 79 failed / 112 skipped of 9,481 — 25 known virtual-adapter LAN environment failures, 54 seam/shape failures fixed and delta-verified, 1 route-shadow split-run artifact proven standalone-green, +2 seam regression tests after the raw run; no single green full run claimed), tabs 406 PASS + smoke 155 PASS, probe 42/42, shape 1,352 routes / 111 modules / 188 tables / Alembic 72 (head `f3undo1a2b3`) / 186 JS / 702 test files (696 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 432,762 B gz source (406,568 B served wire after CSS comment-strip; budget 455,000, 22,238 B headroom), counts 729/4/0, local only, no push, owner laptop/phone retest pending). Phase 51 is complete (2026-12-17: Jarvis automation/extensions tools 94, UI44 chat parity, 181 settings, office 502 functions + 8 everyday tools, extract/RAG and auto-agent depth, perf/mobile first-load 426,415 B gz, 186 frontend JS, 693 test files (687 top-level), lazy 102/1,303, coverage 86.39% last measured; milestone 9,219 passed-equivalent / 0 genuine / 112 skipped of 9,356 collected (24 round-robin sections over 687 top-level files + integration 42/42 reconciled: raw 9,202 passed / 38 failed / 112 skipped — 25 known virtual-adapter LAN environment failures, 2 vision disk-full environment failures, 11 shape/genuine seam failures fixed and delta-verified; +4 fix tests after the milestone, affected files re-run; no single green full run claimed); tabs 406 PASS, smoke 155 PASS; then the owner stopped phases for now — fix-and-perfect only: owner Phase 50 laptop photo fixes first (local-model 47 s "hi": warm on select + keep-alive 30m + stable tiny context + plain-chat tool-loop skip + tool-description embedding cache + trivial-turn extraction skip/cap — measured qwen2.5:0.5b raw cold TTFT 4.68 s, warm 0.09 s; Sangam warm "hi" TTFT 0.11–0.48 s, select-warm 1.17 s, cold 15.7 s incl. first-chat warm-up overlap, not claimed fixed for the owner until his retest; composer More compact grouped menu with counters in a quiet meta line, on-screen clamp, closes on send/outside/Escape; stale "Why did the last reply fail?" hidden during a live reply; plain elapsed progress with fallback offer; calm single-opacity Thinking pulse); counts 729/4/0, Partials SG-0095/SG-0184/SG-0189/SG-0676; Phase 44 pushed `805c5ee4`, Phase 50 pushed `bf07a074` and pulled/retested on the owner's laptop, post-Phase-50 fix work local only, no push without a fresh explicit instruction; owner retest pending, wake word honestly not shipped). Fix-and-perfect round 7 FINAL (2026-12-18; phases stopped, no push, no new features): 102 numbered defect/fix groups total (83 milestone + UIUX 10 + submission 7 + customer 2, records docs/planning/fix7/FIX7-UIUX.md, FIX7-SUBMIT.md, FIX7-CUSTOMER.md); UIUX measured WCAG AA on all 36 screens light+dark (worst text leaf 4.65:1 light / 5.02:1 dark; placeholder + field-boundary contrast, 44px first-screen/composer targets, skip link, named landmarks, label-in-name, theme-color, plain voice words; probe 9/9); submission first-open/demo/startup stabilized (clean console, calm banner+logs, Python detection, honest README quick-start + demo script; probe 30/30); customer journeys end-to-end 48/48 (exact-name tool never narrowed away, quick-note content alias); final seam fixes (README stale push state corrected — Phase 50 pushed bf07a074 and retested, post-Phase-50 local only; ruff 21 errors in the new probes/test fixed, tests clean; tabs heap check symmetric two-batch min-of-samples, standalone 0.5MB; /auth/status definite HTTP error now reaches the saved-session retry dialog after 3 quick attempts instead of 90s still-starting, smoke fixture moved /auth/me -> /auth/status); delta verification 191 passed (test_fix7_uiux/submit/customer + auth/startup/tool-selection/deferred/screens/design-tokens/docs-drift/jarvis neighbours, isolated --cached-embeddings /dev/shm/f7d); browser tabs 406 + smoke 155 PASS (561) rerun on the merged frontend; gates green (slop 0 FAIL/1 WARN, icons clean, skills 46, reference 95, ruff tests clean, frontend 186 modules parse + link, duplication route duplicates=0); shape 1,352 endpoint rows / 111 route modules / 1,282 protected + 18 public router routes / 2,374 OpenAPI paths / 188 tables / Alembic 75 (head f7sec1a2b3c4) / 186 JS / 733 test files (727 top-level) / 30 tabs / 94 tools / 181 settings / first-load 453,064 B gz source (budget 455,000, 1,936 B headroom) / 2,024 commits incl. final commit; suite 9,752 passed-equivalent / 0 genuine / 112 skipped of 9,889 = milestone 9,731/0/112 of 9,868 + 21 new tests delta-verified on top (no full rerun claimed, no single green full run claimed); counts 729/4/0; honest remaining: owner laptop/phone/Windows retest pending after a push he instructs (nothing post-Phase-50 on his laptop, no push made), 4 Partials stay Partial (SG-0095, SG-0184, SG-0189, SG-0676), wake word not shipped, cold local-model first reply seconds-scale, QR lifecycle not exercisable in this VM, desktop-density/semantic-colour/code-palette notes in FIX7-UIUX.md; no zero-defect claim. Milestone before UIUX/submission/customer merge: Fix-and-perfect round 7 COMPLETE (2026-12-18; phases stopped, 83 numbered defects/fix groups merged (chat/voice 33, Jarvis 19, screens 7, speed 5, reliability 4, security 12, blackbox 3) + seam fixes (advisor providers user_id NameError, undo workflow-definition RecursionError guard, doctor router include idempotent under module reload, parseSSE final-frame acceptance opt-in for chat only so agent/team truncation detection stays strict, pasted-file upload keeps placeholder name, shape/first-load/OpenAPI pins re-based to measured truth), milestone 9,731 passed-equivalent / 0 genuine / 112 skipped of 9,868 collected (24 round-robin sections over 726 top-level files + integration reconciled: raw 9,701 passed / 55 failed / 112 skipped — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 30 seam/shape failures fixed and delta-verified; no single green full run claimed), browser tabs 406 + smoke 155 PASS (561), gates green (slop 0 FAIL/1 WARN, icons, skills 46, reference 95, ruff tests clean, frontend 186 modules parse + link, duplication route duplicates=0), shape 1,352 endpoint rows / 111 route modules / 1,282 protected + 18 public router routes / 2,374 OpenAPI paths / 188 tables / Alembic 75 (head `f7sec1a2b3c4`) / 186 JS / 730 test files (726 top-level) / 30 tabs / 94 tools / 181 settings / first-load 452,280 B gz source (319,548 B served wire; budget 455,000), counts 729/4/0, local only, no push, owner retest pending; UIUX + submission + customer-requirements batches pending merge by coordinator, who will amend final numbers). Fix-and-perfect round 5 is complete (2026-12-18; phases stopped, 114 numbered defects/fix groups merged (chat/voice 45, Jarvis 36, screens 11 groups, speed 5, reliability 6, security 10, blackbox 1) + 4 genuine seam fixes (idle cap above the declared tool bound, contiguous-only dropped-event sequence advance, citation update survives the final reply, status lines keep their live region), milestone 9,554 passed-equivalent / 0 genuine / 112 skipped of 9,691 collected reconciled in 24 sections + integration 42/42 (raw 9,487 passed / 83 failed / 9 errors / 112 skipped; 25 known virtual-adapter LAN failures; no single green full run claimed), tabs 406 + smoke 155, shape 1,352 endpoint rows / 111 route modules / 188 tables / Alembic 73 (head `f5sec1a2b3c4`) / 186 JS / 716 test files (710 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 178 icons / 46 skills / first-load 441,750 B gz source (314,746 B served wire; budget 455,000), counts 729/4/0, local only, no push, owner retest pending, wake word honestly not shipped). Fix-and-perfect round 4 is complete (2026-12-18; phases stopped, 92 numbered defects/fix groups merged (chat/voice 28, Jarvis 37, screens 7 CLS groups, speed 3, reliability 4 groups, security 12, blackbox 1), milestone 9,443 passed-equivalent / 0 genuine / 112 skipped of 9,580 collected (24 round-robin sections over 703 top-level files + integration 42/42 reconciled: raw 9,397 passed / 39 failed / 31 errors / 112 skipped of 9,579 — 25 known virtual-adapter LAN environment failures (batch6 17 + p7-qr 6 + p23-link 2), 14 seam/shape failures fixed and delta-verified, 31 disk-full split-run errors in section 7 proven green standalone in the delta set, +1 seam regression test after the raw run; no single green full run claimed), tabs 406 PASS + smoke 155 PASS, shape 1,352 routes / 111 modules / 188 tables / Alembic 72 (head `f3undo1a2b3`) / 186 JS / 709 test files (703 top-level) / 30 tabs / 94 tools / 46 step types / 181 settings / 49 tokens / 20 artwork / 68 variants / 178 icons / 46 skills / lazy 102/1,303 / first-load 436,313 B gz source (325,270 B served wire after JS/HTML/CSS comment-strip, -20% vs round 3 wire 406,568; budget 455,000, 18,687 B headroom), counts 729/4/0, local only, no push, owner retest pending). Sangam runs from code (`python start.py`) — there is no
packaged installer build. A self-hosted deployment can set
`DEPLOYMENT_UPDATE_VERSION=1.1.0` in its backend environment or `.env` to
announce a newer approved release. Sangam reads the value locally.

**Appearance / themes:** five modes — Light (Paper, default), Dark (Ink), System (follows
the OS), High contrast, OLED black — plus font family (Sangam / system / serif), font size 11–20, density (comfortable /
compact / roomy) and code theme, all in Settings → Appearance and applied live with no
reload. Advanced users can override **49 theme tokens** (accent, surfaces, text,
borders, semantic colours, code chrome, corner radii) in the visual **Theme Studio**
(Settings → Appearance → Theme Studio): colour pickers with hex fields, radius
sliders, a live preview strip, named saved themes, JSON import/export and a
labelled reset ladder. The Studio has a dedicated **Accent** section — a free
colour picker (hex/rgb input too) with Amber, Blue and Teal as one-click swatches;
an overridden accent auto-derives its soft/on-accent pair with a
WCAG AA contrast guard (`docs/extensions/CONTRACT.md`), and a saved theme also
captures the accent preset active when it was saved. Density has three steps
(compact / comfortable / roomy, applied app-wide); line spacing
(`lineHeight` — Compact to Extra roomy), letter spacing, exact chat
width, space between messages and wrapping long code lines are plain
Appearance/Chat settings too.

**Tabs tip:** press `Ctrl+P` for the command palette. The pinned Chat tab is always
open; use the "+" picker or the command palette to open any feature as an independent tab (the sidebar itself stays minimal: New chat, Search, your chat history, and your profile — with a toggle to close and reopen it).

---

## 📂 What it handles

| Format | Support |
|---|:---:|
| PDF, DOCX, XLSX, PPTX, ODT, ODS, ODP, CSV, TXT/Markdown, JSON, HTML/XML, source code | ✅ |

**RAG pipeline:** extracted → chunked → embedded → retrieved → only the useful parts
of the document reach the model's context.

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python + FastAPI (modular monolith) |
| Frontend | Vanilla JavaScript SPA (no build step) |
| Database | SQLite + SQLAlchemy (async) |
| LLM access | LiteLLM + native provider adapters |
| Vector store | ChromaDB |
| Deployment | Docker / Docker Compose / one-command launcher |

---

## 🔐 Security & Privacy

- Provider API keys encrypted at rest (Fernet, `MASTER_KEY`)
- scrypt password hashing; HTTP-only cookies; CSRF protection
- Login lockout; rate limiting; security headers
- Opt-in LAN pairing (same Wi-Fi): QR/code + mandatory host approval; per-device
  Bearer tokens (SHA-256-hashed server-side), revocable. TLS is optional —
  the host can generate a self-signed certificate and turn on "require TLS"
  (`LAN_REQUIRE_TLS`, off by default); it is not on by default
- Local-first analytics, opt-in
- Guarded execution: approvals, sandbox/worktree default for code runs, Docker
  isolation where available (honestly warned where not)

> Not designed for direct public-internet exposure without extra hardening.
> See [`SECURITY.md`](SECURITY.md).

---

## Export and import

| Content | Where to export | Format |
| --- | --- | --- |
| Conversation | Share or export in Chat History | UTF-8 Markdown or version 1 Sangam JSON. JSON includes ordered messages, model identifiers, timestamps and attachment references. |
| Message | More message actions, then Download Markdown | UTF-8 Markdown with the saved text. |
| Project | Projects, then Export project | Versioned JSON. Version 1 includes project settings, plan and linked metadata. Use the source-text option for version 2, which includes supported source excerpts and document content. Import creates a new project. |
| Saved artifact | Work → Saved outputs, then Download | Documents export to PDF/Word/OpenDocument (.odt)/HTML/Markdown/text and more; spreadsheets to Excel or OpenDocument (.ods) (real formulas kept) or CSV; slides to positioned PowerPoint/OpenDocument (.odp)/PDF or a printable handout; posters to PNG/JPG/SVG; source text for code and flow diagrams, SVG for saved SVG diagrams, JSON for charts. The download uses the selected saved revision. |
| Memories | Knowledge, then Export JSON | A JSON array of all visible saved memories. |
| Preferences | Settings, then Export | `sangam-settings.json` is a UTF-8 JSON object keyed by preference name. Import previews differences and applies the reviewed values together. Provider keys and credentials are stored separately. |

New documents uploaded through Files or Chat can be downloaded with their original bytes under **Download original**. Older uploads without a recorded owner still offer their extracted-text preview.

To restore a conversation, open the command palette with Ctrl+P or Cmd+P and choose **Import conversation JSON**. Select a Sangam transcript up to 32 MiB and review its title and message count before importing. The import creates a private conversation with fresh IDs and restores the text and timestamps. Keep the original JSON for its attachment references.

## 🧪 Testing

```bash
# from the repo root
venv\Scripts\python.exe -m pytest tests -v          # full suite (Windows; tests are forced onto temporary in-memory data and refuse live data — see "On a Windows laptop" above)
venv/bin/python scripts/run_isolated_tests.py --cached-embeddings --scratch-dir /dev/shm/sangam-suite   # full suite (Linux; plain `pytest tests` fails at collection in this shell — use the isolated runner)
node --experimental-vm-modules scripts/check_frontend_modules.mjs   # frontend parse+link
```

The test tree covers auth, document/RAG, streaming, agents, teams, memory, research,
knowledge graph, artifacts, media pipeline, security, QA helpers, and the tab shell.

The **Browser release checks** CI job runs two isolated Chromium suites for
streaming, state restoration, tabs, attachments and provider switching. The gate
fails if either suite fails or skips a check. The app suite starts its own
temporary backend and uses a test provider.

```bash
# Run from the repo root with Python 3.11+ in the application's environment.
python -m pip install playwright==1.64.0
python -m playwright install chromium
python -X utf8 scripts/verify_browser_release.py --download-fixtures
```

Use `python -m playwright install --with-deps chromium` to install system
dependencies on a fresh Linux host. The release command checks the hashes of the
renderer bundles in `test-results/`. Omit `--download-fixtures` to reuse the
verified cache without downloads.

Run `python -X utf8 tests/e2e/verify_app_smoke.py --visual-only` to compare
the Chat shell at desktop, tablet and mobile widths in light, dark and high
contrast. The [baseline notes](tests/e2e/visual-baselines/README.md) describe
how to review a difference and update the references.

---

## ⭐ Contributing

Focused PRs welcome. Keep the vanilla-JS/no-build frontend, the modular-monolith
backend, and the local-first, guardrails-first philosophy. Run the test suite before
submitting.

## 📄 License

MIT — see [`LICENSE`](LICENSE).

---

<div align="center">

### Sangam

**One app. Every model. Every task. Your tabs.**

</div>
