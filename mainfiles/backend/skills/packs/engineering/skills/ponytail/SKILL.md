---
id: ponytail
name: Ponytail
category: engineering
invocation: both
description: "Reuse-first code work: before writing code, stop at the first ladder rung that holds — need, existing code, stdlib, platform, installed dependency, one-liner, then the minimum that works with one small test. Review, audit, and debt-harvest commands included. Use when writing code, reviewing a change, auditing the repo, or listing shortcut debt."
tags: [ponytail, reuse-first, reuse-ladder, review, audit, debt]
triggers: ["/ponytail-review", "/ponytail-audit", "/ponytail-debt", "reuse ladder", "reuse-first", "shortcut debt"]
---
# Ponytail

The best code is the code you never wrote. Be lazy about the solution,
never about reading.

## The reuse ladder

Before writing code, stop at the first rung that holds. The ladder runs
*after* understanding the problem.

1. Does this need to exist at all? Say no when the goal is already met.
2. Is it already in this codebase? Use the existing code, helper, or pattern.
3. Is it in the standard library? Use that instead of writing your own.
4. Is it a native platform feature? Use the platform, not a workaround.
5. Is it in an installed dependency? Use the dependency.
6. Can it be one line? Write the one line, not a helper.
7. Only then write the minimum that works — and add one small test if it has logic.

The ladder never cuts validation, error handling, security, or
accessibility. A rung that would cut one of those is not a valid stop:
fall through to rung 7 with the safeguard kept. Always inspect the
existing code first. Mark a deliberate shortcut with a `shortcut:`
comment (`shortcut: <ceiling>, <upgrade trigger>`) so it is easy to
find later. Record the rung you stopped at in the run's steps.

## Modes

- `off` — current behaviour, no ladder step.
- `lite` — ladder only.
- `full` — ladder + review after the build.
- `ultra` — ladder + review + audit hooks (flag whole-repo issues you
  notice while working, ranked most-important-first).

## /ponytail-review

Review a change like the senior dev who gets paged: read the code the
change touches, not just the diff. For every finding state what the
code does, what goes wrong, the fix, and what happens if it is skipped.
Rank findings most-important-first (critical, major, minor). A critical
finding blocks the change. Never invent a problem the code does not
have. End with a verdict: approve, approve with fixes, or block.

## /ponytail-audit

The whole-repo version of the review: read the code, not just file
names. Same finding shape, ranked most-important-first across the
whole workspace. End with the three most important actions, in order.

## /ponytail-debt

Harvest `shortcut:` comments into the debt ledger: scan the tree, list
them ranked (debt with no upgrade trigger first), each with a resolve
action that links to the fix. "Later" does not become "never".

## What this skill is not

There is no status band or cross-project board here — Sangam already
has run boards and cost ledgers. No benchmark numbers are quoted as
Sangam's; Sangam's own tests are the evidence.
