# Feature comparison matrix — Sangam vs reference apps (SG-0114)

Generated 2026-12-05 (P0 cluster D). Every row carries Sangam evidence (a
traceability row or a test/file) and a reference-app evidence source — or an
explicit "not assessed" flag. Gaps are marked as gaps; nothing is inferred
from a product's marketing page.

Scope notes (see `docs/planning/REFERENCE_ASSESSMENT.md` for the full
assessment, and decision D1 in RESUME.md): **"Muse" has no column** — the
requirement names "Muse" but no product of that name is identified anywhere in
the record (master report: "Muse is not uniquely identified"), so no
identification is invented. ChatGPT and Claude cells rest on the official
documentation linked in the master report (not on inspected implementations —
live product behaviour was not tested). Open WebUI cells rest on the Oct 2026
source-level inspection recorded in the master report + the analysed research
docs. DeepSeek and further competitors were not source-reviewed.

Legend: ✅ Implemented (Sangam evidence cited) · ◐ Partial (see note) ·
❌ Gap (not built) · — Not assessed in this record.

| Feature area | Sangam | ChatGPT | Claude | Open WebUI | Gap / note |
| --- | --- | --- | --- | --- | --- |
| Projects / organisation of conversations | ✅ Projects workspace with per-project files, notes, webpages and chats (`mainfiles/backend/api_routes/projects_routes.py`; `tests/e2e/verify_workspace_tabs.py`) | ✅ Projects — official docs: https://help.openai.com/en/articles/10169521-projects-in-chatgpt (comparison target in master report; live behaviour not tested) | — Not assessed in this record | — Not assessed in this record for projects specifically | None for Sangam; ChatGPT Projects was a future comparison target, now recorded as assessed-from-docs |
| Artifacts (saved replies, code, documents beside chat) | ✅ Saved chat artifacts, documents, code; artifact API with version-conflict handling (`tests/test_api.py` artifact regression; SG-0003) | — Not assessed in this record | ✅ Artifacts — official docs: https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them (comparison target in master report; live behaviour not tested) | — Not assessed in this record | None for Sangam; Claude artifacts was a future comparison target, now recorded as assessed-from-docs |
| Chat + streaming (multi-model) | ✅ Streaming chat over OpenAI-compatible gateways, Ollama, MCP; provider catalog with capability labels (SG-0040, SG-0041; `tests/test_live_provider_acceptance.py` harness) | ✅ Per public product behaviour (not inspected) | ✅ Per public product behaviour (not inspected) | ✅ Chat interface, streams, history; Svelte/SvelteKit + SSE/WebSocket (`02-frontend-ui.md` "OpenWebUI Architecture") | None for Sangam core; live hosted-provider acceptance stays BLOCKED (no live accounts) |
| Model selection + capability indicators | ✅ Selector shows connection status + full truthful capability set (SG-0040; `verify_selector_capability_labels`) | ✅ Per public product behaviour (not inspected) | ✅ Per public product behaviour (not inspected) | ✅ Model selection & configuration in the chat UI (analysed docs) | None |
| File upload + RAG / knowledge base | ✅ Uploads, PDF/DOCX/XLSX parsing, ChromaDB RAG with owner-or-linked visibility (`mainfiles/backend/rag.py`, `rag_visibility.py`) | ✅ Per public product behaviour (not inspected) | ✅ Per public product behaviour (not inspected) | ✅ Knowledge-base integration in chat (analysed docs; composer separates attachments) | None for Sangam core; legacy-owner residuals remain (SG-0094/SG-0147, deliberate) |
| Voice (STT/TTS, narration) | ◐ Partial — voice input/output, lesson narration and voice studio exist; live real-time voice engine acceptance is blocked (SG-0676) and `test_voice.py` needs a larger scratch tmpfs for a single green run | ✅ Per public product behaviour (not inspected) | — Not assessed in this record | ✅ Voice interaction (optional) in the chat UI (analysed docs) | Live real-time voice engine acceptance blocked; no live account |
| Multi-agent / teams / debates | ◐ Partial — Agents Hub, Teams, Council/debate runs exist; Hub run-panel model picker still open (SG-0045 stays Partial) | — Not assessed in this record | — Not assessed in this record | — Not assessed in this record | Hub run-panel model picker (SG-0045 remainder) |
| Skills / reusable behaviours | ✅ Skills system with registry, packs, Library (`tests/test_skill_registry.py`; SG-0099 external cooking workspace still unidentified) | — Not assessed in this record | — Not assessed in this record | — Not assessed in this record | SG-0099 external cooking reference workspace unidentified (recorded, not guessed) |
| Model comparison / arena | ✅ Compare + Arena with disclosed 500-token reply cap (SG-0054; `verify_compare_reply_cap_disclosed`) | — Not assessed in this record | — Not assessed in this record | — Not assessed in this record | None |
| Accessibility (keyboard, focus, reduced motion, zoom, text views) | ◐ Partial — keyboard/focus/reduced-motion/zoom/text views implemented and checked (SG-0033/SG-0086 Implemented); physical screen-reader pass BLOCKED (NVDA/VoiceOver out of reach here) | — Not assessed in this record | — Not assessed in this record | — Not assessed in this record | Physical screen-reader pass blocked |
| Local-first, single-user, SQLite | ✅ Single-user, local-first, SQLite by design (`NOTICE`; `ARCHITECTURE.md` §1) | ❌ Gap vs reference — hosted multi-user service (public knowledge, not inspected) | ❌ Gap vs reference — hosted multi-user service (public knowledge, not inspected) | ◐ Self-hostable (public knowledge, not inspected) | Deliberate Sangam design direction, not a defect |
| Provider choice (bring your own key / local models) | ✅ OpenAI-compatible gateways, Ollama, LM Studio, Groq, Together, OpenRouter, DeepSeek, Mistral, Gemini, vLLM via LiteLLM + native paths (`ARCHITECTURE.md` §7) | ❌ Gap vs reference — single-provider service (public knowledge, not inspected) | ❌ Gap vs reference — single-provider service (public knowledge, not inspected) | ✅ Multi-model support (analysed docs) | None |
| Spec/acceptance workflow | ✅ Acceptance checklists recorded before implementation; per-row acceptance + tests in `FEATURE_TRACEABILITY.json` (SG-0134 mapping defined; error-state coverage is the remainder — see `ACCEPTANCE_TEST_COVERAGE.md`) | — Not assessed in this record | — Not assessed in this record | — Not assessed in this record | SG-0134 remainder: 323 Implemented rows name neither interaction nor error state in their recorded tests |

## Evidence and gaps summary

## Corrections since generation (2026-12-08, Phase 2D batch FIN-9, Pass 1 — dated note; the generated table above stays as written)

- **SG-0045 Hub run-panel model picker: CLOSED 2026-12-06** (P0 leftovers batch, D-P0X-5–D-P0X-8 — model select with owner-scoped models, tool-less models disabled, pre-check blocking invalid starts). The matrix rows saying "Hub run-panel model picker (SG-0045 stays Partial)" and the open-gap list entry for it are stale; SG-0045 is Implemented in `FEATURE_TRACEABILITY.json` (live Agent tool-call acceptance on a hosted tool-capable model remains BLOCKED, as the row's decision text records).
- **SG-0134 error-state remainder: superseded by the programme close-out coverage map.** The "323 Implemented rows name neither interaction nor error state" figure is the Dec-5 count; the regenerated `ACCEPTANCE_TEST_COVERAGE.md` (enforced by `tests/test_cluster_d_records.py`) counts **348 rows naming neither state and 468 naming no error state** (interaction named 280, error named 261, both 160, of 729 Implemented; 726 name an executed acceptance test, 3 carry a recorded reason, 0 unresolved). The counts remain a lower bound over recorded prose, not a claim of untested behaviour.

- Sangam evidence is traceable: every ✅/◐ cell cites a file, test or
  traceability row. The inventory of all 733 requirements with their
  inspection state is `docs/planning/FEATURE_INVENTORY.md`.
- Reference-app cells marked "— Not assessed" are honest gaps in THIS record,
  not claims about the product. Filling one requires a cited source (official
  docs link or inspected source), not a guess.
- Open gaps for Sangam from this matrix: Hub run-panel model picker (SG-0045),
  physical screen-reader pass (SG-0033/SG-0086 blocked slice), live
  hosted-provider acceptance (42 rows blocked), live real-time voice engine
  (SG-0676), SG-0099 cooking workspace identification, SG-0134 error-state
  coverage. All are recorded in their rows' decision text, never claimed.
