# Research report template

Structure for a report written by the evidence-traceable-writing
skill. The research pipeline's `write_report` produces these
sections in this order; the template documents the structure the
skill requires, and the skill's validation checklist is what the
pipeline enforces.

```markdown
# Research: <question>

## Findings
- <claim> [<source-id>], [<source-id>]
- ...one line per claim; every claim cites at least one retrieved source.

## Synthesis
- **<topic>** — <integrated paragraph combining every source grouped under the topic> [<source-id>], ...

## Evidence status
- Conflict on <claim-key>: sources disagree — [<supporting>] support it, [<contradicting>] contradict it. Both positions are cited below.
- Evidence is thin: <reason>. Treat these findings as provisional.
- Claim not supported by its citation: "<claim>" — <reason>. Review before relying on it.
(Only the lines that apply. A sufficient, uncontested, fully-supported
report has no Evidence status section.)

## Claim confidence
- <claim>: <band> (<agreeing sources>/<cited sources> agree)

## Sources
- [<source-id>] <title> <url>

## Evidence notes
- [<source-id>] <verbatim snippet from the source>
```

Rules for the writer:

- No evidence, no claim: a claim with no retrieved source does not
  go in the report.
- Every number in a Findings or Synthesis line sits on a line that
  carries its citation.
- Conflicts and thin evidence are disclosed in Evidence status, never
  smoothed over; unsupported claims are flagged there and still
  render in Findings.
