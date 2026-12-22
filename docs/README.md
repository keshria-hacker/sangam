# Sangam documentation

Start with the [project README](../README.md) — what Sangam is and
how to run it. This page is the map for everything else.

**Current state, one line:** version 1.0.0 ·
729 Implemented / 4 Partially / 0 Not implemented of 733 ·
Phase 51 perfecting the existing app on the clean
`development-one` branch. Not claimed perfect — the owner's
laptop retest is the real proof.

Live detail: [planning/CURRENT_STATE.md](planning/CURRENT_STATE.md)

---

## I want to…

| Goal | Read |
|---|---|
| See everything Sangam can do | [ALL_IN_ONE_COVERAGE.md](ALL_IN_ONE_COVERAGE.md) |
| Run / operate Sangam | [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md) |
| Build the desktop app | [../desktop/README.md](../desktop/README.md) |
| Understand how it is built | [../ARCHITECTURE.md](../ARCHITECTURE.md) |
| Understand the design | [../DESIGN.md](../DESIGN.md) |
| Know the current state | [planning/CURRENT_STATE.md](planning/CURRENT_STATE.md) |
| Continue the work (next agent) | [../AGENTS.md](../AGENTS.md), then [planning/HANDOVER.md](planning/HANDOVER.md) |
| See the requirements | [planning/requirements/](planning/requirements/README.md) |
| See user journeys | [planning/EPICS.md](planning/EPICS.md) |
| See all 122 given projects/links | [planning/ALL_GIVEN_LINKS.md](planning/ALL_GIVEN_LINKS.md) |
| Check feature-by-feature status | [planning/FEATURE_TRACEABILITY.json](planning/FEATURE_TRACEABILITY.json) |
| See test evidence | [TEST_EVIDENCE.md](TEST_EVIDENCE.md) |

---

## Where things live

```text
README.md            short front door (depth via links)
ARCHITECTURE.md      system design and API surface
DESIGN.md            visual language
AGENTS.md            entry point for AI agents
docs/                guides and maps (this folder)
docs/planning/       state, requirements, handover, history
desktop/             desktop app + installer
mainfiles/backend/   FastAPI backend
mainfiles/frontend/  vanilla-JS frontend
tests/               test suite
scripts/             verification scripts
```

Historical batch/phase records are history, not current truth.
When a document and `planning/CURRENT_STATE.md` disagree,
CURRENT_STATE wins.
