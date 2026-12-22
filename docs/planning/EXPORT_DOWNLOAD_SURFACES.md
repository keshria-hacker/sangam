# Export / download surfaces — overwrite-confirmation inventory (SG-0097)

Written 2026-12-05, P1 export/import batch (SG-0097/SG-0168/SG-0169/SG-0171).
Source of truth for the SG-0097 acceptance: every export/download surface in
the app, classified by how it avoids silently overwriting existing content.

## How to read this inventory

Each surface is one of four kinds — the mechanism that makes it
non-overwriting, not a claim:

- **Browser download** — the file lands in the browser's download flow
  (`Content-Disposition: attachment` from the API, or a Blob/object-URL
  anchor from the frontend). It never writes in-app state, so there is no
  in-app content it could overwrite; the browser owns the file-collision
  decision (ask where to save / auto-rename). No in-app confirmation is
  added for these — it would be theatre.
- **Versioned save** — the write appends a new version and a stale
  `expected_version` is rejected with 409, so saved content is never
  silently replaced. The 409 is stronger than a confirmation: the write
  does not happen at all.
- **Review-dialog import** — the import lists every change and applies
  only when the user presses Apply in the dialog.
- **Create-new import** — the import creates fresh rows/ids and never
  touches existing objects.

## Backend attachment routes (all browser downloads)

| Surface | Route | Kind | Check |
| --- | --- | --- | --- |
| Artifact download | `POST /artifacts/{id}/signed-url` then `GET /api/artifacts/download?token=…` (HMAC, 15 min, pinned revision optional) | Browser download | `test_export_import_cluster.py::test_artifact_signed_download_serves_pinned_revision` |
| Chat export (Markdown / JSON) | `GET /chats/{id}/export?format=json\|md` | Browser download | `test_export_import_cluster.py::test_chat_export_downloads` |
| Project snapshot export (v1/v2) | `GET /projects/{id}/export[?include_source_text=true]` | Browser download | `test_export_import_cluster.py::test_project_export_downloads` (+ portability round-trip, SG-0168) |
| Memories export | `GET /memory/export` | Browser download | `test_export_import_cluster.py::test_memory_export_downloads` |
| Original file download | `GET /files/{id}/download` | Browser download | `test_export_import_cluster.py::test_original_file_download` |
| Data-analysis report / dataset | `GET /data-analysis/runs/{id}/report`, `…/dataset.csv` (409 while the run is unfinished) | Browser download | `test_export_import_cluster.py::test_data_analysis_downloads` |
| Generated document | `POST /documents/generate` | Browser download | `test_export_import_cluster.py::test_generated_document_download` |
| Document / sheet / slides export | `POST /artifacts/{id}/export` (PDF, Word, Excel, PowerPoint, OpenDocument, HTML, Markdown, text, CSV, slides handout; tracked-changes Word against a saved revision) | Browser download | `test_p51b106_f.py` (plain states: empty sheet/deck/document refused in plain words, unreadable sheet a plain 422, export note percent-encoded UTF-8 in `X-Sangam-Export-Note` so its em dashes cannot crash the download — batch 106-F) |
| Chat-generated file (inline view) | `GET …/chats/…/attachments/{id}` with `Content-Disposition: inline` | View, not a download | recorded here for completeness; no file is written |

## Frontend blob downloads (all browser downloads)

| Surface | Code | Kind | Browser check |
| --- | --- | --- | --- |
| Chat export button | `downloads.js::downloadConversationExport` (palette, chat sharing) — one palette entry "Export current chat" opening a Markdown/JSON format-choice dialog (FIN-5, M-P41; the two old per-format entries are gone, the download path is unchanged) | Browser download | `verify_export_download_surfaces` |
| Project snapshot export | `projects.js` Export button — shows the canonical confirm overlay ("Review the downloaded file before sharing it.", `features/knowledge/projects.js:1314`) first | Browser download + pre-export sharing confirm | `verify_export_download_surfaces` (confirm accepted, file downloaded) |
| Original file download | `downloads.js::originalFileDownload` (chat attachments, Files) | Browser download | `verify_export_download_surfaces` |
| Code block download | `markdown.js` "Download code" | Browser download | `verify_rich_chat_replies` (existing) |
| Table / chart CSV | `markdown.js` "Download CSV", `data_chart.js` | Browser download | `verify_rich_chat_replies` (existing) |
| Diagram SVG export | `runs.js` "Export diagram as SVG" (`artifact_preview.saveRenderedDiagram`) | Browser download | artifacts workspace check (existing) |
| Diagram source | `diagrams.js` "Download source" | Browser download | `verify_diagram_drafts` (existing; SVG/PNG exports have no browser check — same `downloadBlob` path, recorded gap in coverage, not in behaviour) |
| Generated image download | `image.js` anchor to the media URL | Browser download | No browser check; the anchor download is the same browser-download mechanism as the checked surfaces |
| Design `index.html` download | `design-studio.js` | Browser download | `verify_design_draft_ownership` (existing) |
| Diagnostics JSON | `home.js` | Browser download | `verify_diagnostics_preview` (existing) |
| Memories JSON export | `knowledge.js::exportMemories` | Browser download | `verify_knowledge_state` (existing) |
| Knowledge bundle export | `knowledge.js::exportKnowledge` | Browser download | `verify_knowledge_state` (existing) |
| Settings JSON export | `settings_portability.js` | Browser download | `verify_settings_portability` (existing) |

## In-app replace flows reachable from export/import

| Flow | Kind | Check |
| --- | --- | --- |
| Artifact / document save | **Versioned save** — `PUT /artifacts/{id}` appends an `ArtifactVersion`; a stale `expected_version` → 409 "The saved artifact version has changed." (this is the Documents version check the SG-0097 decision names) | `test_export_import_cluster.py::test_artifact_update_is_versioned_and_rejects_stale_save` |
| Artifact regenerate | **Versioned save** — `POST /artifacts/{id}/regenerate` creates a new version (201), never overwrites | cited; same version mechanism |
| Settings import | **Review-dialog import** — `settings_portability.js::reviewImport` lists changes + skipped values, applies only on Apply, re-checks for concurrent edits before applying | `verify_settings_portability` (existing) |
| Project import | **Create-new import** — `POST /projects/import` creates a fresh project with fresh ids; "Import into a new project" | `test_export_import_cluster.py::test_project_import_creates_new_project` (+ SG-0168 round-trip) |
| Chat import | **Create-new import** — importing a chat creates a new chat (legacy provenance → ownerless, never re-owned) | `test_legacy_exports_owner_fields.py` (existing); picker covered by `verify_chat_import_picker_no_tab_draft` |
| Memory import | **Create-new import** — `POST /memory/import` creates fresh rows; another account's row → 422, legacy rows restore as legacy | `test_legacy_exports_owner_fields.py` (existing) |
| External artifact import | **Create-new import** — `POST /artifacts/import-external` creates a new artifact | `test_document.py` / artifact tests (existing) |

## Explicitly out of scope (recorded boundary, not hidden)

In-place edit saves are not export/download surfaces and were not reworked
for SG-0097: notebook note update (`PUT /notebooks/{id}/notes/{note_id}`,
in-place content replace, no version check), design-system transform
(`POST /design-systems/{id}/transform`, overwrites the contract file in
place), design-studio saves, and the code-agent design-preview asset serve
(`FileResponse`, inline preview, not a download). The model pull in
Models/Fit (`fit.js`) is a server-side model download, not a file
export/download surface. If a future batch adds overwrite confirmation to
edit saves, it starts from this list.

## What was decided (D-EX-1 / D-EX-2)

No new confirmation dialog was added: no surface silently overwrites
existing in-app content, so there is nothing for a dialog to guard. The
Projects pre-export confirm is a sharing warning ("Review the
downloaded file before sharing it"), not an overwrite guard, and stays
as-is — since Phase 2C REF-9 it goes through the canonical confirm overlay
(`shared/confirm.js`), not a native `window.confirm` (no native `confirm()`
call remains in user-facing code). A confirm on every browser download would be theatre — the browser
already owns the file-collision decision.
