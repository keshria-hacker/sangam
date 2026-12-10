---
id: docx
name: docx
category: productivity
invocation: both
description: Create Word (.docx) documents deterministically with a stdlib-only script — title plus headed sections, no Office install or new dependency needed. Output is a valid ZIP with Word content types. Use when the user asks for a Word document.
tags: [docx, document, word, generation]
triggers: ["create a docx", "make a word document", "generate a docx"]
---

# Docx

Create, read, and edit Word (.docx) documents. A `.docx` is a ZIP
archive of XML files — never hand-write Office XML in chat, and never
describe document bytes in chat. Use the deterministic path below.

Adapted from the `docx` skill in anthropics/skills (Apache 2.0).
Upstream creates with npm `docx-js` and edits with pandoc/LibreOffice;
Sangam's port is stdlib-only instead (no npm, pandoc, or Office install)
because Sangam must run with no new dependencies — the script and the
shared `docgen.py` engine build the same ZIP+XML shape.

| Task | Approach |
|---|---|
| **Create** a new document | Run the skill script (below) |
| **Edit** an existing document | `POST /api/skills/documents/edit` with `{"format": "docx", "document_b64": "<base64>", "find": "old text", "replace": "new text"}` — it merges split runs, replaces, and returns the edited file |
| **Read** content | Unzip and read `word/document.xml` (or open the file in the Library preview) |

## Creating with the skill script

Run from the skill directory (this file's folder):
```
python3 scripts/generate.py --title "My Doc" --out out.docx \
  --sections '[{"heading": "Intro", "body": "Text here"}]'
```

The script builds the file with zipfile + templated XML (stdlib only).
Verify the result: it opens as a ZIP and contains `word/document.xml`
with the title text inside. For a stronger check, parse it back with
`python-docx` and confirm the title and headings are present.

## Editing — gotchas

- Word splits text across many `<w:r>` runs (revision ids, spell-check
  markers), so a phrase you can see in the document often doesn't exist
  as a contiguous string in the XML. The edit endpoint merges each
  paragraph's runs before replacing, so split phrases are still found.
- A replacement spanning runs takes the *first* run's formatting.
- Headings are styles, not literal text: the script writes Title /
  Heading1 / Normal styles. Keep headings short and bodies plain text
  (no markup — it is escaped, not rendered).
- Never reformat or pretty-print `word/document.xml` while editing it.

## Examples

- "Create a Word document titled Quarterly Report with an Intro section"
- "In report.docx, replace 'Q3' with 'Q4' everywhere"
- "Turn these notes into a .docx memo"

## Guidelines

- Sections are heading/body pairs; prefer short headings and plain-text bodies.
- Always verify a generated file by parsing it back — never claim a document exists until its bytes parse.
- Do not use this skill for PDFs, spreadsheets, or general coding tasks unrelated to document generation.
