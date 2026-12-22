---
id: evidence-traceable-writing
name: Evidence-Traceable Writing
category: knowledge
invocation: both
description: "Evidence-traceable writing — write so every claim traces to a retrieved source: one citation per claim, numbers with sources, conflicts and thin evidence disclosed, never asserted. Use when writing up research findings."
parameters:
  - name: findings
    type: string
    description: The findings to write up, with their sources
    required: true
tags: [evidence, writing, traceability]
triggers: ["evidence-traceable writing", "every claim traced to its source"]
---

# Evidence-Traceable Writing

Write up research so a reader can trace every claim back to the
evidence it came from. A claim without a source is a draft note,
not a finding.

## Process
1. **Inventory the claims** — list every factual claim the draft
   will make, before writing prose. A claim discovered mid-sentence
   is a claim nobody checked.
2. **Attach one citation per claim** — each claim cites at least one
   retrieved source id, and the cited source must actually support
   the claim (a shared content word at minimum — see
   citation-hygiene for the full check). A citation that does not
   support its claim is flagged, never silently kept.
3. **Put numbers next to their sources** — every number in a
   finding sits on a line that carries its citation. A bare number
   is an assertion, not a result.
4. **Disclose conflicts and thin evidence** — when sources disagree,
   both positions are shown; when evidence is thin, the finding is
   labelled provisional. Uncertainty is stated in the finding, not
   hidden in a footnote.
5. **Write the report in the pack's structure** — see
   `templates/research-report.md`: Findings, Synthesis, Evidence
   status, Claim confidence, Sources, Evidence notes. The structure
   is what makes the traceability checkable.

Findings: {{findings}}

## Rules
- No evidence, no claim: a claim with no retrieved source does not
  go in the report.
- Never upgrade an unsupported claim by rewording it until it looks
  supported; flag it and let the evidence decide.
- Never drop a conflicting source to make the story cleaner; the
  conflict is part of the finding.
- Provisional language is honest language: "suggests" for thin
  evidence, "shows" only where the evidence earns it.

## Validation checklist
- [ ] `claims-cited`: every factual claim cites at least one retrieved source id.
- [ ] `citations-checked`: every citation id in the report is a retrieved source or is flagged as unsupported in the claim-support assessment.
- [ ] `unsupported-flagged`: every unsupported claim is flagged in Evidence status and still renders in Findings — flagged, never silently dropped.
- [ ] `conflicts-disclosed`: every detected conflict between sources is listed in Evidence status.
- [ ] `thin-evidence-labelled`: thin evidence is labelled provisional in Evidence status, not stated as fact.
- [ ] `numbers-traced`: every number in a Findings or Synthesis line sits on a line that carries a citation.
