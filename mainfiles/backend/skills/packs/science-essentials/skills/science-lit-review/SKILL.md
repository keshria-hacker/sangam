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

## Screening counts (batch 12, D-STAB12-6 — pattern adapted from
## K-Dense-AI/scientific-agent-skills `literature-review`, PRISMA-style
## flow reporting; no text copied)
For a systematic review, report the screening as counts that
reconcile — never as prose, never invented:
- **Records found** (per source) → **records screened** →
  **reports sought** → **reports retrieved** → **studies included**.
  Each step states its count and the reason for every exclusion
  (duplicate, wrong population, wrong outcome, full text
  unavailable, and so on).
- Keep records, reports, and studies distinct: one study can have
  several reports, and one search returns many records. A count
  that mixes them is not a count.
- If a count is unknown (a source that does not report totals, a
  full text that could not be retrieved), say so and carry the
  unknown forward — do not close the arithmetic by guessing.
- The included-studies table is the evidence base for the
  synthesis: every claim in step 4 traces to a row in it.

## Search triangulation (batch 12, D-STAB12-6 — pattern adapted from
## K-Dense-AI/scientific-agent-skills `citation-management`; no text
## copied)
Never trust a single index to define what exists:
- Search at least two independent sources (a bibliographic
  database and a second index or preprint server) and record both
  in the search boundary.
- Before citing a paper, verify its metadata against its DOI
  record (authors, title, venue, year) — a search-result snippet
  is not a citation. A mismatch is a flag, not a detail to smooth
  over.
- Prefer the publisher's version over an aggregator copy when
  they disagree.

## Validation checklist
- [ ] Scope and inclusion criteria are stated before mapping.
- [ ] Each theme lists key claim, key evidence, and leading sources.
- [ ] Gaps are ranked by importance × tractability.
- [ ] The citation-verify skill was run over the draft before presenting it.
- [ ] The synthesis takeaway states what is known, what is not, and the next step.
