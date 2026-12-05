---
id: docs-writing
name: Docs Writing
category: productivity
invocation: both
description: Write clear, structured documentation for a stated topic and audience — overview, concepts, steps, and examples, with nothing invented.
parameters:
  - name: topic
    type: string
    description: The topic or feature the documentation must cover
    required: true
  - name: audience
    type: string
    description: Who reads this (e.g. end users, developers, operators); empty means a general reader
    required: false
    default: ''
  - name: format
    type: string
    description: Output shape — markdown, steps, or reference; empty means markdown
    required: false
    default: markdown
tags: [docs, documentation, writing]
triggers: ["write docs", "document this", "write documentation"]
---
# Docs Writing

Write documentation the reader can follow without guessing.

## Process
1. **Overview** — what this is and when to use it, in two sentences.
2. **Concepts** — the terms the reader needs, defined before use.
3. **Steps** — the procedure in order, one action per step, with the expected result of each.
4. **Examples** — one concrete worked example end to end.
5. **Troubleshooting** — the two or three most likely failures and what to do about each.

## Rules
- Write only what the topic supports; mark anything uncertain as [needs verification] instead of inventing it.
- Keep sentences short; prefer a list over a paragraph when order matters.
- End with a one-line summary of what the reader can now do.

Topic: {{topic}}
Audience: {{audience}}
Format: {{format}}
