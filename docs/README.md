# Sangam documentation

Start with the [project README](../README.md) — what Sangam is, its current
state, and how to run it. This page is the map for everything else.

Current state in one line: version 1.0.0, 729 Implemented / 4 Partially
implemented / 0 Not implemented of 733 requirements, Phases 15–50 and
fix-and-perfect rounds 1–50 complete, Phase 51 in progress (batches
1–23 merged, desktop hang fix at `7e9753a6`; owner deadline
2026-12-21 18:00 IST, no ZIP right now). Sangam is not claimed perfect; the
owner's laptop and phone retest is the real proof. Wake word is not shipped.

## Using and running Sangam

| Document | What it covers |
|---|---|
| [../README.md](../README.md) | Overview, features, run from code, Windows plain steps, phone linking, desktop app when built |
| [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md) | Day-to-day operation: where data lives, backup/restore, operator tools, GitHub snapshot pushes |
| [../desktop/README.md](../desktop/README.md) | Desktop app: build `Sangam.exe` on Windows (one line), install + Windows Search (built batch 20, hardened batch 21, Windows-unproven); frozen Linux first-open proved batch 21, ZIP contents and plain user steps, your data |
| [ALL_IN_ONE_COVERAGE.md](ALL_IN_ONE_COVERAGE.md) | Verified capability map — what is actually built, entry by entry |
| [../SECURITY.md](../SECURITY.md) | Security posture and limits |
| [planning/fix7/FIX7-SUBMIT.md](planning/fix7/FIX7-SUBMIT.md) | Short, honest demo/evaluation script |

## Design and architecture

| Document | What it covers |
|---|---|
| [../ARCHITECTURE.md](../ARCHITECTURE.md) | System design and the full API surface (§13.2) |
| [../DESIGN.md](../DESIGN.md) | Sangam's visual language: paper/chalk soul, plain language first, calm loading |
| [DESIGN.md](DESIGN.md) | Design systems inside Sangam |
| [connectors/CUSTOM_CONNECTOR.md](connectors/CUSTOM_CONNECTOR.md) | Building a custom connector |
| [extensions/CONTRACT.md](extensions/CONTRACT.md) | Extension and theme-token contract |
| [planning/EPICS.md](planning/EPICS.md) | The user journey as epics and stories, with points |

## State, evidence and history

These are records, not marketing. Where a record and the code disagree,
the code and a fresh test run win.

| Document | What it covers |
|---|---|
| [planning/RESUME.md](planning/RESUME.md) | Source of truth for continuation: current state, verified baseline, next steps, gates |
| [planning/HANDOVER.md](planning/HANDOVER.md) | Complete handover: vision, current state, architecture map, run/test/build, rules, gates, residuals, how another AI refines and returns work |
| [planning/ALL_GIVEN_LINKS.md](planning/ALL_GIVEN_LINKS.md) | All 122 given links/projects numbered, duplicates counted once, credit pointers |
| [planning/requirements/README.md](planning/requirements/README.md) | Jarvis requirements programme REQ-A…REQ-L (116 numbered links; #117–#122 UI references in ALL_GIVEN_LINKS) |
| [planning/FEATURE_TRACEABILITY.json](planning/FEATURE_TRACEABILITY.json) | All 733 requirements with status and evidence, including the 4 Partial rows (SG-0095, SG-0184, SG-0189, SG-0676) |
| [planning/CODEX_PROGRESS.md](planning/CODEX_PROGRESS.md) | Development history and checkpoints |
| [../CHANGELOG.md](../CHANGELOG.md) | Release changes and upgrade notes |
| [TEST_EVIDENCE.md](TEST_EVIDENCE.md) | How to verify the test-suite claim |
| [planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md](planning/WHITE_BLACK_BOX_VERIFICATION_2026-12-16.md) | White-box and black-box verification record |
| [planning/PHASE51-PLAN.md](planning/PHASE51-PLAN.md) | What comes after round 50: features working first, then fuller customization |
| [planning/DESKTOP_APP_REQUIREMENT.md](planning/DESKTOP_APP_REQUIREMENT.md) | Desktop app requirement: own window, browser must not open, options and honest limits |
| [../THIRD_PARTY_CREDITS.md](../THIRD_PARTY_CREDITS.md) | Reference projects and third-party credit |

Dated audits kept as history (superseded numbers are marked in each
file; do not quote them as current state):
[AUDIT_2026-10-26.md](AUDIT_2026-10-26.md),
[STUDIO_AUDIT.md](STUDIO_AUDIT.md),
[UI_SIMPLIFICATION.md](UI_SIMPLIFICATION.md),
[REPO_COVERAGE.md](REPO_COVERAGE.md),
[audit/](audit/) and the root [FIX_LOG.md](../FIX_LOG.md).
Root records: [AGENTS.md](../AGENTS.md) (development rules),
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) (vendored-library
notices). Repository layout and what is git-ignored are in the
[project README](../README.md); every maintenance script is indexed in
[../scripts/README.md](../scripts/README.md).

Per-round fix records live under `planning/fix<N>/` (for example
`planning/fix50/`), and older audits under `docs/` and `planning/` are kept
as dated records. A dated audit describes the tree on its date; it is not a
claim about today's tree unless it says so.
