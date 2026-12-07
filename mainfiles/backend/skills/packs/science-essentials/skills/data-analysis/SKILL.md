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
