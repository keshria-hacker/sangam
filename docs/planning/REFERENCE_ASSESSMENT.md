# Reference-app assessment (SG-0115)

Assessment of the designs and functionality of ChatGPT, Claude, Open WebUI,
"Muse" and other relevant apps as inspiration. Written 2026-12-05 (P0 cluster
D). The comparison matrix built from this assessment is
`docs/planning/COMPARISON_MATRIX.md`; the reference inventory is
`docs/planning/REFERENCE_INVENTORY.json` (95 entries as counted
2026-12-20: 23 reviewed, 43 mentioned-only, 29 not-reviewed — see
the inventory's `review_status` field; the earlier "94 / 17 / 47 /
30" line was stale and is corrected by swarm K).

> **Stale-scope banner (swarm K, 2026-12-20, base `e9309ef6`):** this
> assessment and `REFERENCE_INVENTORY.json` date from 2026-12-05/09 and
> cover the reference set as it then stood. They do **not** cover
> given references #106–#122, and their per-entry review statuses have
> not been re-verified against upstream since. Do not quote either
> file as the current 122 picture. Current record:
> `docs/planning/ALL_GIVEN_LINKS.md` (all 122, per-item dated
> status/evidence), `requirements/REQ-A`…`REQ-L`, and
> `ADAPTED_CODE_REGISTER.md` A1–A136. Inventory entries for #106–#122
> were deliberately **not** fabricated to fill the gap: the inventory
> schema requires a recorded upstream commit + licence evidence, which
> the repo does not hold for those references, and inventing either
> would be a false review record. Adding them honestly requires a
> live upstream check per reference (commit, licence file, purpose)
> in a future batch. Audit: `SWARM_I_REFERENCE_AUDIT.md`.

## What was assessed

### ChatGPT (assessed from official documentation, not from an inspected implementation)

- **Source:** [Projects in ChatGPT](https://help.openai.com/en/articles/10169521-projects-in-chatgpt)
  (located, not proprietary implementation inspected — master report).
- **Finding:** project organization for conversations (grouping chats + files
  under a project) is a comparison target for Sangam's Projects workspace.
- **Adopted:** Sangam's Projects workspace (projects with files, notes,
  webpages and chats) follows the same organization idea, reimplemented
  natively. Live ChatGPT behaviour was not tested.

### Claude (assessed from official documentation, not from an inspected implementation)

- **Source:** [What are artifacts?](https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them)
  (located, not proprietary implementation inspected — master report).
- **Finding:** artifacts — saved, versioned outputs (documents, code) living
  beside the conversation — are a comparison target for Sangam's saved chat
  artifacts.
- **Adopted:** Sangam's saved chat artifacts / documents / code with
  version-conflict handling (artifact API regression: two concurrent saves
  from one version produce one success and one conflict). Live Claude
  behaviour was not tested.

### Open WebUI (assessed from source-level inspection, Oct 2026 cycle)

- **Sources:** `cooking/open-webui/package.json` (manifest), `cooking/open-webui/src/lib/components/chat/MessageInput.svelte` (imports),
  `cooking/open-webui/LICENSE`, and `integration-program/analysed_md_files_for_implimentation/02-frontend-ui.md`
  ("OpenWebUI Architecture"). The local `cooking/` workspace is NOT present in
  this checkout; the findings below are the Oct cycle's recorded findings,
  re-verified against the master report — no new source review was possible
  from local dirs.
- **Findings:**
  - The historical report labelled Open WebUI "Next.js", but the manifest uses
    SvelteKit/Svelte — corrected; report-wide claims are not trusted without
    source verification.
  - Svelte/SvelteKit + TypeScript + TailwindCSS + i18n; real-time streaming
    (SSE/WebSocket); chat, model selection/configuration, knowledge-base
    integration, optional voice, file handling.
  - The composer separates model selection, attachments, voice and rich input
    modules and uses Svelte stores and DOMPurify.
  - The LICENSE includes branding restrictions and exceptions — no
    source/assets imported; unrestricted MIT-style reuse must not be assumed.
- **Adopted (reimplemented natively, no code copied):** composer separation of
  responsibilities (`mainfiles/frontend/js/features/composer/`); knowledge-base
  integration in chat (`mainfiles/backend/rag.py`); shared chat state
  (`mainfiles/frontend/js/core/state.js`). See `ADAPTED_CODE_REGISTER.md` A1–A3.

### W3C WAI-ARIA Authoring Practices Guide — Tabs (assessed from the public guide)

- **Source:** https://www.w3.org/WAI/ARIA/apg/patterns/tabs/ (keyboard
  activation, focus and panel relationships inform the local repair — master
  report). No example source copied.
- **Adopted:** Library tablist automatic activation
  (`mainfiles/frontend/js/features/library/library.js:129`, SG-0033 decision
  2026-12-04); tab focus restored by stable tab identity
  (`mainfiles/frontend/js/features/tabs/tabs.js`). See `ADAPTED_CODE_REGISTER.md` A5.

### Other reference projects (assessed from the analysed research docs)

- The analysed research set (`integration-program/analysed_md_files_for_implimentation/`,
  16 files) contains substantive sections for 15 further inventory entries —
  Dify, LangFlow, Mem0, n8n, awesome-llm-apps, OpenMAIC, OmniRoute, Overmind,
  Archify, Coolify, Crawl4AI, Hindsight, Keploy, Agency Agents (Design
  Division), VoiceStudio — each recorded with purpose, architecture and
  extracted ideas in `REFERENCE_INVENTORY.json` (`review_status: reviewed`).
- 47 further entries are named in the research docs with no substantive
  findings (`mentioned-only`); 30 are absent from the research docs entirely
  (`not-reviewed`). Neither group contributed assessed designs — that is
  stated in the inventory, not hidden.

## What was NOT assessed

- **"Muse" — UNIDENTIFIED.** The requirement names "Muse" but no product of
  that name is identified anywhere in the record (master report, 2026-10-31:
  "Muse is not uniquely identified"). No identification is invented here: it
  could be a product name, a codename or a mistranscription, and the record
  cannot distinguish those. The assessment therefore covers no "Muse" product.
  Remainder: if Abhishek names the product, assess it and extend the matrix.
- **DeepSeek** — named in the master report as not yet source-reviewed; no
  assessment recorded here (DeepSeek appears in Sangam only as a provider
  integration, not as a design reference).
- **Remaining cloned projects** — the 30 `not-reviewed` + 47 `mentioned-only`
  inventory entries were not source-reviewed; their designs were not assessed.
- **Live product behaviour** — no live ChatGPT/Claude behaviour was tested;
  the assessment rests on the official docs linked above and on the recorded
  Oct-cycle source inspection for Open WebUI.

## Extracted ideas adopted in Sangam (summary)

| Idea | From | Landed in Sangam |
| --- | --- | --- |
| Project organisation of conversations | ChatGPT Projects (docs) | Projects workspace |
| Artifacts beside chat | Claude artifacts (docs) | Saved chat artifacts + version-conflict handling |
| Composer separation of responsibilities | Open WebUI (source inspection) | `features/composer/` modules |
| Knowledge base inside chat | Open WebUI (source inspection) | `backend/rag.py` |
| Tabs keyboard/focus pattern | W3C APG Tabs | Library tablist + `tabs.js` |
| Independently testable stories + acceptance scenarios | GitHub Spec Kit (docs) | Acceptance checklists recorded before each batch (`RESUME.md` / `CODEX_PROGRESS.md`) |
| Visual workflow builder; ADD-only memory extraction; multi-signal retrieval; agent-skill patterns | Dify / LangFlow / Mem0 / awesome-llm-apps (analysed docs) | Recorded as extracted ideas in the inventory; adoption is per-feature work tracked in the traceability rows, not claimed here as shipped |
