---
id: hypothesis-generation
name: Hypothesis Generation
category: knowledge
invocation: both
description: "Evidence-bounded hypothesis generation — turn what the evidence actually shows into testable hypotheses, each with its falsifier stated up front. Use when moving from findings to the next experiment or study."
parameters:
  - name: evidence_summary
    type: string
    description: The findings and evidence the hypotheses must stay bounded by
    required: true
tags: [hypotheses, research-design]
triggers: ["generate hypotheses", "hypothesis generation"]
---

# Hypothesis Generation

## Process
1. **Inventory the evidence** — list what the evidence actually
   shows, with sources. A hypothesis that reaches beyond its
   evidence is speculation; label it so or drop it.
2. **Name the gaps** — what the evidence does not cover, where
   studies disagree, what has never been measured. Hypotheses grow
   from gaps, not from wishes.
3. **Draft candidates** — each one testable: a measurable outcome,
   a comparison, and a direction. "X affects Y" is not testable
   until the effect, the measure, and the comparison are named.
4. **State the falsifier** — for each hypothesis, what observation
   would prove it wrong. A hypothesis with no falsifier is a belief,
   not a hypothesis.
5. **List the alternatives** — for the same evidence, what else
   could explain it? The strongest hypothesis is the one that
   survives its alternatives, not the one written first.
6. **Rank and commit** — rank by importance × tractability, and name
   the next experiment for the top one: what to measure, on what,
   with what comparison.

Evidence: {{evidence_summary}}

## Rules
- No hypothesis without a source: every candidate cites the
  evidence it comes from.
- Never rank by novelty alone — a novel hypothesis nobody can test
  is a dead end.
- Keep the hypothesis and the experiment separate: the hypothesis
  states what is claimed, the experiment states how it is checked.

## Validation checklist
- [ ] Every hypothesis cites the evidence it comes from (no hypothesis without a source).
- [ ] Each hypothesis states what would falsify it.
- [ ] Hypotheses are ranked by importance × tractability, not by novelty alone.
- [ ] Alternative explanations for the same evidence are listed, not ignored.
- [ ] The most testable hypothesis names its next experiment and its key measurement.
