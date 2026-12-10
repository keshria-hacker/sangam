---
id: exploratory-data-analysis
name: Exploratory Data Analysis
category: engineering
invocation: both
description: "Exploratory data analysis — look at a dataset before modelling it: distributions, missingness, outliers, and relationships, with plots that guide the next step. Use when first looking at a new dataset."
parameters:
  - name: dataset_description
    type: string
    description: What the data is, where it lives, and what it is for
    required: true
tags: [exploration, distributions, missing-data]
triggers: ["explore this dataset", "exploratory data analysis"]
---

# Exploratory Data Analysis

## Process
1. **Shape first** — rows, columns, types, and missingness per
   column, before any modelling. A model fitted to a dataset nobody
   has looked at is a guess with coefficients.
2. **Plot every distribution** — a numeric column gets a histogram
   or a summary beyond its mean; a categorical column gets its
   counts. A mean without a shape hides bimodality, skew, and
   clamping.
3. **Chase the missingness** — is it random, or does it track
   another column? Missingness with a pattern is information, and
   the wrong imputation erases it.
4. **Investigate outliers, do not delete them** — an outlier is a
   data point until proven a mistake. The decision (keep, correct,
   exclude) is logged with its reason.
5. **Check relationships for confounders** — before believing any
   pattern, look for the third variable that explains both sides.
6. **End with a written next step** — what to model, what to
   collect, what to clean. Exploration without a next step is a
   tour, not an analysis.

Dataset: {{dataset_description}}

## Rules
- No modelling before looking: distributions and missingness come
  first, always.
- Plots guide the next step; a plot nobody acts on is decoration.
- Every observation about the data names the column and the count
  behind it — "some values are missing" is not an observation.

## Validation checklist
- [ ] Shape, types, and missingness are reported before any modelling.
- [ ] Every numeric column has a distribution plot or summary (not just a mean).
- [ ] Outliers are investigated, not silently dropped — the decision is logged.
- [ ] At least one relationship was checked for a confounder before being believed.
- [ ] The exploration ends with a written next step (what to model, what to collect).
