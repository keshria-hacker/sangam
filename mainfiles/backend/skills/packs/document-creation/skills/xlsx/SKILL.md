---
id: xlsx
name: xlsx
category: productivity
invocation: both
description: Create Excel (.xlsx) spreadsheets deterministically with a stdlib-only script — a title row plus data rows, shared strings, no new dependency needed. Use when the user asks for a spreadsheet.
tags: [xlsx, spreadsheet, excel, generation]
triggers: ["create an xlsx", "make a spreadsheet", "generate an xlsx"]
---

# Xlsx

Create, read, and edit Excel (.xlsx) spreadsheets. An `.xlsx` is a
ZIP archive of XML files — never hand-write spreadsheet XML in chat.
Use the deterministic path below.

Adapted from the `xlsx` skill in anthropics/skills (Apache 2.0).
Upstream creates with npm `xlsx` and edits with LibreOffice;
Sangam's port is stdlib-only instead (no npm or Office install)
because Sangam must run with no new dependencies — the script and the
shared `docgen.py` engine build the same ZIP+XML shape.

| Task | Approach |
|---|---|
| **Create** a new spreadsheet | Run the skill script (below) |
| **Edit** an existing spreadsheet | `POST /api/skills/documents/edit` with `{"format": "xlsx", "document_b64": "<base64>", "find": "old text", "replace": "new text"}` — it replaces inside the shared strings and returns the edited file |
| **Read** content | Unzip and read `xl/sharedStrings.xml` + `xl/worksheets/sheet1.xml` (or open the file in the Library preview) |

## Creating with the skill script

Run from the skill directory (this file's folder):
```
python3 scripts/generate.py --title "Report" --out out.xlsx \
  --rows '[["Name", "Score"], ["Ada", 10]]'
```

The script builds the file with zipfile + templated XML (stdlib only),
using shared strings. Verify: it opens as a ZIP and
`xl/sharedStrings.xml` contains the title and cell values. For a
stronger check, parse it back with `openpyxl` and confirm the cell
values are present.

## Editing — gotchas

- The first row of --rows is the header row; the title is written as a
  row above it. All values are stored as text — numbers come back as
  strings when parsed, so compare loosely in checks.
- Cell references support columns A–Z in v1 (single- and double-letter
  columns up to AZ); keep sheets narrow.
- Edit replaces text inside shared strings: it cannot change a cell's
  type or formula, only its text.

## Examples

- "Create a spreadsheet titled Scores with Name and Score columns"
- "In report.xlsx, replace 'Ada' with 'Grace'"
- "Turn this table into an .xlsx file"

## Guidelines

- Put headers in the first `--rows` row; keep one table per file.
- Always verify a generated file by parsing it back with `openpyxl` — never claim a spreadsheet exists until its bytes parse.
- Do not use this skill for Word documents, PDFs, or general coding tasks unrelated to document generation.
