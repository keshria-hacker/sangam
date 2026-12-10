---
id: glossary
name: Glossary
category: engineering
invocation: both
description: "Keep the project's GLOSSARY.md — one word where twenty would do. Every term has exactly one definition, the agent loop loads the glossary every turn, and every save is a new version. Use when naming something new, or when two words are being used for one thing."
tags: [glossary, terminology, naming, consistency]
triggers: ["define this term", "add to the glossary", "what do we call this"]
---
# Glossary

One word where twenty would do. The project's `GLOSSARY.md` is a
versioned project artifact, and the agent loop loads it every turn —
so the words defined here are the words the agent uses.

## Rules
1. One term, one meaning: a term that already exists gets its
   definition updated, never a second competing meaning.
2. Define a term the first time it is used in a design, spec, or
   grill answer — not after the third meeting about it.
3. Prefer the term over a longer paraphrase, in code, docs, and chat.
   If a reply paraphrases a defined term instead of using it, that is
   a consistency bug: use the term.
4. Never redefine a term in a single reply. If the definition is
   wrong, change `GLOSSARY.md` (a new version) and say so.
5. When two words are being used for one thing, pick one, define it,
   and stop using the other.

## Format
`GLOSSARY.md` lists one term per line:

`- **Term**: definition.`

Edits go through the project glossary editor (or the glossary API);
every save appends a new version, so the history of what a word
meant is never lost.
