---
id: statistical-analysis
name: Statistical Analysis
category: engineering
invocation: both
description: "Statistical analysis done honestly — choose the test from the design, report effect sizes with uncertainty, and correct for multiple comparisons. Use when testing a hypothesis on data or comparing groups."
parameters:
  - name: dataset_description
    type: string
    description: What the data is, where it lives, and the hypothesis to test
    required: true
tags: [statistics, hypothesis-testing, effect-size]
triggers: ["statistical test", "effect size", "p-value"]
---

# Statistical Analysis

## Process
1. **State the question and the null** — one sentence each, before
   touching the data. The test follows from the question and the
   design, never the other way round.
2. **Check the assumptions** — normality, equal variance,
   independence of observations. If an assumption fails, say so and
   pick the test that fits the data actually collected.
3. **Choose the test from the design** — paired vs independent,
   parametric vs non-parametric, one-sided only when the direction
   was fixed before seeing the data.
4. **Report the effect, not just the p-value** — effect size with a
   confidence interval, per group n, and the exact test used. A
   p-value without an effect size is not a result.
5. **Correct for multiplicity** — when many tests run, adjust
   (Bonferroni, Holm, or false-discovery rate) or label the
   uncorrected results exploratory.

## Rules
- Never p-hack: the primary analysis is fixed before exploring.
  An analysis chosen after seeing the result is exploratory, and
  must be labelled so.
- A null result is a result — report it cleanly with its confidence
  interval; do not re-test until something is significant.
- Report the sample size per group and how missing data was handled;
  a result without its n is not a result.
- A confidence interval that includes the null is a finding about
  precision, not a failure of the study.

Dataset and hypothesis: {{dataset_description}}

## Validation checklist
- [ ] The test matches the design (paired vs independent, parametric vs non-parametric justified).
- [ ] Assumptions were checked and reported (normality, variance, independence).
- [ ] Every p-value is reported with its effect size and confidence interval.
- [ ] Multiple comparisons are corrected or the uncorrected p-values are labelled exploratory.
- [ ] The sample size per group and the handling of missing data are stated.
