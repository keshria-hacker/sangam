---
id: science-lit-review
name: Science Literature Review
category: knowledge
invocation: both
description: Structured literature review for a research question — map what is known, find the gaps, and synthesize findings with traceable claims. Use when the user asks for a literature review, a research survey, or what is known about a topic.
tags: [research, science, literature]
triggers: ["literature review", "what is known about", "survey the research"]
---

# Science Literature Review

## Process
1. **Scope** — restate the research question and define inclusion criteria
   (date range, fields, study types). State what is out of scope.
2. **Map the landscape** — group known work into 3–6 themes or schools of
   thought. For each: key claim, key evidence, leading authors/venues.
3. **Find the gaps** — what is contested, what is unstudied, where methods
   disagree. Rank gaps by importance × tractability.
4. **Synthesize** — a 5-line takeaway: what we know, what we don't, and the
   most promising next experiment or analysis.
5. **Verify citations** — run the citation-verify skill over the draft
   before presenting it; never present an unverified reference list.

## Rules
- Every factual claim gets a source or is marked [needs citation].
- Distinguish established results from single-study findings from speculation.
- Prefer primary sources over reviews; prefer recent replications over
  single old studies for contested claims.
- End with 3 concrete follow-up questions, not a vague "more research needed".

## Candidate labeling (batch 11, D-STAB11-6 — pattern adapted from
## K-Dense-AI/scientific-agent-skills `hypothesis-generation`, no text copied)
A hypothesis is a proposal to be challenged, not a finding. Keep these
five kinds of statement distinct in every review, and label each one:
- **Observation** — what was measured or seen, with its source.
- **Research question** — what the review is trying to answer.
- **Hypothesis** — a proposed explanation, labeled `candidate` until
  evidence supports it; never present a candidate as a conclusion.
- **Prediction** — what a hypothesis implies that could be checked.
- **Evidence** — the study or data that bears on a candidate, for or against.
- Search-boundary honesty: when a candidate was not found in the
  searched sources, say "not located within the documented search
  boundary" — never "no prior work exists". Absence from a search is
  not absence from the field.
