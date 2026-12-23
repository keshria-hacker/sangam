<div align="center">

<img src="docs/header.webp" alt="Sangam — All-in-one AI workspace" width="100%" />

**One app. Every model. Every task. Your tabs.**

Sangam is a local-first AI workspace for one person — chat, agents,
code, research, documents, design, voice, images and automations in
one calm interface. It runs on your own computer, with a local model,
your own provider keys, or no model at all.

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

</div>

---

Current development focuses on speed, reliability and polish across existing tools.
See [verification and outstanding checks](docs/planning/CURRENT_STATE.md).

## What you get

| Area | In plain words |
|---|---|
| **Chat** | Streaming replies directly on the background — no white or black box. Expandable Thinking shows real steps. Hide removes provider text from view while keeping activity available. Failed sends keep your draft. |
| **Agents** | Tell Sangam anything and it does it inside Sangam — visibly, with undo and approval before delete, publish or spend. |
| **Code** | Write, edit and run code, with AI help or fully by hand. |
| **Create** | Documents, spreadsheets, slides, posters, diagrams, images, voice — most work with no AI at all. |
| **Research** | Deep-research reports with citations. Uncited claims are refused, not presented as fact. |
| **Workflows** | A plain-language automation builder. AI-drafted automations are never auto-activated. |
| **Calendar & email** | Events, reminders and an inbox with reply drafts. Email never auto-sends. |
| **Models** | Cloud providers or free local models (Ollama). One Sangam key for your other tools. |
| **Make it yours** | Themes, artwork, layout and type — one calm place: **Design your Sangam**. |
| **Phone** | Link your phone by QR code on the same Wi-Fi. |

Full capability map: [docs/ALL_IN_ONE_COVERAGE.md](docs/ALL_IN_ONE_COVERAGE.md)

---

## Run it

You need **Python 3.11–3.14** and a modern browser.
No API key is needed to open Sangam or use the no-AI tools.
Try `10 + 5` or `open calendar` in chat. Sangam handles these commands
itself even when you have a model selected.
When the source launcher detects Sangam already running, opening it again
does not restart it or end a chat.

```bash
git clone https://github.com/keshria-hacker/sangam.git
cd sangam
python start.py
```

Your browser opens by itself when Sangam is ready.
First screen is the welcome page — tap **Begin**, then create your
local account. That account lives only on this computer.

**Windows:** double-click `start.bat` instead, and keep that window open.
After updating Sangam, press `Ctrl+Shift+R` once in the Sangam tab.

**Add a model:** run a free local model with
[Ollama](https://ollama.com) (for example `ollama pull qwen2.5:0.5b`),
or paste a provider key in **Settings → Provider API Keys** —
paste keys there yourself, never send a key in chat.

**Link your phone:** same Wi-Fi, then **Settings → Devices** →
**Link your phone**, scan the QR code and approve the phone.
The first time, turning phone linking on means one
restart needed. QR pairing itself works on a real phone
(first success 2026-12-16); mobile-quality retest is still pending.

| Service | Address |
|---|---|
| App | `http://127.0.0.1:5500` |
| Backend API | `http://127.0.0.1:8001` |
| API docs | `http://127.0.0.1:8001/docs` |

Docker: `docker compose -f docker-compose.all.yml up -d`

---

## Desktop app (Windows)

Sangam opens in its own window — the browser does not open.

```text
desktop\build-desktop.bat
```

That builds `dist\Sangam\Sangam.exe`. Double-click it and Sangam opens.
Then run `desktop\install\install-sangam.bat` to install it like other
apps: Start menu, desktop shortcut, and Windows Search finds "Sangam".

Honest limit: PyInstaller does not cross-compile, so the `.exe` is
built on Windows. Keep your `SangamData` folder and `.env` file when
updating — they hold your data.

Guide: [desktop/README.md](desktop/README.md)

---

## Current state

- **Version 1.0.0** · **729 Implemented / 4 Partially** implemented /
  0 Not implemented of 733 requirements.
- Phases 15–50 complete; fix-and-perfect round 50 is complete.
  Phase 51 (perfect the existing app first) is in progress on the
  clean `development-one` branch.
- Not perfect yet — the owner's Windows laptop retest is the real proof.

Details, honestly kept in one place:
[docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md)

---

## Learn more

| You want | Click |
|---|---|
| Everything Sangam can do | [docs/ALL_IN_ONE_COVERAGE.md](docs/ALL_IN_ONE_COVERAGE.md) |
| Current state and next steps | [docs/planning/CURRENT_STATE.md](docs/planning/CURRENT_STATE.md) |
| How it is built | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Design and themes | [DESIGN.md](DESIGN.md) |
| All documentation | [docs/README.md](docs/README.md) |
| Requirements | [docs/planning/requirements/](docs/planning/requirements/README.md) |
| User journeys (epics) | [docs/planning/EPICS.md](docs/planning/EPICS.md) |
| Handover for the next agent | [docs/planning/HANDOVER.md](docs/planning/HANDOVER.md) |
| All 122 given projects/links | [docs/planning/ALL_GIVEN_LINKS.md](docs/planning/ALL_GIVEN_LINKS.md) |
| Security | [SECURITY.md](SECURITY.md) |
| Changes | [CHANGELOG.md](CHANGELOG.md) |
| Working on Sangam (agents) | [AGENTS.md](AGENTS.md) |

---

## Repository layout:

```text
start.py / start.bat / start.sh   one-command launcher
desktop/                          desktop app (own window, Windows build)
mainfiles/backend/                FastAPI backend
mainfiles/frontend/               vanilla-JS frontend (no build step)
mainfiles/config/                 provider config + skill packs
tests/                            test suite
scripts/                          verification and maintenance scripts
docs/                             documentation (start: docs/README.md)
ARCHITECTURE.md                   system design
DESIGN.md                         visual language
```

Runtime data (`.env`, database, uploads, `SangamData/`) is never in git.

---

## Testing

```bash
# Windows, from the repo root
venv\Scripts\python.exe -m pytest tests -v

# Linux, isolated runner
venv/bin/python scripts/run_isolated_tests.py --cached-embeddings --scratch-dir /dev/shm/sangam-suite
```

Tests use temporary data only and refuse to touch your real data.

---

## License

MIT — see [LICENSE](LICENSE).
Reference projects are credited in
[THIRD_PARTY_CREDITS.md](THIRD_PARTY_CREDITS.md);
their names and branding do not appear inside Sangam.

<div align="center">

**Sangam — One app. Every model. Every task. Your tabs.**

</div>
