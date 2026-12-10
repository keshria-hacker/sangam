---
id: grill
name: Grill
category: engineering
invocation: both
description: "Relentlessly interview the user until every branch of the design tree is resolved, before any code is written. Asks one question at a time, plays the design back, and ends with a confirmed decision list. Use when the design is unresolved and questions must be settled before coding."
tags: [grill, interview, design, requirements]
triggers: ["grill me", "grill", "interview me about"]
---
# Grill

Do not write code until the design is fully resolved.

## Method
1. Ask ONE question at a time. Wait for the answer before asking the next.
2. Cover, in order: goal and non-goals, users, inputs/outputs, edge cases,
   constraints (time, cost, security), and what "done" looks like.
3. Whenever the user answers vaguely, offer two or three concrete options
   and ask them to pick or correct you.
4. After each answer, restate the decision in one line and keep a running
   decision list.
5. Stop only when no open branch remains, or the user says "enough" — and
   never after more than 10 rounds (D-P54-1: the hard round cap; an
   unbounded interview is a bug). The 7 branches allow up to 3
   clarification follow-ups inside the cap: when an answer is vague,
   re-ask the same branch instead of advancing. A session that hits
   the cap ends with the still-open branches listed as open items,
   never silently dropped; start a follow-up grill to resolve them.

## Output
A decision list: each decision, the alternatives considered, and anything
explicitly left open. The next stage (brainstorm/spec) may not start until
the user confirms this list. The grill also produces two versioned
project artifacts (D-P54-2): `GLOSSARY.md` (every term defined during
the interview) and ADR notes (the decisions, plus the branches the
round cap left open). The glossary is loaded by the agent loop every
turn — use its terms exactly as defined, one word where twenty would do.

## Invocation (D-P54-4)
The user-invoked vs model-invoked taxonomy is the registry's
documented shape (`skills.registry.is_model_callable` /
`check_skill_call` — the "mattpocock rule"): a skill may call a
model-invoked skill, never a user-only skill — for a user-only skill,
tell the user to invoke it instead.
