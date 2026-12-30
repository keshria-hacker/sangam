---
id: behaviour-contract
name: Behaviour Contract
category: engineering
invocation: both
description: "The agent loop's behaviour contract: think before coding, simplest change that works, surgical changes only, goals you can verify. Every run closes with assumptions, [step] → verify: [check] success criteria, and changed-lines traceability; the review step flags changed lines that do not trace to the request. Use when writing code, reviewing a change, or closing out a run."
tags: [behaviour-contract, surgical, think-before-coding, goal-driven, run-contract]
triggers: ["/behaviour-contract", "behaviour contract", "surgical change", "think before coding", "goal-driven", "run contract"]
---
# Behaviour Contract

The behaviour contract for Sangam's agent loop — four rules that fix
the three failure modes every long coding run drifts into:
overcomplication, drive-by edits, and unverified "done".

## 1. Think before coding

State your assumptions up front. When the request is ambiguous, name
the interpretations instead of picking one silently. Push back when
the request is wrong, and stop when you are confused — never assume
silently and never hide confusion. Surface the tradeoffs.

## 2. Simplest change that works

Write the minimum code that solves the problem and nothing
speculative. No new abstraction for code used once; if 200 lines
could be 50, rewrite it to 50. Ask of every change: would a senior
engineer call this overcomplicated?

## 3. Surgical changes only

Touch only what the request needs. Do not "improve" adjacent code,
comments, or formatting. Match the existing style. Mention unrelated
dead code; do not delete it. Clean up only the orphans your own
changes created. Every changed line must trace to the request — a
line that does not is flagged at review, never silently reverted.

## 4. Goals you can verify

Turn the request into success criteria before you start, one line
each: `[step] → verify: [check]`. Loop until the checks pass; do
not report done on a feeling.

## Closing out a run

Close every run with these three sections, in this shape:

Assumptions:
- <one assumption per line>
Success criteria:
- [step] → verify: [check]
Changed lines:
- <file>:<line> — <why this line traces to the request>

The run records them as its contract step. A run that states none
of them records an incomplete contract — honestly, never invented.

## Trivial tasks

Trivial tasks take the lite path: one verified criterion is enough,
and touched files suffice for traceability. A task is trivial when
it is short (a dozen words or fewer) and matches a trivial pattern
(typo, spelling, wording, comment, docs-only, a single rename) or
asks a question with no code-change verb. The lite path never skips
the assumptions record, the contract step itself, or the surgical
flag at review.
