---
id: verify-before-done
name: Verify Before Done
category: engineering
invocation: both
description: "No claim of done without fresh evidence: run the check that proves the claim, read its output, and quote the result. Includes the excuses agents use to skip verification and why each one fails. Use when about to say anything is fixed, passing, or complete."
tags: [verification, evidence, done]
triggers: ["verify before done", "is it done", "prove it works"]
parameters:
  - name: claim
    type: string
    description: The claim about to be made (fixed, passing, complete), in plain words
    required: true
---
# Verify Before Done

Claim: {{claim}}

## Rules
1. Name the exact command or check that would prove the claim, and run
   it now — evidence from earlier in the session does not count if the
   code changed since.
2. Read the whole output, including the exit code and any warnings. A
   green summary with a failing section is a failure.
3. Quote the evidence (counts, exit code, the line that proves it) in
   the report. "Seems right" and "should work" are not evidence.
4. If the check cannot run here (no device, no key, no network), say
   exactly that and mark the claim unverified — never upgrade a fixture
   or a mock into a real-world claim.

## Excuses that do not count
- "The change is too small to break anything" — small changes break
  imports, pins, and counts. Run the neighbours.
- "Tests passed before my last edit" — then they prove the old code.
- "The linter is happy" — style is not behaviour.
- "It worked in the demo" — a demo is one path; run the suite slice.
- "I'll verify after committing" — verification decides the commit.
