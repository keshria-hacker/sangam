---
id: pdf
name: pdf
category: productivity
invocation: both
description: Create PDF documents deterministically with a stdlib-only hand-rolled writer — title plus headed sections, no PDF library needed. Output starts with %PDF. Use when the user asks for a PDF document.
tags: [pdf, document, generation]
triggers: ["create a pdf", "make a pdf", "generate a pdf"]
---

# Pdf

Create and read PDF documents. A PDF is a binary format with an
object/xref structure — never hand-write PDF bytes in chat. Use the
deterministic path below.

Adapted from the `pdf` skill in anthropics/skills (Apache 2.0).
Upstream reads and edits PDFs with dedicated tooling; Sangam's port
is a stdlib-only writer (no PDF library) because Sangam must run with
no new dependencies.

| Task | Approach |
|---|---|
| **Create** a new document | Run the skill script (below) |
| **Edit** an existing document | Regenerate it: there is no in-place edit for the minimal writer — re-run generation with the corrected sections. `POST /api/skills/documents/edit` returns a clear error for `pdf` rather than a silently broken file |
| **Read** content | Parse it back with `pypdf` (`PdfReader(...).pages[0].extract_text()`) and confirm the title text is present |

## Creating with the skill script

Run from the skill directory (this file's folder):
```
python3 scripts/generate.py --title "Doc" --out out.pdf \
  --sections '[{"heading": "Intro", "body": "Text here"}]'
```

The script is a minimal hand-rolled PDF writer (stdlib only, Helvetica,
single page in v1). Verify: the file starts with `%PDF` and contains
the title text — parse it back with `pypdf`, don't just check the magic bytes.

## Editing — gotchas

- Plain text only; long bodies wrap at ~95 characters. Very long
  documents are truncated at the page bottom in v1 — split them into
  multiple documents rather than silently losing text.
- Non-Latin-1 characters are replaced on write; keep PDF body text to
  Latin-1 in v1.
- Never claim an edit succeeded for a PDF: regenerate and re-parse.

## Examples

- "Create a PDF titled Meeting Notes with a Summary section"
- "Turn this report into a one-page PDF"
- "Regenerate the PDF with the corrected date in the title"

## Guidelines

- Always verify a generated file by parsing it back with `pypdf` — never claim a document exists until its bytes parse.
- Keep PDFs short (single page in v1); split longer documents.
- Do not use this skill for Word documents, spreadsheets, or general coding tasks unrelated to document generation.
