---
id: review-checklist
name: Review Checklist
category: engineering
invocation: both
description: "Severity-tiered code review: report every finding as blocker, suggestion, or nit on one shared scale, so reviews from different reviewers are comparable and blockers can never hide in prose. Use when reviewing a change and findings must be severity-tiered and comparable."
tags: [review, checklist, severity, code-review]
triggers: ["review this", "check this change", "review the diff"]
version: 1.1.0
last_reviewed: 2026-12-07
---

# Review Checklist

Severity-tiered review on one shared scale (see
`backend/teams/review_schema.py`, which parses this format).

## The scale

- 🔴 blocker — must fix before merge. A run cannot finish with an
  open blocker unacknowledged. Cite the exact lines.
- 🟡 suggestion — should fix; may ship with a recorded reason.
- 💭 nit — polish only; never blocks, never inflates a report.

Write findings as tiered lines, one per line:

- 🔴 blocker: <what> — <problem> — <fix>
- 🟡 suggestion: <what> — <problem> — <fix>
- 💭 nit: <what>

## Rules

- Concrete case or no finding: never guess a pitfall from the task
  text; every finding cites real lines.
- Untiered prose is not a finding and must not be counted.
- End with a verdict: `blocked` when any blocker is open, otherwise
  `pass`, plus what was not checked.
- A suggestion shipped without a recorded reason is a process miss,
  not a code miss — say so.

## Design-slop gate

A UI change is not done until it passes the finish gate in
`docs/planning/UI_FINISH_GATE.md` (seven items: slop checker clean,
rendered consistency checker passes, tokens used, reduced motion
respected, focus order sane, empty/error/loading states present,
recorded with browser evidence). Enforce the checkable parts, don't
just read them:

- Run the design-slop checker (`design-slop-check.py`, in the repo
  `scripts/` directory) — exit 0 required (0 FAIL; the one
  documented SLOP-07 WARN for the deliberate 10px/12px card-radius split
  is allowed). A new hardcoded colour, spacing, or px value is a
  🔴 blocker unless it is a token, a data-driven value, or covered by a
  waiver in `design-slop-waivers.json` (same directory) with a reason.
- Run `tests/e2e/verify_responsive.py` — exit 0 required: every touched
  surface at 1280 / 768 / 390 with no overflow, no element sticking out,
  no tap target under 24px at 390px, no below-AA contrast, no content
  missing at the narrow width; dialogs fit the viewport.
- A change that passes the tests but looks wrong in the rendered page
  still fails — behaviour wins over counts. Read the rendered page.
