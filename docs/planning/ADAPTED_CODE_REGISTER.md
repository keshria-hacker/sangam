# Adapted-code register (SG-0119)

Complete per-path map of copied or adapted code. Generated 2026-12-05 (P0
cluster D); kept current by `tests/test_cluster_d_records.py`, which asserts
no reference-source directory exists under the repo root.

## 1. Copied code paths: vendored frontend libraries ONLY (stabilisation batch 8)

| Check | Result |
| --- | --- |
| Reference-source directories in the repo (`cooking/`, any of the 94 inventoried repository names as a directory) | None present — verified by scan 2026-12-05 (`ls cooking` → no such directory; no inventory repository name exists as a directory under the repo root). |
| Third-party source files copied into `mainfiles/` | The vendored frontend libraries ONLY (stabilisation batch 8, 2026-12-07, D-STAB8-2/D-STAB8-4): marked 15.0.7, DOMPurify 3.2.4, highlight.js 11.11.0 (+ themes at 11.11.0/11.9.0), KaTeX 0.16.9 (+ 60 font files), Mermaid 10.6.1 — verbatim CDN bytes under `mainfiles/frontend/js/vendor/`, hashes pinned in `scripts/vendor_manifest.json`, notices in `THIRD_PARTY_NOTICES.md` §1. No other third-party source is copied into `mainfiles/`; the only other vendored-style content is the app's own assets. |
| Third-party templates copied into the product | None (Spec Kit templates were studied, not copied). |
| Third-party assets (pixel art, images, fonts) | The KaTeX fonts above (MIT, via the KaTeX package LICENSE); no other reuse (see `NOTICE`). |

Verification method: directory scan against the 94 names in
`docs/planning/REFERENCE_INVENTORY.json` + `git status` showing no such paths
tracked. If a reference directory is ever added, this register must gain a row
for every file taken from it before it ships.

## 2. Adapted ideas (reimplemented natively — no source copied)

| # | Sangam path | Upstream source | License | Notice location |
| --- | --- | --- | --- | --- |
| A1 | `mainfiles/frontend/js/features/composer/` (`model_tool_selection.js`, `popovers.js`, `slash.js`) — composer separates model selection, attachments/tools, slash commands and popovers into distinct modules | Open WebUI — https://github.com/open-webui/open-webui — `src/lib/components/chat/MessageInput.svelte` (composer separates model selection, attachments, voice and rich input modules; Svelte stores + DOMPurify) | LICENSE inspected 2026-10-31: includes branding restrictions and exceptions; not MIT-style unrestricted reuse. No code/assets imported. | `THIRD_PARTY_NOTICES.md` §5, `THIRD_PARTY_CREDITS.md`, `docs/planning/REFERENCE_INVENTORY.json` (`open-webui`, reviewed) |
| A2 | `mainfiles/backend/rag.py` + `mainfiles/backend/rag_visibility.py` — knowledge-base / file retrieval inside chat (owner-or-linked visibility, SQL-selected file ids) | Open WebUI — knowledge-base integration in the chat surface (concept only) | As A1. | As A1. |
| A3 | `mainfiles/frontend/js/core/state.js` — shared chat/workspace state (signals + centralized authenticated HTTP) | Open WebUI — Svelte stores for chat state (concept only; Sangam uses its own signals/state module, not Svelte) | As A1. | As A1. |
| A4 | `docs/planning/RESUME.md` + `docs/planning/CODEX_PROGRESS.md` — acceptance checklists defined and recorded BEFORE implementing each batch; `docs/planning/FEATURE_TRACEABILITY.json` acceptance + tests per row | GitHub Spec Kit — https://github.com/github/spec-kit — prioritized independently testable stories with acceptance scenarios (`templates/spec-template.md`, README) | License obligations for future copying still require verification. No templates copied. | `THIRD_PARTY_NOTICES.md` §5, `THIRD_PARTY_CREDITS.md`, `docs/planning/REFERENCE_INVENTORY.json` (`spec-kit`, reviewed) |
| A5 | `mainfiles/frontend/js/features/library/library.js:123` — Library tablist uses automatic activation; `mainfiles/frontend/js/features/tabs/tabs.js` — keyboard/focus interaction, focus restored by stable tab identity | W3C WAI-ARIA APG, Tabs pattern — https://www.w3.org/WAI/ARIA/apg/patterns/tabs/ — keyboard activation, focus and panel relationships | W3C Document License / no example source copied. | `THIRD_PARTY_NOTICES.md` §5, `THIRD_PARTY_CREDITS.md` |

## 3. What "adapted" means here

Each row above is an idea, pattern or API shape that was studied and then
reimplemented in Sangam-native code. No upstream file was copied, transpiled
or vendored for those rows; no upstream branding, asset or license text is reproduced in the
product for them. The one exception to "no vendoring" is the verbatim
vendored frontend libraries in §1 above (stabilisation batch 8) — those are
copies, not adaptations, and are recorded there and in
`THIRD_PARTY_NOTICES.md` §1 + `scripts/vendor_manifest.json`, not in §2.
If a future change does copy upstream code, this register gains a
row with the exact Sangam path, the exact upstream path + commit, the license,
and the notice location — before the change ships.
