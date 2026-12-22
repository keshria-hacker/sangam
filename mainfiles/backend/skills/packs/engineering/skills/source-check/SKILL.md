---
id: source-check
name: Source Check
category: engineering
invocation: both
description: "Build from the source, not from memory: read the actual docs, code, or data before using an API, library, or claim, and cite what you read. Use whenever a version, signature, price, or fact could have changed."
tags: [source, docs, evidence]
triggers: ["source check", "check the docs", "verify the api"]
parameters:
  - name: subject
    type: string
    description: The API, library, or claim to check against its source
    required: true
---
# Source Check

Subject: {{subject}}

## Rules
1. Find the primary source (official docs, the installed code, the
   live record) — not a summary, a snippet, or your own memory.
2. Read the exact signature, version, and limits you are about to rely
   on. Note the version you checked; behaviour differs across versions.
3. If the source disagrees with memory, the source wins and the
   disagreement is worth one line in the report.
4. Cite the source where the work is recorded, so the next reader can
   re-check in one step.
5. If no source can be reached, say so plainly and treat the fact as
   unverified — do not present a remembered number as a checked one.
