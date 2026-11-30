# Sangam continuation handoff

Updated 2026-11-30, Asia/Calcutta.

This is the starting document for the next AI agent. It states what is verified, what remains, and how to resume without repeating completed work. Read it before selecting a new implementation batch.

## Current repository state

| Item | Verified state |
| --- | --- |
| Working branch | `integration/full-program` |
| Verified implementation checkpoint | `9974286 docs(sangam): record verified release and working history` |
| Remote branch tip last checked | `origin/integration/full-program` at `56f9e64` |
| Divergence before this handoff update | local branch was 35 commits ahead and 0 behind |
| Working tree at handoff | clean |
| Git policy | Preserve existing work. Do not reset, rebase, force-push, switch branches, or push without explicit user direction. |

Recheck the branch, status, and divergence before editing because the next session may start from a different state.

## User working preference

- When the user says **continue** or **next**, select a concrete unfinished Sangam batch and implement it through verification and a local Git checkpoint.
- Work persistently in related batches. Preserve verified behavior and avoid repeating broad research that the progress log already records.
- Keep durable handoff material current after every verified batch.
- Do not push commits unless the user explicitly asks.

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

## Recent completed batches

| Commit | Completed work | Primary evidence |
| --- | --- | --- |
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

1. **Design ownership and deployment acceptance**
   - The authenticated Design endpoint reads the installation-wide `designs/` directory.
   - Define a migration-compatible owner model for existing design projects.
   - Ensure every preview, download, asset request, and generated project is scoped to its authenticated account.
   - Add two-account API and real-browser coverage.
   - Test a production-style frontend and API origin pair.
   - Separate follow-up work covers CSS `@import`, JavaScript modules, and dynamic asset requests.

2. **Remaining P0 cross-cutting acceptance**
   - SG-0009 and SG-0010 need an audit of remaining editable surfaces and long-running server actions.
   - SG-0033 and SG-0086 need broader assistive-technology and rich-content acceptance beyond current keyboard and zoom evidence.
   - SG-0040 through SG-0054 need live hosted-provider acceptance and the remaining capability mappings.
   - Keep the scope narrow. Do not relabel a requirement as implemented only from code inspection.

3. **Ownership and retention migration plan**
   - SG-0094 and SG-0147 already protect new owner-scoped file operations.
   - Legacy original files, attachments, and generated media need provenance before a migration can safely enforce ownership.
   - Build an inventory and reversible migration plan before changing historic records.

4. **Agent browser capability backlog**
   - SG-0652, SG-0654, SG-0655, and SG-0656 remain unimplemented.
   - They cover authorized browser downloads and organization, live browser activity, user intervention during a run, and login or CAPTCHA detection with handoff.
   - Start with architecture and safety boundaries before implementing browser automation.

5. **Known architecture review**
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

For the full browser gate, use the project’s configured cached WSL Playwright environment and run `scripts/verify_browser_release.py`. Review existing command history in [CODEX_PROGRESS.md](CODEX_PROGRESS.md) when reconstructing that environment.

## Source documents

- [Master prompt](../../integration-program/SANGAM_Codex_Master_Prompt_FULL.md)
- [Requirement index](FEATURE_TRACEABILITY.json)
- [Detailed progress and evidence](CODEX_PROGRESS.md)
- [Implementation roadmap](IMPLEMENTATION_ROADMAP.md)
- [Architecture](../../ARCHITECTURE.md)
- [Reference inventory](REFERENCE_INVENTORY.json)
- [Changelog](../../CHANGELOG.md)
