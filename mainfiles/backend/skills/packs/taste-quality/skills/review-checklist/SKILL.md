---
id: review-checklist
name: Review Checklist
category: engineering
invocation: both
description: "Severity-tiered code review: report every finding as blocker, suggestion, or nit on one shared scale, so reviews from different reviewers are comparable and blockers can never hide in prose. Use when reviewing a change and findings must be severity-tiered and comparable."
tags: [review, checklist, severity, code-review]
triggers: ["review this", "check this change", "review the diff"]
version: 1.3.0
last_reviewed: 2026-12-08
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
`docs/planning/UI_FINISH_GATE.md` (eight items: slop checker clean,
rendered consistency checker passes, tokens used, reduced motion
respected, focus order sane, empty/error/loading states present,
theme contrast check on every saved theme, recorded with browser
evidence). Enforce the checkable parts, don't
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

## Theme rules (Phase 2D, FIN-1 — 2026-12-08)

A UI change that touches theming is also judged on these (contract:
`docs/extensions/CONTRACT.md`; token set: `shared/theme_tokens.js`):

- A theme-token change outside the 41-token allowlist is a
  🔴 blocker — the allowlist is the customisation boundary; type/spacing/
  layout tokens, shadows and the syntax-highlight palette stay internal.
- A derived accent pair (`--accent` → `--accent-soft` / `--on-accent`)
  that fails WCAG AA (4.5:1) on the computed-style probe is a
  🔴 blocker — the guard guarantees derived pairs by construction, so a
  failing probe means the derivation itself is broken, not the choice.
- An explicit `--on-accent` override with low contrast is a
  🟡 suggestion, never a blocker — the guard covers derived pairs only
  and an explicit override is the user's own choice (D-FIN-1-3).
- Any free-form stylesheet field / arbitrary CSS injection is a
  🔴 blocker (D-FIN-4) — stored styles run in every surface and make
  breakage unreproducible. The token set is the boundary.
- The theme-contrast check is the 8th finish-gate item (Phase 2D FIN-2,
  D-FIN-2-3): every saved theme's effective accent/on-accent and
  text/background pairs are probed against WCAG AA (4.5:1) by
  `checkThemeContrastPairs()` in `shared/saved_themes.js`, live in the
  Theme Studio. A derived pair that fails AA is a 🔴 blocker (the guard
  guarantees derived pairs by construction); an explicit low-contrast
  pair only warns live and is a 🟡 suggestion, never a blocker.
