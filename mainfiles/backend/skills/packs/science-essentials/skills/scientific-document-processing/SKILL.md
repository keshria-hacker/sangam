---
id: scientific-document-processing
name: Scientific Document Processing
category: knowledge
invocation: both
description: "Scientific document processing — extract structured information from papers and reports: metadata, tables, methods, and claims, with the source page kept for every fact. Use when pulling structured data out of a paper or report."
tags: [documents, extraction, pdf]
triggers: ["extract structured data from this paper", "process this scientific document"]
---

# Scientific Document Processing

## Process
1. **Record the metadata first** — title, authors, year, venue,
   DOI — before extracting anything. An extraction without its
   source document is an orphan fact.
2. **Extract with provenance** — every extracted fact keeps its
   source location (page, section, or table). A number without a
   location cannot be checked, so it is not kept.
3. **Tables stay tables** — extract headers and units with the
   values, never as loose numbers. A value without its unit and its
   row label is a trap for the next reader.
4. **Check the transcription** — numbers are checked back against
   the source text; a digit dropped in transcription is a wrong
   result with a confident face.
5. **Mark uncertainty, never complete it** — an illegible value, an
   ambiguous unit, or a claim the text does not quite support is
   marked uncertain. Guessing the missing piece silently turns an
   extraction into an invention.

## Rules
- No fact without a source location.
- Never summarise a table into prose and discard the table; the
  structured form is the deliverable.
- Methods are extracted as methods (what was done, on what, with
  what controls), not as conclusions.

## Validation checklist
- [ ] The document's metadata (title, authors, year, venue, DOI) is recorded before extraction.
- [ ] Every extracted fact keeps its source location (page, section, or table).
- [ ] Tables are extracted with headers and units, not as loose numbers.
- [ ] Numbers are checked against the source text (no transcription drift).
- [ ] Uncertain extractions are marked as such, never silently completed.
