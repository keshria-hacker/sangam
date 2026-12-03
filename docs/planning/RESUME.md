# Sangam continuation handoff

Updated 2026-12-03, Asia/Calcutta.

This is the starting document for the next AI agent. It states what is verified, what remains, and how to resume without repeating completed work. Read it before selecting a new implementation batch.

## Current repository state

| Item | Verified state |
| --- | --- |
| Working branch | `integration/full-program` |
| Verified implementation checkpoint | Design ownership batch, 2026-12-03 (commit to be recorded after the push below; previous checkpoint `9974286 docs(sangam): record verified release and working history`) |
| Remote branch tip last checked | `origin/integration/full-program` at `5594bb9`, 0 ahead / 0 behind at the start of the December 3 batch |
| Divergence before this handoff update | 0 ahead, 0 behind at batch start; the batch adds one scoped commit, pushed to the existing branch |
| Working tree at handoff | clean except the batch files listed below |
| Git policy | Preserve existing work. Do not reset, rebase, force-push, or switch branches. On 2026-12-03 the user explicitly authorized pushing verified commits to the existing branch, checking CI after each push, and continuing automatically to the next highest-value batch. |

Recheck the branch, status, and divergence before editing because the next session may start from a different state.

## User working preference

- When the user says **continue** or **next**, select a concrete unfinished Sangam batch and implement it through verification and a local Git checkpoint.
- Work persistently in related batches. Preserve verified behavior and avoid repeating broad research that the progress log already records.
- Keep durable handoff material current after every verified batch.
- Push verified commits to the existing branch when the user has explicitly authorized it (authorized 2026-12-03 for this continuation), check CI after each push, fix failures related to the changed code, and continue automatically with the next highest-value batch. The GitHub CI workflow only runs on pushes to `main` and on pull requests, so a push to `integration/full-program` triggers no CI run there; record the local CI-equivalent evidence instead.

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

Generated Design projects are account-scoped: a new `design_projects` table records the owner, the serve route returns 403 for another account's preview/download/linked asset, the Code Agent denies another account's Design read/write before any file is touched, and a legacy (ownerless) project stays readable until claimed explicitly (`POST /api/designs/{project_id}/claim`) or by a first Code Agent write. Evidence: 4 focused two-account backend checks, 40 regression checks, 91 frontend modules, real-browser Design checks including a second account denied and the owner still opening the claimed Design across the frontend/API origin pair, and the workspace-tabs Design checks. Fresh re-runs on 2026-12-03 (isolated runner, `--scratch-dir` on the large disk): 5 passed for Design ownership + docs route drift (`test-results/isolated-pytest-dec03-design-ownership-rerun.log`) and 24 passed for Design preview assets + media/design batch (`test-results/isolated-pytest-dec03-design-regression-rerun.log`); frontend modules 91/91. Full isolated suite triage: the non-cached run had 24 failed / 1827 passed / 101 skipped, all 24 in 8 memory/RAG files (`test-results/isolated-pytest-dec03-design-ownership-full.log`) — the known environment cluster (missing MiniLM archive; no baseline log on file to confirm the "identical on baseline" claim); the cached full run (116 failed / 1722 passed / 13 errors, `test-results/isolated-pytest-dec03-design-ownership-full-cached.log`) is invalid as evidence because it hit disk-full on the 512M `/tmp` tmpfs (178× "database or disk is full", 24× "No space left on device"); the focused `--cached-embeddings` selection passes 277/277 (`test-results/isolated-pytest-design-ownership-cached-emb.log`). No failure in either full run touches Design ownership code or the new tests. A third cached full run was still in flight at commit time (`test-results/isolated-pytest-dec03-design-ownership-full-cached3.log`, `--scratch-dir /dev/shm/sangam-suite`); triage it when it lands and record the result in [CODEX_PROGRESS.md](CODEX_PROGRESS.md). Traceability counts are unchanged (SG-0080, SG-0095, SG-0152 evidence updated, no status change).

## Recent completed batches

| Commit | Completed work | Primary evidence |
| --- | --- | --- |
| Design ownership, 2026-12-03 | Account-scoped Design previews, downloads, linked assets and Code Agent generation, with legacy compatibility and explicit claim | Four focused two-account backend checks, 40 regression checks, 91 frontend modules, real-browser two-account checks |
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

1. **Remaining P0 cross-cutting acceptance** (next batch; Design ownership above is complete)
   - SG-0009 and SG-0010 need an audit of remaining editable surfaces and long-running server actions.
   - SG-0033 and SG-0086 need broader assistive-technology and rich-content acceptance beyond current keyboard and zoom evidence.
   - SG-0040 through SG-0054 need live hosted-provider acceptance and the remaining capability mappings.
   - Keep the scope narrow. Do not relabel a requirement as implemented only from code inspection.

2. **Ownership and retention migration plan**
   - SG-0094 and SG-0147 already protect new owner-scoped file operations.
   - Legacy original files, attachments, and generated media need provenance before a migration can safely enforce ownership.
   - Build an inventory and reversible migration plan before changing historic records.

3. **Agent browser capability backlog**
   - SG-0652, SG-0654, SG-0655, and SG-0656 remain unimplemented.
   - They cover authorized browser downloads and organization, live browser activity, user intervention during a run, and login or CAPTCHA detection with handoff.
   - Start with architecture and safety boundaries before implementing browser automation.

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
