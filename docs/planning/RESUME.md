# Sangam continuation handoff

Updated 2026-12-03, Asia/Calcutta.

This is the starting document for the next AI agent. It states what is verified, what remains, and how to resume without repeating completed work. Read it before selecting a new implementation batch.

## Current repository state

| Item | Verified state |
| --- | --- |
| Working branch | `integration/full-program` |
| Verified implementation checkpoint | SG-0656 browser access detection, 2026-12-03 (previous checkpoint `9431097` legacy ownership inventory docs, batch commit `d17b71e` legacy ownership inventory) |
| Remote branch tip last checked | `origin/integration/full-program` at `5594bb9`, 0 ahead / 0 behind at the start of the December 3 Design ownership batch; local was 14 ahead at `9431097` before the SG-0656 batch and is now 16 ahead after it (2 commits) |
| Divergence before this handoff update | 16 ahead, 0 behind; all December 3 batches are local only — the push is BLOCKED (no git credentials in this environment, SSH blocked, `gh` not logged in, GitHub connector snapshot push would squash the local commits; a user-approved snapshot push retry on 2026-12-03 failed again with 403 `Resource not accessible by integration` — the Muse GitHub App still has no write access to `keshria-hacker/sangam`, so repo selection in GitHub App settings is still not granted) and the user said on 2026-12-03 to leave it local for now and start the next batch, so keep implementing and committing locally and do not push or ask the push question again |
| Working tree at handoff | clean except untracked `.venv-linux/` (never stage it) |
| Git policy | Preserve existing work. Do not reset, rebase, force-push, or switch branches. Do not push — the push decision is pending with the user. |

Recheck the branch, status, and divergence before editing because the next session may start from a different state.

## User working preference

- When the user says **continue** or **next**, select a concrete unfinished Sangam batch and implement it through verification and a local Git checkpoint.
- Work persistently in related batches. Preserve verified behavior and avoid repeating broad research that the progress log already records.
- Keep durable handoff material current after every verified batch.
- Push verified commits to the existing branch when the user has explicitly authorized it (authorized 2026-12-03 for this continuation), check CI after each push, fix failures related to the changed code, and continue automatically with the next highest-value batch. The GitHub CI workflow only runs on pushes to `main` and on pull requests, so a push to `integration/full-program` triggers no CI run there; record the local CI-equivalent evidence instead. **Superseded for now: the push is blocked (no git credentials, SSH blocked, `gh` not logged in, connector snapshot push would squash commits) and on 2026-12-03 the user said "I don't know but don't stop the work" — commit locally only, do not push, do not ask the push question again.**

## December 3 SG-0656 browser access detection (verified)

SG-0656's narrow detection-only slice, with the architecture and safety boundaries for the whole browser backlog recorded first in `ARCHITECTURE.md` §6.7 and `CODEX_PROGRESS.md`: downloads inherit run gates plus a per-URL allowlist check (currently each navigate URL is NOT checked — recorded gap, not fixed here), destination server-side under `<profile_root>/<run.id>/downloads/`, owner-checked serve only, 25 MB per-file cap, extension/MIME allowlist, no executables/scripts, serve as octet-stream no-store+nosniff; live view only to the run owner, never extract/type text in live payloads, screenshots no-store, no public URL; intervention is cancel = stop after the current action with partial results kept and status cancelled, cannot resume, pause/resume out of scope (no resumable session today), steering is a separate approved action list, never the unauthenticated agent-runtime `_STEERING` dict; login/CAPTCHA is detect + stop + hand off to the user only. A pure function `detect_access_barrier()` in `mainfiles/backend/browser_agent.py` spots login (redirect URL tokens login/signin/sign-in/auth, login title, sign-in + password prompt in extracted text), CAPTCHA (recaptcha/hcaptcha/captcha, "verify you are human"), and access-denied (denied markers, HTTP 401/403 in driver errors) barriers; a lone "login"/"account" word in prose does not fire, timeouts are errors not barriers, and evidence is a matched signal phrase, title, or URL only (≤200 chars) — typed text, password values, and full page text are never echoed. The browser route calls the detector after `run_browser_actions`, adds a `browser.barrier_detected` audit row (kind + URL only), and returns `{"barrier": {...}, "stopped": true}`; run status is unchanged, no auto-retry, no bypass, no login, no driver change, no new endpoint. Evidence: 9 new fake-driver-only tests (`tests/test_sg0656_browser_access_detection.py`, `test-results/dec03-sg0656-focused.log`, 9 passed), 91 frontend modules, full isolated suite **1,876 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-sg0656-full.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 623s, exit 0) — the legacy-inventory baseline of 1,867 passed plus the 9 new tests. One environment-caused failure found during verification is pre-existing, not batch-caused: a direct `pytest` run of the route-level test fails in litellm's httpx init (`InvalidURL: Invalid port: ':1]'`) because the shell's `NO_PROXY` contains bracketed IPv6 entries; the pre-existing `test_browser_endpoint_uses_fake_driver` fails identically on the baseline, and both pass with cleaned `NO_PROXY` and in the isolated suite. SG-0656 moves Not implemented → Partially implemented (detection + response/audit handoff proven; full user handoff UI / early-stop between actions still open); SG-0652/0654/0655 stay Not implemented; traceability counts are now 435 implemented, 295 partially implemented, 3 unimplemented. The batch commit is `b0a9a19` on `integration/full-program`, local only — the push remains blocked. Next batch: the enhanced-routing prototype review.

## December 3 Legacy ownership inventory (verified)

RESUME.md priority 2, inventory only: a read-only inventory (`mainfiles/backend/legacy_inventory.py`, stdlib SQLite opened `mode=ro`, SELECTs only) counts legacy records per category as known (direct owner non-NULL), inferable (FK chain to an owned project/chat), or unknown (no owner, no inferable link, or unreferenced). Two read-only audits (DB models; file storage/routes) found the worst gap is `chat_generated_media` — no owner column, no timestamp, binary blob in SQLite, attributable only via `chat_media_references` → `Message` → `Chat`, ambiguous after branching; other gaps: URL-ingested `UploadedFile` rows are still created today with no owner and `stored_path=""` (indistinguishable from legacy), legacy originals are listable/previewable by everyone but downloadable/deletable by no one with no claim route, media sidecars have optional owners and no list/delete route, legacy chats are deletable by any authenticated account, and `GET /system/backup` exports the whole DB + `uploads/` to any authenticated user. No production data exists in this clone (no `.db`, `uploads/` only a `.gitkeep`), so real legacy counts are 0 here by construction — the inventory must run against a copy of the production database before any migration step. The reversible migration plan is `docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`: inventory, stop creating new ownerless rows, claim endpoints one category at a time following the Design pattern, dry-run adoption of inferable rows with an audit record, quarantine (never delete or guess-owner) for unknown rows, enforcement only last. No migration code, no schema change, no enforcement change in this batch. Evidence: 4 new fixture checks proving exact per-category counts on a seeded DB plus a SHA-256 proof that the inventory (module and CLI) never mutates the database file (`test-results/isolated-pytest-legacy-inventory-focused.log`, 4 passed), 9-check focused regression (new tests + Design ownership + docs drift, `test-results/isolated-pytest-legacy-inventory-regression.log`, exit 0), 91 frontend modules, full isolated suite **1,867 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-legacy-inventory-full.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 608s, exit 0) — the SG-0045 baseline of 1,863 passed plus the 4 new tests. One test-caused failure was found and fixed during verification (the first focused run failed the fixture seed with FOREIGN KEY constraint failed: a single `add_all`/commit flushes the chats batch before users/projects under the async engine with FKs on; the fixture now commits in dependency stages). SG-0094 and SG-0147 stay Partially implemented; traceability counts unchanged (435 implemented, 294 partial, 4 unimplemented). Next batch: the agent browser capability backlog — SG-0656 browser access detection is now done (see above); SG-0652, SG-0654, and SG-0655 remain unimplemented, then the enhanced-routing prototype review.

## December 3 SG-0045/SG-0054 Agent mode truthfulness (verified)

SG-0045/SG-0054's narrow sub-batch: Agent/Council are now truthful about tool calling, Tune discloses their actual fixed parameters, and the dead `agentMaxSteps` setting is wired. Evidence: 6 new backend checks, 1 new browser check plus 3 Tune/agent regression guards, 29-check focused backend regression, 91 frontend modules, full isolated suite **1,863 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-sg0045-full.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 627s, exit 0) — the SG-0043 baseline of 1,857 passed plus the 6 new Python tests. SG-0045 and SG-0054 stay Partially implemented. Remaining gaps are recorded below; none is live-only except the SG-0040–SG-0054 live hosted-provider acceptance itself. The batch commit is `b5846ca` on `integration/full-program`, local only — the push remains blocked. Next batch: the ownership/retention migration inventory (RESUME.md priority 2).

## December 3 SG-0043 reasoning-effort guard (verified)

SG-0043's narrow sub-batch: the frontend no longer invents reasoning efforts for heuristic-reasoning models, and the Chat API clears any effort no provider mapping validated before forwarding to LiteLLM. Evidence: 1 new catalog fixture test (3 subtests), 2 new Chat API tests, 1 new browser check plus 3 Tune regression guards, 91 frontend modules, full isolated suite **1,857 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-sg0043-reasoning-guard.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 591s, exit 0) — the SG-0033 baseline of 1,854 passed plus the 3 new Python tests. SG-0043 stays Partially implemented. Remaining SG-0043 gaps are live-only: Together, Smart Gateway, NVIDIA, OpenAI non-profile, Claude, DeepSeek non-slug, Mistral non-profile, Gemini-unlisted and OpenRouter-cold models need live provider calls to prove which efforts each provider actually accepts, unblocked only by a live account per provider. One batch-caused failure was found and fixed during verification (a Gemini test failed on the first full run; see CODEX_PROGRESS.md). The batch commit is `d9ddf5c` on `integration/full-program`, local only — the push remains blocked. Next batch: SG-0045/SG-0054 Agent mode truthfulness batch, audited and ready.

## December 3 SG-0033 media-job announcement batch (verified)

SG-0033's top gap only: a Media job now announces its outcome — when `watchJob` sees a terminal status it sets the `#mjCreateStatus` live region (`role=status`) and fires a toast, always naming the job id, kind and status ("tts job mj-one succeeded.", "tts job mj-one failed: \<error\>", "tts job mj-one is awaiting approval."; toast types success/error/info). Announcements come only from `watchJob`, never from `loadJobs`, so a list refresh does not re-announce old jobs. A job in `awaiting_approval` (the real backend status; "paused-for-approval" in the task wording) is announced once via a per-watch `approvalAnnounced` flag and the list reloads, while polling continues. A list refresh now preserves keyboard focus: `loadJobs` captures the focused row's job id and button index on the `#mjList` dataset before the `innerHTML` wipe (surviving the `loadVersion` early-return), rows carry `data-job-id` and Refresh buttons carry `data-job-id` plus `aria-label` "Refresh \<kind\> job \<id\>", and `restoreListFocus()` restores focus by job id, falls back to the same index clamped, then to `#mjCreateBtn` when the list is empty or errors — only when focus dropped to `document.body`, never stealing focus. Evidence: focused browser re-run 6/6 PASS (4 new checks plus `verify_media_job_draft` and `verify_media_job_close`; `test-results/dec03-sg0033-focused.log`), 91 frontend modules, full isolated suite **1,854 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-sg0033-full.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 629s, exit 0) — identical counts to the `12e03cc` baseline. SG-0033 stays Partially implemented. Remaining SG-0033 gaps: Design Studio log never announced, one hand-built Settings confirm dialog with no trap/restore, 7 JS smooth-scroll sites ignoring reduced motion, Knowledge graph mouse-only, 200% zoom verified only for Chat + Projects, Runs centre 5s poll not announced, Library tablist lacking arrow-key pattern. No backend changes, no cancel endpoint added, no studio.js / Design Studio log / Settings dialog / smooth-scroll / Knowledge graph / zoom changes. The batch commit is `a91ae24` on `integration/full-program`, local only — the push remains blocked. Next batch: SG-0040–SG-0054 live hosted-provider acceptance.

## December 3 SG-0086 inline-math batch (verified)

SG-0086 Gap 1 only: a wide inline equation is now a focusable named scroll region at 320 pixels (same treatment as display math, with an equation-specific accessible name from its index and truncated LaTeX source), and every Copy LaTeX button — inline and display — has a distinct accessible name identifying its equation and copies that equation's source. CSS adds `.assistant-response .math-inline{display:inline-block; max-width:100%; overflow-x:auto; white-space:nowrap;}` plus the matching focus-visible outline. KaTeX rendering and display-math behaviour are unchanged; no screen-reader output beyond what Sangam code explicitly provides is claimed (KaTeX renders after sanitisation). Evidence: focused `verify_rich_chat_replies` with 3 new PASS lines (`test-results/dec03-sg0086-inline-math-focused.log`), 91 frontend modules, full workspace-tabs suite 168 PASS / 0 skips with zero uncaught browser errors (`test-results/dec03-sg0086-workspace-tabs.log`), full isolated suite **1,854 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-sg0086-inline-math-full.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 598.64s). SG-0086 stays Partially implemented. Remaining SG-0086 gaps (2–8): bar/line chart parity, Mermaid diagram text views, reasoning/rewrite finalisation, Markdown images, Knowledge graph, Research/Analytics surfaces, table scope, citation excerpts, 200% zoom. SG-0033's top gap (Media job completion announcements) is now closed by the batch above. Pre-existing, not batch-caused: the full `verify_app_smoke.py` run fails in `verify_hosted_media_replies` identically on the unmodified baseline, while `--hosted-media-only` passes with and without this batch. Next batch: SG-0040–SG-0054 live hosted-provider acceptance.

## December 3 SG-0009/SG-0010 batch (verified)

Security allowlist, run and scope-check inputs now mark the workspace draft (per-group baselines; a successful submit clears only its own group, a failed submit keeps the text dirty). A Media tab keeps its pending-action marker after the job's 202 until the job reaches a terminal state, so closing warns that the submitted request will keep running — the close never cancels the job. Workflow runs warn while their run request is in flight (synchronous POST, no code change). Evidence: 3 new backend checks, 3 new browser checks plus 4 regression-guard browser checks, 55-check focused regression, 91 frontend modules, full isolated suite **1,854 passed, 101 skipped, 0 failed** (`test-results/isolated-pytest-dec03-sg0009-sg0010-full.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 602s). Both requirements stay Partially implemented. Remaining SG-0009/SG-0010 follow-ups: Media Studio pipeline warn-after-submit, owner-scoping for debate jobs and Ollama pulls (and the unfiltered benchmark list), frontend callers for Knowledge crawls / Engineering chain runs / Teams debates, and the dialog-scoped Chat import picker. No cancel endpoint was added for workflow/crawl/engineering/benchmark runs — warn + continues is the accepted semantics.

## Verified baseline

The latest release checkpoint passed the following checks.

| Check | Result | Evidence |
| --- | --- | --- |
| Isolated Ubuntu suite | 1,847 passed, 101 skipped, 16 warnings, 61 subtests passed | `test-results/isolated-pytest-nov29-release-reverified.log` |
| Focused Windows suite | 20 passed | `test-results/isolated-pytest-nov29-release-native.log` |
| Preview-focused Windows suite | 7 passed | `test-results/isolated-pytest-nov29-inline-design-native.log` |
| Chromium release gate | 307 checkpoints, no skips | `test-results/browser-release-nov29-diagram-text.log` |
| Focused diagram browser checks | 13 passed | `test-results/nov29-diagram-structured-text.log` |
| Chat visual comparisons | 9 passed, 0.02% to 0.05% changed pixels | `test-results/nov29-diagram-visuals.log` |
| Frontend static module linking | 91 modules passed | `scripts/check_frontend_modules.mjs` |

The Chromium release log includes a canceled route callback during teardown. The suite exited successfully and reported `Browser release checks passed.`

The traceability index contains 733 audited requirements. Its current counts are 435 implemented, 294 partially implemented, and 4 unimplemented. These are evidence classifications, not a product-completion percentage.

## December 3 Design ownership batch (verified)

Generated Design projects are account-scoped: a new `design_projects` table records the owner, the serve route returns 403 for another account's preview/download/linked asset, the Code Agent denies another account's Design read/write before any file is touched, and a legacy (ownerless) project stays readable until claimed explicitly (`POST /api/designs/{project_id}/claim`) or by a first Code Agent write. Evidence: 4 focused two-account backend checks, 40 regression checks, 91 frontend modules, real-browser Design checks including a second account denied and the owner still opening the claimed Design across the frontend/API origin pair, and the workspace-tabs Design checks. Full isolated suite, final result: **1,851 passed, 101 skipped, 17 warnings, 61 subtests passed, 0 failed** (`test-results/isolated-pytest-dec03-design-ownership-full-cached3.log`, `--cached-embeddings --scratch-dir /dev/shm/sangam-suite`, 624s, exit 0) — the November 29 baseline of 1,847 passed plus the 4 new Design ownership tests. A run without cached embeddings failed 24 memory/RAG tests, all proven pre-existing by failing identically on the unmodified baseline commit in this environment (missing MiniLM archive; those 8 files pass 277/277 with cached embeddings). A cached run on the default `/tmp` snapshot is invalid as evidence — disk-full on the 512M `/tmp` tmpfs. Traceability counts are unchanged (SG-0080, SG-0095, SG-0152 evidence updated, no status change).

## Recent completed batches

| Commit | Completed work | Primary evidence |
| --- | --- | --- |
| `a91ae24` | SG-0033 media-job announcements, 2026-12-03: `watchJob` announces job success, failure and awaiting-approval in the live region and a toast, naming job id, kind and status; list refreshes preserve keyboard focus by job id; full suite 1,854 passed | Focused 6/6 browser checks (4 new), 91 frontend modules, full isolated suite |
| `feat(sg-0086)` | SG-0086 Gap 1 (inline math), 2026-12-03: wide inline equations are focusable named scroll regions at 320 pixels and every Copy LaTeX button names its own equation; full suite 1,854 passed | Focused `verify_rich_chat_replies` with 3 new PASS lines, 168-check workspace-tabs suite, 91 frontend modules, full isolated suite |
| `6e28e22` | SG-0009/SG-0010 remaining acceptance, 2026-12-03: Security draft indicators, Media-tab close warning while a job runs after submit, workflow-run close warning, backend proof for media survival, workflow completion and debate stop; full suite 1,854 passed | Three new backend checks, three new browser checks, 55-check regression, 91 frontend modules, full isolated suite |
| `b484592` + `8d672a2` | Design ownership, 2026-12-03: account-scoped Design previews, downloads, linked assets and Code Agent generation, with legacy compatibility and explicit claim; full suite 1,851 passed | Four focused two-account backend checks, 40 regression checks, 91 frontend modules, real-browser two-account checks, full isolated suite |
| `38d07a0` | Responsive Design preview widths and narrow-layout scrolling | Four focused Chromium checks |
| `f4a46a7` | Design preview recovery that retains the last good preview | Focused API and Chromium checks |
| `adb048a` | Mixed legacy and current upload cursor ordering | Eight isolated checks and 25,000-row measurement |
| `8444bd5` | Files paging, retry, and stable visible results | Chromium release checks |
| `c7ee0cd` | Account-bound Code, Design, and Skill approvals | 54 focused backend checks |
| `bfbf7cc` | Approval expiry, cancellation, focus recovery, and redacted audit metadata | 45 backend and seven Chromium checks |
| `e10e517` | Sandboxed Design previews with linked local assets | Backend and real-app browser checks |
| `f3a700c` | Skill approval invalidation after script changes | Five focused backend checks |
| `e1f802d` | Cookie-independent Design previews and safe popup rendering | API, native, and Chromium checks |
| `4493af6` | Keyboard-readable flow diagram nodes and connections | 13 focused Chromium checks |

Read the matching section in [CODEX_PROGRESS.md](CODEX_PROGRESS.md) for behavior, limits, files, and exact test evidence. The changelog records user-visible behavior in [CHANGELOG.md](../../CHANGELOG.md).

## Highest-value pending work

Select one coherent batch. Read the exact row in [FEATURE_TRACEABILITY.json](FEATURE_TRACEABILITY.json), trace its UI and API paths, then update its evidence only after running the related checks.

1. **Remaining P0 cross-cutting acceptance** (next batch; Design ownership, the SG-0009/SG-0010 audit batch, the SG-0086 Gap 1 inline-math batch and the SG-0033 media-job announcement batch above are complete)
   - SG-0009 and SG-0010: the highest-value gaps are closed; the remaining follow-ups are the Media Studio pipeline warn-after-submit, owner-scoping for debate jobs and Ollama pulls, frontend callers for Knowledge crawls / Engineering chain runs / Teams debates, and the dialog-scoped Chat import picker. Do not start these as a bundle — pick one narrow slice.
   - SG-0033 and SG-0086 need broader assistive-technology and rich-content acceptance beyond current keyboard and zoom evidence. SG-0086 Gap 1 (inline math) is now closed; SG-0086 gaps 2–8 (bar/line chart parity, Mermaid diagram text views, reasoning/rewrite finalisation, Markdown images, Knowledge graph, Research/Analytics surfaces, table scope, citation excerpts, 200% zoom) remain open. SG-0033's top gap (Media job completion announcements) is now closed; its remaining gaps are the Design Studio log never announced, one hand-built Settings confirm dialog with no trap/restore, 7 JS smooth-scroll sites ignoring reduced motion, Knowledge graph mouse-only, 200% zoom verified only for Chat + Projects, Runs centre 5s poll not announced, and Library tablist lacking arrow-key pattern.
   - SG-0040 through SG-0054 need live hosted-provider acceptance and the remaining capability mappings. The SG-0043 reasoning-effort guard and the SG-0045/SG-0054 Agent mode truthfulness batch are complete (see above); the remaining SG-0040–SG-0054 work is live hosted-provider acceptance, which needs live provider accounts.
   - Keep the scope narrow. Do not relabel a requirement as implemented only from code inspection.

2. **Ownership and retention migration plan** (inventory done; no migration code yet)
   - SG-0094 and SG-0147 already protect new owner-scoped file operations.
   - Legacy original files, attachments, and generated media are now inventoried (`mainfiles/backend/legacy_inventory.py`) and the reversible migration plan is recorded in `docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md` — run it against a copy of the production database before any migration step; the next step is Phase 1 (stop creating new ownerless URL/crawl-ingested rows), then claim endpoints one category at a time.
   - Build an inventory and reversible migration plan before changing historic records.

3. **Agent browser capability backlog**
   - SG-0652, SG-0654, and SG-0655 remain unimplemented; SG-0656 is now Partially implemented (detection + response/audit handoff proven; full user handoff UI / early-stop between actions still open).
   - They cover authorized browser downloads and organization, live browser activity, user intervention during a run, and login or CAPTCHA detection with handoff.
   - Architecture and safety boundaries are recorded in `ARCHITECTURE.md` §6.7 before implementing further browser automation.

4. **Known architecture review**
   - The unused enhanced-routing prototype has two undefined fallback configuration references.
   - Review its provider selection, consent, and stream contract before connecting it to Chat.

## Explicitly open acceptance areas

- Hosted provider accounts, live model capability behavior, and remote artifact URLs
- Production origins and physical lower-memory devices
- Browser branch protection and hosted CI confirmation
- Mermaid descriptions and physical screen-reader validation
- Legacy ownership provenance and migrations

## Required resume procedure

1. Read this file, the relevant master-prompt section, the exact traceability rows, and current Git state.
2. Preserve all existing staged and unstaged work. Inspect it before touching overlapping files.
3. Trace the normal UI and API route for the selected requirement before editing.
4. Add focused tests for a specific regression when existing coverage does not prove the requested behavior.
5. Run the narrowest meaningful checks first. Run a broader isolated suite after focused checks pass when the change crosses UI, backend, authentication, persistence, or shared rendering.
6. Record the requirement IDs, implementation boundaries, checks actually run, unresolved limitations, and the next batch in this file and [CODEX_PROGRESS.md](CODEX_PROGRESS.md).
7. Stage only the files for the verified batch. Run whitespace and credential-format checks. Commit with a scoped message.

## Common verification commands

All shell commands require the `rtk` prefix. Use the repository root `D:\projects\sangam\sangam_git`.

```powershell
rtk proxy git status --short --branch
rtk proxy git log -12 --oneline
rtk proxy node --experimental-vm-modules scripts/check_frontend_modules.mjs
rtk proxy .\venv\Scripts\python.exe -X utf8 scripts/run_isolated_tests.py --tag focused -- -q tests/test_docs_routes_drift.py
rtk proxy .\venv\Scripts\python.exe -X utf8 tests/e2e/verify_workspace_tabs.py --only verify_study_drafts
rtk proxy .\venv\Scripts\python.exe -X utf8 tests/e2e/verify_app_smoke.py --design-preview-only
```

Use `--cached-embeddings` for retrieval and memory checks. Set an explicit `--timeout` for a long custom isolated suite. The isolated runner uses temporary application data and writes diagnostics under `test-results/`.

Linux note (2026-12-03): the same commands run without the `rtk` prefix, using the repository virtual environment (`.venv-linux/bin/python`) and system `node`. The shell proxy environment breaks `litellm` import under `httpx`, so run backend tests through `scripts/run_isolated_tests.py`, which strips the environment. Retrieval/memory tests need the MiniLM archive at `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx.tar.gz` (downloadable from `https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz`); without it those 24 tests fail identically on the unmodified baseline. The Playwright Node downloader stalled on this network; Chromium was installed by downloading the Playwright builds with `curl` into `~/.cache/ms-playwright/` instead.

For the full browser gate, use the project’s configured cached WSL Playwright environment and run `scripts/verify_browser_release.py`. Review existing command history in [CODEX_PROGRESS.md](CODEX_PROGRESS.md) when reconstructing that environment.

## Source documents

- [Master prompt](../../integration-program/SANGAM_Codex_Master_Prompt_FULL.md)
- [Requirement index](FEATURE_TRACEABILITY.json)
- [Detailed progress and evidence](CODEX_PROGRESS.md)
- [Implementation roadmap](IMPLEMENTATION_ROADMAP.md)
- [Architecture](../../ARCHITECTURE.md)
- [Reference inventory](REFERENCE_INVENTORY.json)
- [Changelog](../../CHANGELOG.md)
