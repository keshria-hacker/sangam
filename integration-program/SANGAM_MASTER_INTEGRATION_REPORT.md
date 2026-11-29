# Sangam integration research — working report

2026-10-31. This report is an incremental evidence ledger, not a completed audit of every repository or feature.

## Baseline and boundaries

- Application: `D:/projects/sangam/sangam_git`, branch `integration/full-program`, HEAD `e54dac6`.
- Origin: `https://github.com/keshria-hacker/sangam.git`. Cached integration remote is 13 commits ahead and lacks one local commit; no fetch, merge or push performed.
- At entry: 171 modified staged paths, 4 added staged paths, 16 staged additions deleted in the worktree, 3 untracked specification documents. All predate this implementation. The earlier chat's clean-unstaged description is no longer current.
- 583 indexed paths; 94 reference directories inventoried with available remote, commit, manifests and license-file hashes in `docs/planning/REFERENCE_INVENTORY.json`. Inventory is metadata, not source-level verification.
- Historical reports: 16 indexed Markdown reports are absent on disk. Read via `git show :<path>` where needed; do not restore or delete them without understanding the user's reorganization. Full historical report review remains pending.

## Verified findings and decisions

| Evidence | Finding | Decision |
| --- | --- | --- |
| `mainfiles/frontend/js/features/tabs/features.js`, `library/library.js` | Four library loaders previously executed a renderer without a container and cached undefined. Indexed-baseline Chromium test reproduces permanent Loading Prompts. | Repair loaders to return functions; capture section identity locally across awaits. |
| `mainfiles/frontend/js/features/tabs/tabs.js` | Replacing tab nodes loses focused element; error interpolation used HTML. | Restore focus by stable tab identity; support Delete and text-only errors. |
| `mainfiles/frontend/js/core/nav.js`, `tabs/tabs.js` | Sidebar destinations and strip tabs have different state owners; Home remains exposed. | Unification is next, after auditing shared renderer state and caller behavior. |
| `mainfiles/frontend/js/core/state.js`, `chat/chat.js`, `shared/http.js` | Signals, shared chat state, centralized authenticated HTTP, temperature/token/reasoning payload. | Extend existing contracts; do not assume per-chat multi-tab isolation. |
| `mainfiles/backend/main.py`, `pyproject.toml`, CI | FastAPI routes, security middleware, Python pytest/coverage and frontend module verification. | Keep current backend. Full Python suite from previous turn was stopped without results; not a pass. |
| Indexed `02-frontend-ui.md` versus `cooking/open-webui/package.json` | Historical report labels Open WebUI Next.js, but manifest uses SvelteKit/Svelte. | Correct that finding; do not trust report-wide claims without source verification. |
| `cooking/open-webui/src/lib/components/chat/MessageInput.svelte` imports | Composer separates model selection, attachments, voice and rich input modules; uses Svelte stores and DOMPurify. | Study separation of responsibilities; do not transplant framework-specific source. Detailed behavior review remains pending. |
| `cooking/open-webui/LICENSE` | Current license includes branding restrictions and exceptions. | No source/assets imported. Do not assume unrestricted MIT-style reuse. |
| `cooking/spec-kit/templates/spec-template.md`, README | Prioritized independently testable stories and acceptance scenarios. | Adopt specification workflow concept using existing project docs; no new permanent dependency. |
| Local frontend-design skill | Explicit design direction and deliberate implementation guidance. | Apply within user's restrained Ink/Paper requirements. |
| Local Graphify skill and installed executable | Graph tooling exists; no existing `graphify-out/graph.json` in app. | Use current import checker and source tracing for scoped repair; full graph extraction deferred, not claimed executed. |

## Competitive evidence

Official documentation was located, not proprietary implementations inspected:

- [ChatGPT Projects](https://help.openai.com/en/articles/10169521-projects-in-chatgpt): project organization is a future comparison target, not a verified Sangam implementation.
- [Claude artifacts](https://support.claude.com/en/articles/17153992-what-are-artifacts-and-how-do-i-use-them): artifacts are a comparison target; live product behavior was not tested.
- [WAI-ARIA Tabs](https://www.w3.org/WAI/ARIA/apg/patterns/tabs/): keyboard activation, focus and panel relationships inform the local repair.
- Muse is not uniquely identified; DeepSeek, further competitors and remaining cloned projects are not yet source-reviewed. No embedding or subscription/API interchangeability is assumed.

## Validation scope

The new Playwright component harness loads actual frontend modules and stylesheet through a loopback server, with deterministic API fixtures and a minimal shell. It verifies client behavior, not full application login, live MCP connections, skill execution, model generation or production readiness. Desktop/mobile screenshots are component evidence, not full-theme visual approval.

Detailed execution results and next actions live in `docs/planning/CODEX_PROGRESS.md`. Requirements retain partial/not-audited status until their full acceptance criteria pass.

## November 15 verification update

The [current traceability index](../docs/planning/FEATURE_TRACEABILITY.json) records 403 implemented, 326 partial and 4 unimplemented requirements across 733 audited rows. The isolated full-app Chromium run now verifies login, Projects, Settings, Chat streaming with a test provider, saved chart replies and actual 200% browser zoom. The broad backend snapshot passed 1,682 tests with 102 skips. Follow-up checks covered the later chart and provider changes. The [implementation checkpoint](../docs/planning/CODEX_PROGRESS.md) records exact runs and the [session handoff](../docs/planning/RESUME.md) records the next requirement groups.
