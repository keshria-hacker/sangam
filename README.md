<div align="center">

<img src="docs/header.webp" alt="Sangam — All-in-one AI workspace" width="100%" />

**One app. Every model. Every task. Your tabs.**

Sangam is a local-first workspace for one person. Chat, agents,
code, research, documents, design, voice, images and everyday tools
live together on your computer.

</div>

---

## What Sangam does

- Chat and work with agents, with visible activity and approval for
  consequential actions.
- Create and edit documents, spreadsheets, slides, diagrams, images
  and audio.
- Research, manage knowledge, use everyday tools and build
  automations.
- Connect a cloud provider, run a local model, or use Sangam's
  non-AI tools without a model or API key.

See the [user guide](USER_GUIDE.md) for setup and feature details,
or the [capability map](docs/ALL_IN_ONE_COVERAGE.md) for the
evidence-backed feature list.

## Start Sangam

You need Python 3.11 or newer and a modern browser. From the
repository root, run:

```bash
python start.py
```

On Windows, you can run `start.bat`. Sangam opens in your browser.
The first launch guides you through creating a local account.

To connect a provider, add its key yourself in **Settings →
Provider API Keys**. Never put API keys in chat or source files.
For a free local model, install [Ollama](https://ollama.com) and
choose a model in Sangam.

For a Windows desktop build, see the
[desktop guide](desktop/README.md).

## Safety and honest status

Sangam keeps your prompts and local data on your computer. Email
does not send automatically, AI-drafted automations do not activate
automatically, and consequential actions require approval.

Sangam is not claimed perfect. See
[the current state](docs/planning/CURRENT_STATE.md) for open work,
counts and the exact next step.

## Read more

| Topic | Guide |
|---|---|
| Setup and using the features | [User guide](USER_GUIDE.md) |
| All documentation | [Documentation map](docs/README.md) |
| System design | [Architecture](ARCHITECTURE.md) |
| Interface and themes | [Design](DESIGN.md) |
| Requirements and journeys | [Requirements](docs/planning/requirements/README.md) · [Epics](docs/planning/EPICS.md) |
| Security and deployment | [Security](SECURITY.md) |
| Agent instructions and handover | [AGENTS.md](AGENTS.md) · [Next-agent handover](docs/planning/NEXT_AGENT.md) |
| Changes and third-party credits | [Changelog](CHANGELOG.md) · [Notices](THIRD_PARTY_NOTICES.md) |

## Repository layout

```text
mainfiles/backend/    FastAPI backend
mainfiles/frontend/   HTML, CSS and JavaScript frontend
desktop/              Windows desktop app and installer
tests/                Unit, integration and browser checks
scripts/              Startup, verification and maintenance
docs/                 Guides, requirements and project state
```

Runtime data such as `.env`, databases and `SangamData/` is not
part of the source tree.

## License

MIT — see [LICENSE](LICENSE). Reference-project credits and notices
are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
