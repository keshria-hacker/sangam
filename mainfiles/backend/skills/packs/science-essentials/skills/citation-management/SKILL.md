---
id: citation-management
name: Citation Management
category: knowledge
invocation: both
description: "Citation management — keep a clean reference library: collect, deduplicate, and organise references so every citation in a draft resolves to one entry. Use when managing references or building a bibliography."
tags: [references, bibliography, reference-library]
triggers: ["manage my references", "citation library", "organise my bibliography"]
---

# Citation Management

A reference library is only useful if every citation in a draft
resolves to exactly one entry in it. This skill keeps the library
that way; citation-verify checks a draft against the library, and
citation-hygiene audits a draft's claims — this skill owns the
library itself.

## Process
1. **Collect completely** — every reference records author, year,
   title, and venue or DOI. A bare URL is not a reference; chase
   the metadata before filing it.
2. **Deduplicate on entry** — the same work filed twice is one
   entry, not two. Match on DOI first, then on author + year +
   title. A duplicate found later is merged, with the surviving
   entry recorded.
3. **Normalise the style** — one consistent style across the whole
   library (author format, title casing, venue abbreviations). A
   library with three styles produces a bibliography with three
   styles.
4. **Prefer the primary source** — when a reference cites a review
   citing a review, file the primary source instead. The library
   records where a claim was actually shown, not where it was
   repeated.
5. **Audit the links** — every in-text citation in a draft must
   resolve to exactly one library entry. Unresolved citations and
   uncited entries are reported, never silently ignored.

## Rules
- One work, one entry: duplicates are merged on sight.
- No entry without author, year, title, and venue or DOI.
- Never file a reference you have not verified exists; a
  hallucinated entry poisons every draft that cites it.

## Validation checklist
- [ ] Every reference has author, year, title, and venue or DOI — no bare URLs.
- [ ] Duplicates are merged (same work, one entry), not listed twice.
- [ ] Reference styles are consistent across the whole library.
- [ ] Every in-text citation resolves to exactly one library entry.
- [ ] Entries cite the primary source, not a review citing a review.
