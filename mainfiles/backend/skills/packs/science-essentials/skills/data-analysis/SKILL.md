---
id: data-analysis
name: Data Analysis
category: engineering
invocation: both
description: "Rigorous data analysis workflow \u2014 understand, clean, explore, model, and report with reproducible code. Use when analysing a dataset and reporting findings."
parameters:
  - name: dataset_description
    type: string
    description: What the data is, where it lives, and the question to answer
    required: true
tags: [data, science, statistics, python]
---

# Data Analysis

## Process
1. **Understand** — inspect shape, dtypes, missingness, and distributions
   before any modeling. State the question in one sentence and the metric
   that would answer it.
2. **Clean** — handle missing values, outliers, and duplicates explicitly;
   log every cleaning decision (it is part of the result).
3. **Explore** — plot the key relationships. Look for confounders before
   believing any pattern.
4. **Model** — start with the simplest method that could work; only add
   complexity with a measured gain. Report uncertainty (CIs, not just
   point estimates).
5. **Report** — findings first, methods second, caveats honestly. Every
   number gets its n and its uncertainty.

## Rules
- Write a reproducible script, not one-off commands. Seed all randomness.
- Never p-hack: pre-register the primary analysis before exploring.
- A null result is a result — report it cleanly.

## Challenge the conclusion (batch 11, D-STAB11-6 — checklist compressed
## from K-Dense-AI/scientific-agent-skills `scientific-critical-thinking`,
## 6-step appraisal workflow; no text copied)
Before reporting a conclusion, run this check and write the answers
into the report so the challenge is traceable:
1. **Fix the question and the unit** — what exactly is claimed, about
   whom or what, over what range? A conclusion that drifts from the
   stated question is not a conclusion about the question.
2. **Extract the evidence before judging** — list the numbers, the n,
   and the uncertainty that support the claim, before any interpretation.
3. **Assess the design** — how was the data collected, what could
   confound it, and what would a null result have looked like?
4. **Separate supported conclusions from assumptions** — mark every
   step that needs an assumption the data does not supply.
5. **Write the critique traceably** — record what was challenged, what
   survived, and what would change the conclusion.

Dataset and question: {{dataset_description}}

## Design before collecting (batch 12, D-STAB12-6 — pattern adapted
## from K-Dense-AI/scientific-agent-skills `experimental-design`,
## Fisher's principles; no text copied)
When the data does not exist yet, the design decides what the data
can ever say — no analysis rescues a confounded design after the
fact. Before collecting, settle these three, and write them down
next to the pre-registered analysis:
1. **Randomize** — assign units to conditions at random, so known
   and unknown confounders balance in expectation. Random
   assignment is what licenses a causal claim; without it the
   result is an association, however large the n.
2. **Replicate at the right level** — repeat independently, and
   count replicates at the level the treatment was applied. Repeated
   measurements on the same unit are not independent replicates
   (pseudoreplication): ten readings from one mouse are n=1, not
   n=10. Decide the replicate level before collecting, not after.
3. **Block the nuisance variation** — group similar units (by batch,
   day, site, litter, plate) and randomize inside each block, so a
   known nuisance does not inflate the error term. Randomize run
   order too, so drift cannot masquerade as an effect.
If the design cannot isolate the effect of interest, say so before
collecting — a smaller honest study beats a large uninterpretable one.

## Units and uncertainty reporting (batch 12, D-STAB12-6 — pattern
## adapted from K-Dense-AI/scientific-agent-skills
## `uncertainty-and-units`; no text copied)
A number without its unit and its uncertainty is not a result:
1. **Attach units at input, strip them only at output** — convert
   at function boundaries, never mid-calculation, so a silent
   unit change cannot hide inside a pipeline.
2. **Write the measurement model first** — the quantity, its
   corrections (including corrections estimated as zero), and what
   each input contributes. A correction left out of the model
   leaves its uncertainty out of the result.
3. **Say what the `±` means** — standard uncertainty, expanded
   uncertainty with its coverage factor, or a confidence interval;
   never a bare `±` a reader has to guess. Report significant
   figures the uncertainty earns, not the digits the calculator
   printed.
4. **Sanity-check the order of magnitude** — is the answer
   physically possible at this scale? A dimensionally consistent
   answer that is off by orders of magnitude is still wrong;
   check the regime it implies before reporting it.

## Validation checklist
- [ ] The question and the metric that would answer it are stated in one sentence.
- [ ] Every cleaning decision (missing values, outliers, duplicates) is logged.
- [ ] Confounders were looked for before any pattern was believed.
- [ ] Uncertainty is reported (confidence intervals, not just point estimates).
- [ ] Every number carries its n and its uncertainty.
