# Sangam documentation

Start with the [project README](../README.md) — what Sangam is,
how to start it, and what every feature does.

This page is the map for everything deeper. Detail lives
behind these links so the README can stay readable.

To get the code, use the `development` branch:

```bash
git clone -b development https://github.com/keshria-hacker/sangam.git
```

---

## Current state, in one place

**Version 1.0.0 — not perfect, and never claimed perfect.**

- 729 Implemented / 4 Partially implemented /
  0 Not implemented, of 733 requirements.
- The 4 Partial requirements stay Partial honestly:
  SG-0095 (by re-decision), SG-0184 and SG-0189 (need
  live-provider runs), SG-0676 (needs a live real-time
  voice engine). The wake word is not shipped.
- A stricter companion count reads 726 Implemented /
  4 Partially / 3 Not Verified.
- The full requirement registry holds 1,132 rows:
  733 core + 122 given entries + 240 big-app and other +
  37 programme and safety.
- The 122 given entries, recounted 2026-12-23 at freeze
  `84258f4a`: have 15, partial 84, missing 5, flagged 7,
  not-required 5, unverified 6.
- Gate R6, 2026-12-25, local run: 14,383 collected /
  14,270 passed / 0 failed / 113 skipped — reconciled
  shards, not one single green run, and not claimed passed.
- Windows proof is still owed: desktop build, installer,
  Windows Search, taskbar, microphone, real providers, and
  phone quality on the owner's real laptop and phone.

Live detail: [planning/CURRENT_STATE.md](planning/CURRENT_STATE.md).
When any document disagrees with that file, that file wins.

---

## I want to…

### Use Sangam

| Goal | Read |
|---|---|
| Start Sangam and learn the features | [../README.md](../README.md) |
| See everything Sangam can do, with evidence | [ALL_IN_ONE_COVERAGE.md](ALL_IN_ONE_COVERAGE.md) |
| Run, back up, and operate Sangam | [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md) |
| Build and install the desktop app | [../desktop/README.md](../desktop/README.md) |
| Understand safety and report a problem | [../SECURITY.md](../SECURITY.md) |

### Understand Sangam

| Goal | Read |
|---|---|
| Know the current state and next step | [planning/CURRENT_STATE.md](planning/CURRENT_STATE.md) |
| See how it is built | [../ARCHITECTURE.md](../ARCHITECTURE.md) |
| See the design and themes | [../DESIGN.md](../DESIGN.md) |
| See test evidence | [TEST_EVIDENCE.md](TEST_EVIDENCE.md) |
| See what changed, and when | [../CHANGELOG.md](../CHANGELOG.md) |

### Requirements and references

| Goal | Read |
|---|---|
| See the requirements | [planning/requirements/README.md](planning/requirements/README.md) |
| See the 1,132-row registry | [planning/REQUIREMENT_REGISTRY.md](planning/REQUIREMENT_REGISTRY.md) |
| See user journeys | [planning/EPICS.md](planning/EPICS.md) |
| See all 122 given entries | [planning/ALL_GIVEN_LINKS.md](planning/ALL_GIVEN_LINKS.md) |
| Check feature-by-feature status | [planning/FEATURE_TRACEABILITY.json](planning/FEATURE_TRACEABILITY.json) |
| See credits for reference projects | [../THIRD_PARTY_CREDITS.md](../THIRD_PARTY_CREDITS.md) |
| See third-party notices | [../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) |

### Build on Sangam

| Goal | Read |
|---|---|
| Work on Sangam (agents start here) | [../AGENTS.md](../AGENTS.md) |
| Continue the work (handover) | [planning/NEXT_AGENT.md](planning/NEXT_AGENT.md) |
| Add an extension | [extensions/CONTRACT.md](extensions/CONTRACT.md) |
| Add a custom connector | [connectors/CUSTOM_CONNECTOR.md](connectors/CUSTOM_CONNECTOR.md) |
| Read the license | [../LICENSE](../LICENSE) |

---

## Where things live

```text
README.md            front door: what Sangam is, how to start,
                     every feature in plain words
ARCHITECTURE.md      system design and API surface
DESIGN.md            visual language
AGENTS.md            entry point for AI agents working on Sangam
SECURITY.md          security policy and deployment notes
docs/                guides and maps (this folder)
docs/planning/       state, requirements, registry, handover,
                     history
desktop/             desktop app, build, and installer
mainfiles/backend/   FastAPI backend
mainfiles/frontend/  vanilla-JS frontend (no build step)
tests/               test suite
scripts/             verification and maintenance scripts
```

Your data (`SangamData/` and `.env`) is never in git.
Keep both together, and back both up together.

---

## How to read these documents honestly

- Historical batch and phase records are history, not
  current truth.
- Counts are quotable only with their date and denominator.
  A count without a date is not a claim.
- "Implemented" in a table is not the same as proved on the
  owner's Windows laptop and phone. That proof is still owed
  and is labelled that way wherever it matters.
- Parked and Partial items are labelled in the open. Nothing
  parked is described as shipped.
