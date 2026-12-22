---
id: literature-review
name: Literature Review
category: knowledge
invocation: both
description: "Structured literature review \u2014 map what is known, find the gaps, and synthesize findings with traceable claims. Use when mapping what is known about a topic and finding the gaps."
parameters:
  - name: topic
    type: string
    description: The research question or topic to review
    required: true
  - name: depth
    type: string
    description: quick (key papers) or deep (systematic mapping)
    required: false
    default: quick
tags: [research, science, literature]
---

# Literature Review

## Process
1. **Scope** — restate the research question and define inclusion criteria
   (date range, fields, study types). State what is out of scope.
2. **Map the landscape** — group known work into 3–6 themes or schools of
   thought. For each: key claim, key evidence, leading authors/venues.
3. **Find the gaps** — what is contested, what is unstudied, where methods
   disagree. Rank gaps by importance × tractability.
4. **Synthesize** — a 5-line takeaway: what we know, what we don't, and the
   most promising next experiment or analysis.

## Rules
- Every factual claim gets a source or is marked [needs citation].
- Distinguish established results from single-study findings from speculation.
- End with 3 concrete follow-up questions, not a vague "more research needed".

## Critique a paper (batch 12, D-STAB12-6 — pattern adapted from
## K-Dense-AI/scientific-agent-skills `peer-review`, structured
## claim–evidence and methods critique; no text copied)
When the review assesses one paper rather than mapping a field,
work through this checklist and write the verdict per item — a
critique is a list of findings, not a grade:
1. **Claim → evidence** — for each central claim: what evidence
   is offered, and does it support the claim as stated? Flag
   [unsupported], [overstated], or [misattributed] (see
   citation-hygiene); a claim that outruns its evidence is the
   finding, not a reason to drop the paper silently.
2. **Methods** — is the design capable of answering the question
   (see data-analysis "Design before collecting")? Sample, controls,
   blinding, and pre-registration — or their absence — stated plainly.
3. **Statistics** — do the tests fit the data (assumptions checked,
   effect sizes with uncertainty, not p-values alone)? A null result
   reported cleanly is not a flaw.
4. **Reproducibility** — could the work be repeated from what is
   given (data, code, protocol)? What is missing?
5. **Figures and tables** — do they show what the text claims, with
   axes, units, and n stated? A figure that contradicts its caption
   is a finding.
6. **Citations** — do the cited sources say what the paper says
   they say? Check the load-bearing ones, not every line.
Never announce an editorial decision — acceptance, rejection, or
revision belongs to the editor or panel, not to this review. Label
the output a working draft: a human reviewer must read the paper
and own every judgement before it is used.

Topic: {{topic}} (depth: {{depth}})

## Validation checklist
The synthesis takeaway follows the pack template
`templates/literature-synthesis.md`.
- [ ] The research question and inclusion criteria are stated; out of scope is stated too.
- [ ] Known work is grouped into themes with key claim, evidence, and sources per theme.
- [ ] Every factual claim carries a source or is marked [needs citation].
- [ ] Gaps are ranked by importance × tractability.
- [ ] The review ends with concrete follow-up questions.
