# Sangam implementation roadmap

> **Frozen plan — superseded (2026-12-07, stabilisation batch 13).** This roadmap was last edited 2026-11-29. Its "Delivery sequence" describes as pending/open work that is now Implemented (SG-0015/0017/0019/0033, SG-0001–SG-0036, SG-0037–SG-0056 and the rest — only SG-0095, SG-0184, SG-0189 and SG-0676 remain Partially implemented, none of them in this list). Current state: `docs/planning/RESUME.md` and the programme close-out `docs/planning/FINAL_IMPLEMENTATION_REPORT.md` (729 Implemented / 4 Partially / 0 Not implemented of 733). This file is kept as the Nov-29 historical plan; do not follow its sequence as open work.

Authority: `integration-program/SANGAM_Codex_Master_Prompt_FULL.md` (read in full on 2026-10-31).
Status index: [FEATURE_TRACEABILITY.json](FEATURE_TRACEABILITY.json), all 733 stable IDs.
Resume instructions and evidence: [CODEX_PROGRESS.md](CODEX_PROGRESS.md).

## Progress interpretation

The traceability index records 733 audited requirements. The [session handoff](RESUME.md) gives the current coverage counts and the tests behind recent changes. Some requirements describe overlapping behaviors or tests.

Verified work includes unified navigation, keyboard behavior, opt-in draft recovery, split Chat, document and notebook request ownership, and Knowledge code graph caching. Recent batches add Artifact previews, Privacy & Data, opt-in Usage, and searchable Activity history. The checkpoint records test outcomes and remaining work.

## Delivery sequence

1. **Testing / partial acceptance: Library tabs and keyboard correctness** — SG-0015, SG-0017, SG-0019, SG-0033. Repair loaders returning undefined, preserve section identity during concurrent requests, retain keyboard focus across strip renders, close with Delete, escape render errors. Browser component checks must show actual section content, repeated keyboard navigation, pinned Chat protection, singleton behavior and inert error text. Live API acceptance is separate.
2. **Partial implementation / targeted verification: unified shell** — SG-0001–SG-0036. Sidebar and tab selection now share one navigation path; Overview remains in the palette after removing Home from navigation. Isolated full-app authentication/startup is verified. Continue inspecting global IDs, singleton state and response ownership in nested destination and feature renderers; broad shell acceptance remains pending.
3. **Restoration and unsaved state** (SG-0006–SG-0010, SG-0052, SG-0057). Opt-in workspace memory scopes tab order, model selections and conversation references to the account and backend. Default and additional Chat tabs recover text drafts. Documents recover text and base revision. Duplicate Chat views check the saved revision before sending and before committing. Other editable surfaces still need review.
4. **Composer contracts** (SG-0037–SG-0056). Both Chat types support the send-key preference, documents, eligible images, explicit audio transcription, named tuning presets, response styles, and per-reply tool skipping. OpenRouter and Ollama expose supported sampling controls. Additional Chat remembers tuning when workspace memory is enabled. Other providers' sampling support, native audio input and live provider acceptance remain open.
5. **Targeted streaming fixes** — SG-0072–SG-0086, SG-0209–SG-0225. The browser checks cover split SSE line endings, run completion and stop behavior, and late responses after conversation switches. Continue acceptance checks for the response controller, scrolling and rendering.
6. **Partial targeted workspace repairs; advanced-service audit pending** — dependent P1/P2 groups. Create, Work, Library and Knowledge graph/search have tested ownership/state repairs; nested Agents/Code section and draft retention is verified. These do not establish complete workspace or advanced-service acceptance. Research, security, license and real provider acceptance gates apply independently.

## Architecture and design decisions

- Preserve vanilla ES modules, mount-once containers, FastAPI, SQLite and current settings formats. No framework migration or backend rewrite.
- Keep Ink/Paper styling and existing tokens; use restrained active/focus states, readable controls and horizontal overflow. Functional repairs precede visual polish.
- Spec Kit equivalent: each slice records requirement IDs, user-visible behavior, acceptance scenarios, dependencies and observed test outcomes here and in the progress log. Installed `specify` and Graphify entrypoints were detected, but no initialization or semantic graph generation was executed.
- Existing module parse/link checker supplies dependency verification for this slice; it does not prove runtime correctness.
- No paid provider calls, deployments, force pushes, branch deletion or user-data migration are part of this checkpoint.
