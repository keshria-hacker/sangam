# Sangam session handoff

Updated 2026-11-29. This repository file is the durable cross-session memory. Keep it short enough to read on every continuation.

## Standing user instruction

- On “continue” or “next,” pick up unfinished Sangam work and keep implementing and verifying across batches without waiting for repeated prompts. The user prefers active sessions longer than one hour when execution limits allow and wants the pace optimized for one month of subscription access and a weekly usage cap.
- Start with this handoff and use the requirement queue to read only the active rows. Batch related edits and checks, reuse cached fixtures, and keep test output concise. Use an existing skill or plugin when it solves a specific bottleneck and costs less than repeating the work.
- Checkpoint after verified batches with the exact tests, remaining gaps, and next action. Report the latest counts with their meaning. The user's 676+ figure is the earlier unaudited baseline.

## Current work

- [Latest integration verification](CODEX_PROGRESS.md#november-29-verified-release-checkpoint) records 1,847 Ubuntu tests, 61 subtests, 20 focused native Windows tests, 307 Chromium release checkpoints and nine Chat visual comparisons.
- [Flow diagram text](CODEX_PROGRESS.md#november-29-diagram-text-for-keyboard-reading) exposes nodes, decisions and labeled connections by keyboard at 320 pixels. Thirteen focused Chromium checkpoints passed.
- [Account-bound tool approvals](CODEX_PROGRESS.md#november-29-account-bound-tool-approvals) enforce Code and Design review preferences, cancel pending decisions on stop and keep Skill review inputs fixed. The focused backend suite passed 54 checks, with three Skills follow-ups.
- [Reviewed Skill versions](CODEX_PROGRESS.md#november-29-reviewed-skill-versions) invalidates approval if the reviewed script changes, including a legitimate reinstall.
- [Approval expiry and audit privacy](CODEX_PROGRESS.md#november-29-approval-expiry-and-audit-privacy) keeps keyboard focus through retry, closes expired controls, and limits new durable records to redacted metadata.
- Chat tool images belong to the authenticated account and reopen from saved and branched replies. [Image ownership and attachment evidence](CODEX_PROGRESS.md#november-29-saved-image-tool-attachments)
- Chat exports portable JSON and restores a reviewed transcript in a separate private tab. Import creates fresh IDs and restores text and dates. [Conversation portability evidence](CODEX_PROGRESS.md#november-29-private-conversation-json-import)
- Study narrates text selected inside the lesson, protects submitted requests when closing and releases temporary players. [Study narration evidence](CODEX_PROGRESS.md#november-29-study-narration-close-protection)
- History keeps confirmed results through failure, retries by keyboard and loads past the first 100 conversations with the same filters. Enter submits once. [History evidence](CODEX_PROGRESS.md#november-29-older-chat-history-pages)
- Transient startup errors keep the saved session. A confirmed expiry returns to sign-in, and delayed errors from older sessions leave the current token intact. [Authentication evidence](CODEX_PROGRESS.md#november-29-saved-session-startup-recovery)
- [Design Studio preview and download](CODEX_PROGRESS.md#november-29-design-studio-preview-and-download) restores the account's last completed prototype, verifies signed-in preview across two local ports and downloads the original HTML bytes.
- [Responsive Design previews](CODEX_PROGRESS.md#november-29-responsive-design-previews) check real phone, tablet and desktop viewport widths and keyboard scrolling, and preserve the running prototype and draft.
- [Design preview recovery](CODEX_PROGRESS.md#november-29-design-preview-recovery) detects a missing entry file before opening the sandbox, supports retry and keeps the last loaded preview during failure.
- [Linked Design assets and bearer previews](CODEX_PROGRESS.md#november-29-design-previews-without-cookies) cover local stylesheets, scripts, images and fonts inside the sandbox. Exact HTML downloads remain available, including after a preview exceeds its size limit.
- The [November 29 GitHub integration](CODEX_PROGRESS.md#november-29-github-integration) combines the local working-history checkpoint `c77538f` and the GitHub changes through `da36f51` on `integration/full-program`.
- A live GitHub check confirmed `56f9e64` as the branch tip. The verified continuation is on the local integration branch.
- [Study narration](CODEX_PROGRESS.md#november-29-study-narration) plays owner-scoped audio beside the visible lesson or scene. The focused suite passed 30 tests and Chromium reported four Study checkpoints.
- [Complete Study scenes](CODEX_PROGRESS.md#november-29-complete-study-scenes) keep the introduction, later sections and fenced code, and protect draft answers when users return to the full lesson. Chromium verified those changes alongside narration and outline recovery.
- [Knowledge export status](CODEX_PROGRESS.md#november-29-knowledge-export-status) distinguishes successful, unavailable and partial exports, preserving already fetched files. The focused suite passed 45 tests and Chromium reported 13 checkpoints for Knowledge and Study.
- [Full saved-memory download](CODEX_PROGRESS.md#november-29-full-saved-memory-download) streams all visible memories on request. The isolated suite passed 46 tests and verified a download larger than the original 200-record limit.
- [Memory export performance](CODEX_PROGRESS.md#november-29-full-memory-export-performance) measured 25,000 synthetic records in 4.46 seconds with 3.22 MB peak traced Python allocations. Read batches recheck record scope after selection.
- [Stable file export pages](CODEX_PROGRESS.md#november-29-stable-file-export-pages) keep their position during concurrent uploads and deletions. New uploads record per-file creation times.
- [Files cursor compatibility](CODEX_PROGRESS.md#november-29-files-cursor-compatibility) covers mixed legacy and current timestamps without changing stored uploads. Eight isolated Ubuntu checks passed.
- [Files workspace paging](CODEX_PROGRESS.md#november-29-files-workspace-paging) keeps page boundaries, the last results after failure and the selected upload destination. The Chromium release passed 303 checkpoints.
- [Conversation ownership](CODEX_PROGRESS.md#november-29-conversation-ownership-and-timestamps) assigns new direct, streamed, branched and imported conversations to the signed-in account. The isolated Chat and Projects suite passed 97 tests.
- [Private media uploads](CODEX_PROGRESS.md#november-29-private-image-and-audio-uploads) scope new image and audio uploads, job transcription inputs and generated job audio. The focused media suite passed 18 tests.
- [Account-owned generated images](CODEX_PROGRESS.md#november-29-account-owned-generated-images) scope outputs from Image Studio, image edits, jobs and media graphs. The isolated image and media suite passed 62 tests.
- The traceability index has 733 audited requirements and records 435 implemented, 294 partial and 4 unimplemented. SG-0126 now has ten scoped Git commits as evidence. SG-0046 and SG-0224 cover per-reply tool controls and continuity into the final reply. SG-0194, SG-0199 and SG-0200 cover verified ordered lists, emphasis and inline code. Rows overlap and describe requirement coverage.
- Both Chat composers keep tool restrictions through retries, draft recovery and regeneration. Model capability, project settings and the reply format still govern availability. The [tool selection checkpoint](CODEX_PROGRESS.md#november-28-chat-tool-selection) records the fixtures and their results.
- Mistral Small 4, Medium 3.5 and Large 4 now use their documented Tune choices and native Chat streams. The [Mistral checkpoint](CODEX_PROGRESS.md#november-28-mistral-chat-controls) records coverage and remaining live acceptance.
- Groq GPT-OSS 20B and 120B use the published Tune choices and native text streams. Chat also checks Think availability by model. See [Chat modes and Groq controls](CODEX_PROGRESS.md#november-29-chat-modes-and-groq-controls).
- Projects supports reviewed deletion. The owner keeps the conversations privately and can reopen them in History. Project plan items, source links and published links are removed. The [project deletion checkpoint](CODEX_PROGRESS.md#november-29-project-deletion-and-ownership) records multi-account and browser evidence.
- Files preserves the selected upload destination while browsing, and Projects keeps staged uploads, chat titles and snapshot imports through refresh or canceled close. Settings names the recipient of a manual search test. See [upload and search recovery](CODEX_PROGRESS.md#november-29-upload-and-search-recovery).
- Code keeps pending spec and symbol lookups scoped to the workspace. Research identifies the search service and honors the account preference. Doctor previews the exact JSON before a user copies or downloads it. See [workspace recovery and disclosure](CODEX_PROGRESS.md#november-29-workspace-recovery-and-disclosure).
- Chat keeps source previews, chart controls and tool disclosures through the transition from a live reply to its final rendering. The [rich reply checkpoint](CODEX_PROGRESS.md#november-28-rich-reply-evidence) records the narrow-width and provider fixture coverage.
- Dev & QA preserves writing and registration drafts through canceled close, stale results and service-list reload failures. Opt-in Chat draft recovery also remembers web search.
- Chat now has explicit per-reply OpenRouter image and OpenAI WAV output, inline spoken playback, and editable audio-file transcripts. Inspector preserves failed-turn details, and Chat and Projects reuse saved reply documents. Devices protects pairing-name edits and pending actions. Artifacts retains previous results through read failures, Activity confirms destructive actions, and Automations waits for its refreshed list before closing a saved form.
- [Final integration verification](CODEX_PROGRESS.md#november-29-final-integration-verification) records 1,829 passes and one corrected test double in the full Ubuntu run, followed by 75 passing compatibility tests, 29 Windows tests, 289 Chromium release checkpoints, nine visual comparisons and four hosted-media fixture checks.
- History streamed 25,000 messages with sources and 400 conversations at a 512 MiB address-space cap, a 1.73 s median and 330 MiB peak RSS. The streaming benchmark counts original ASGI body bytes. Buffered response parsing reached the cap at 16,000 and 25,000 messages. Physical lower-memory hardware and large browser cases remain open.

## Resume priorities

- SG-0094 and SG-0147 now have owner-scoped original-file download and deletion from Files, with preview and original download from a saved Chat attachment. Legacy original files without an owner still need an upgrade plan. SG-0376 covers supported local generated formats. Live provider accounts and remote artifact URLs remain open.
- The P0 queue still includes draft and close protection, rich-content accessibility, and capability coverage for hosted providers. GitHub CI is configured for pull requests and pushes to `main`. Branch protection and physical lower-memory devices remain unverified.
- Attachment ownership covers new uploads, Image Studio, media jobs, media graphs, Study narration and the Chat image tool. Legacy records need ownership provenance before migration.
- The unused enhanced-routing prototype has two undefined fallback configuration references. Its provider selection, consent and stream contract need review before connection to Chat.
- Design previews passed local same-host and cross-host tests without a session cookie. Test production origins separately. Dynamic asset requests, JavaScript module imports and CSS imports remain open.
- The authenticated Design endpoint currently reads the installation's shared Design directory. Before multi-account use, define ownership for existing prototypes and verify that each account can render and download only its own designs.
- The full earlier handoff is preserved in [Earlier session handoff notes](CODEX_PROGRESS.md#earlier-session-handoff-notes).

## Resume workflow

1. Check Git status and branch divergence before edits.
2. Read the selected rows in [FEATURE_TRACEABILITY.json](FEATURE_TRACEABILITY.json) and trace the normal UI and API entry points.
3. Run the narrowest checks that cover the batch, including the route documentation parity check for new endpoints. When a cross-cutting change warrants it, start a single isolated broad suite once the focused checks pass and continue with independent work.
4. Record the requirement IDs, checks that actually ran, unresolved gaps, and the next batch here and in [CODEX_PROGRESS.md](CODEX_PROGRESS.md).

Use the bundled Python environment and isolated browser fixtures. Run `rtk proxy .\venv\Scripts\python.exe -X utf8 scripts/run_isolated_tests.py --tag focused -- -q tests/test_docs_routes_drift.py` for a narrow example. Use `--cached-embeddings` for retrieval and memory tests. Omit the pytest arguments for a broad run. The runner copies the working tree into the operating system's temporary directory and writes the test log under `test-results`. Record verified release changes and upgrade notes in the [changelog](../../CHANGELOG.md).

Set `--timeout` explicitly for a long custom pytest selection. Passing arguments such as `-- -q` uses the focused runner’s nine-minute default.

Keep Node on the process path for the JavaScript response-controller tests. In the Ubuntu WSL Playwright cache, the executable is under the Python environment’s `playwright/driver` directory.

For a capped History measurement, run the benchmark in an isolated fixture with `--streaming-history --timing-only --with-sources`. This mode retains a bounded tail for response validation. The default benchmark also measures the buffered JSON client.

Use `rtk proxy .\venv\Scripts\python.exe -X utf8 tests/e2e/verify_workspace_tabs.py --only verify_study_drafts` to run one standalone Chromium check. Pass additional check names to cover a batch.

For the two hosted reply workflows, run `rtk proxy .\venv\Scripts\python.exe -X utf8 tests/e2e/verify_app_smoke.py --hosted-media-only`. That check uses an isolated backend and provider fixtures. The app smoke test and isolated pytest runner use native temporary storage for application snapshots and retain verification output under `test-results`.

Use `--design-preview-only` with the smoke test for Design preview, popup and download checks.

The [master prompt](../../integration-program/SANGAM_Codex_Master_Prompt_FULL.md), [roadmap](IMPLEMENTATION_ROADMAP.md), and [reference inventory](REFERENCE_INVENTORY.json) hold the full project context.
