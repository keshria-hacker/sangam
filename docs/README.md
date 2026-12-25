# Sangam documentation

Start with the [project README](../README.md) for a short overview.
The [user guide](../USER_GUIDE.md) explains setup and features.
This page is the map to deeper project documents.

The current programme state and exact next step are in
[planning/CURRENT_STATE.md](planning/CURRENT_STATE.md). Historical
records are not current status.

## Guides

| Topic | Document |
|---|---|
| All capabilities and evidence | [ALL_IN_ONE_COVERAGE.md](ALL_IN_ONE_COVERAGE.md) |
| Run and operate Sangam | [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md) |
| Build the desktop app | [../desktop/README.md](../desktop/README.md) |
| Architecture and interface design | [../ARCHITECTURE.md](../ARCHITECTURE.md) · [../DESIGN.md](../DESIGN.md) |
| Security | [../SECURITY.md](../SECURITY.md) |
| Tests and evidence | [TEST_EVIDENCE.md](TEST_EVIDENCE.md) |

## Planning and requirements

| Topic | Document |
|---|---|
| Current state and handover | [CURRENT_STATE.md](planning/CURRENT_STATE.md) · [NEXT_AGENT.md](planning/NEXT_AGENT.md) |
| Requirements and user journeys | [Requirements](planning/requirements/README.md) · [EPICS.md](planning/EPICS.md) |
| Feature status and given links | [FEATURE_TRACEABILITY.json](planning/FEATURE_TRACEABILITY.json) · [ALL_GIVEN_LINKS.md](planning/ALL_GIVEN_LINKS.md) |
| Registry and test coverage | [REQUIREMENT_REGISTRY.md](planning/REQUIREMENT_REGISTRY.md) · [ACCEPTANCE_TEST_COVERAGE.md](planning/ACCEPTANCE_TEST_COVERAGE.md) |
| Extensions and custom connectors | [Extension contract](extensions/CONTRACT.md) · [Connector guide](connectors/CUSTOM_CONNECTOR.md) |

## Repository map

```text
AGENTS.md              contributor and agent entry point
docs/planning/         current state, requirements and history
desktop/               desktop app and installer
mainfiles/backend/     FastAPI backend
mainfiles/frontend/    HTML, CSS and JavaScript frontend
tests/ and scripts/    tests, verification and maintenance
```

Counts and completion claims belong with their date and evidence.
Implemented does not mean verified on every real device; open work
stays labelled as open.
