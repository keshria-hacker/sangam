---
id: pptx
name: pptx
category: productivity
invocation: both
description: Create PowerPoint (.pptx) decks deterministically with a stdlib-only script — a title slide with headed bullet lines, no new dependency needed. Use when the user asks for a PowerPoint deck.
tags: [pptx, presentation, slides, generation]
triggers: ["create a pptx", "make slides", "generate a pptx"]
---

# Pptx

Create, read, and edit PowerPoint (.pptx) decks. A `.pptx` is a ZIP
archive of XML files — never hand-write presentation XML in chat. Use
the deterministic path below.

Adapted from the `pptx` skill in anthropics/skills (Apache 2.0).
Upstream creates with npm `pptxgenjs` and edits with LibreOffice;
Sangam's port is stdlib-only instead (no npm or Office install)
because Sangam must run with no new dependencies — the script and the
shared `docgen.py` engine build the same ZIP+XML shape.

| Task | Approach |
|---|---|
| **Create** a new deck | Run the skill script (below) |
| **Edit** an existing deck | `POST /api/skills/documents/edit` with `{"format": "pptx", "document_b64": "<base64>", "find": "old text", "replace": "new text"}` — it merges split runs on each slide, replaces, and returns the edited file |
| **Read** content | Unzip and read `ppt/slides/slide1.xml` (or open the file in the Library preview) |

## Creating with the skill script

Run from the skill directory (this file's folder):
```
python3 scripts/generate.py --title "Deck" --out out.pptx \
  --sections '[{"heading": "Point", "body": "Detail"}]'
```

The script builds the file with zipfile + templated XML (stdlib only).
Verify: it opens as a ZIP and `ppt/slides/slide1.xml` contains the
title text. For a stronger check, parse it back with `python-pptx` and
confirm the slide text is present.

## Editing — gotchas

- One slide in v1: title plus one line per section ("Heading: body").
  Split longer decks into multiple files or sections until multi-slide
  support lands.
- As with Word, text can be split across runs on a slide; the edit
  endpoint merges each paragraph's runs before replacing.
- A replacement spanning runs takes the *first* run's formatting.

## Examples

- "Create a PowerPoint deck titled Launch Plan with three points"
- "In deck.pptx, replace 'Beta' with 'GA' on the title slide"
- "Turn this outline into slides"

## Guidelines

- Keep one idea per section — each section becomes one line on the single slide.
- Always verify a generated file by parsing it back with `python-pptx` — never claim a deck exists until its bytes parse.
- Do not use this skill for Word documents, PDFs, or general coding tasks unrelated to document generation.
