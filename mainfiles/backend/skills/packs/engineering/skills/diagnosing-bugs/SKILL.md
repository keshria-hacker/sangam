---
id: diagnosing-bugs
name: Diagnosing Bugs
category: engineering
invocation: both
description: "Diagnose a bug through a phase-gated loop — reproduce (must go red first), minimise, hypothesise, instrument, fix, regression-test. A fix that never reproduced the bug is not accepted. Use when a bug needs finding, not just patching."
tags: [diagnosing-bugs, debugging, bug, red-first]
triggers: ["diagnose this bug", "diagnosing bugs", "debug this", "find the bug"]
parameters:
  - name: bug
    type: string
    description: The bug to diagnose, with symptoms and what was observed
    required: true
---
# Diagnosing Bugs

Phase-gated, red first. No phase may be skipped, and no fix counts
until the loop has gone red on the bug.

Bug under diagnosis:
{{bug}}

## Phases (strict order)
1. **Reproduce** — build a feedback loop that goes red on this bug.
   Record the failing output. If the loop does not go red, stop: there
   is no bug to fix yet, only a suspicion. A fix that never reproduced
   the bug is not accepted.
2. **Minimise** — shrink the reproduction to the smallest failing case.
3. **Hypothesise** — state what you think causes the bug, before
   touching any code. One hypothesis at a time.
4. **Instrument** — add the observation that would prove or disprove
   the hypothesis, then read it.
5. **Fix** — change the code. Only now, and only the smallest change
   the hypothesis supports.
6. **Regression-test** — run the regression test; the bug must stay
   fixed. The loop is not complete until this step passes.

## Rules
- Evidence per phase, not claims: each phase records what was
  observed (failing output, minimal case, hypothesis, reading,
  change, test result).
- A hypothesis disproved by instrumentation is dropped, not patched
  over — return to hypothesising with what was learned.
- Never skip ahead to the fix because the cause "looks obvious".
