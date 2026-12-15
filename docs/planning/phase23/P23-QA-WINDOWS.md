# P23-QA-WINDOWS — Windows laptop QA defect fixes (2026-12-15)

Branch `phase23/qa`, base `39b4a726`, worker batch; coordinator merges.
Source: `QA_DEFECTS_2026-12-15.md` from Abhishek's Windows laptop
(tested on the pushed Phase 22 copy; parent verified claims at HEAD).
Windows is a supported OS. Counts 729/4/0 unchanged; language held;
flagged untouched; no push/packaging/white-box; text-only.
All tests via the isolated runner; the QA-01 probe uses sentinel paths
only and never touches a real live DB.

## Per-defect verdict / fix / evidence

### QA-01 CRITICAL — direct pytest bound the live DB. FIXED.
Reproduced safely: importing `backend.config` with no `DATABASE_URL`
in env binds `sqlite+aiosqlite:///.../mainfiles/history/sangam.db`
(settings snapshot at import; `tests/conftest.py` only set the env in
the `app` fixture, after module-level imports). Fix: identical
early-env block at the top of BOTH `conftest.py` (root, first when
pytest runs from repo root) and `tests/conftest.py` (first when run
from inside `tests/`), before any backend import:
`DATABASE_URL=sqlite+aiosqlite://` forced (shell/.env live value can
never reach the snapshot), `APP_DEBUG=false`, MASTER_KEY setdefault
(the P4-B1 pattern, now in both). Session guard
(`pytest_sessionstart` + `_qa_assert_isolated`) fails the whole run
before collection if the settings URL, an already-bound engine URL,
the flag-overrides path, or the Chroma path points at live state.
Evidence: `test_p23_qa_windows.py` module-level config import asserts
non-live; guard fires on sentinel live URL (POSIX + backslash
spellings) and sentinel in-mainfiles paths, sentinel file never
created; end-to-end subprocess direct-pytest with live
`DATABASE_URL`+provider key in env passes isolated, sentinel absent.

Sibling audit (import-time / call-time live-state bindings):
- `feature_flags.OVERRIDES_PATH` → QA-06 below.
- `rag.CHROMA_DB_DIR` snapshots `CHROMA_DB_PATH`/`TEST_MODE` at
  import, else `mainfiles/.chromadb` → conftest pre-sets
  `CHROMA_DB_PATH` to a per-session temp dir; guard refuses in-mainfiles.
- Hook queue / phone tokens / memory notes / learnings / artifact
  reproduce+render stores: env overrides exist, defaults under
  `mainfiles/history|workspace` → pre-set to temp dir in conftest.
- Provider keys, `REDIS_URL`, `MCP_SERVERS_JSON`, `GITHUB_TOKEN`:
  settings reads repo `.env`, so direct pytest snapshotted live
  secrets → blanked in conftest (tests set fakes explicitly).
- Recorded, not redirected: `WORKSPACE_ROOT`/`UPLOAD_DIR`/
  `LOCAL_MODELS_DIR` defaults under `mainfiles/` (workspace root is
  the source tree tests legitimately read; redirecting breaks the
  suite's contract), and call-time-only state files with no env
  override (`gateway.json`, `setup_presets.json`,
  `extensions_state.json`, `instincts.json`, LAN cert dir, skill pack
  state) — their tests monkeypatch the path; nothing binds them at
  import. `TEST_MODE` deliberately not forced globally (378 files set
  it themselves; ratelimit snapshot semantics unchanged).

### QA-06 HIGH — live feature-flag overrides leaked into tests. FIXED.
`OVERRIDES_PATH` sat next to the code with no redirect; a live
`{"analytics": true}` changed test behaviour. Fix:
`SANGAM_FEATURE_FLAGS_PATH` env override in `feature_flags.py`
(product default unchanged when unset), conftest pre-sets it to the
temp state dir before app import, session guard + probe test assert
the path is not inside `mainfiles/` during tests. (.gitignore cover
was already done, per brief.)

### QA-02 — `import resource` killed Windows collection. FIXED.
Guarded try/except in `test_performance_cluster.py`; `_rss_kib()`
falls back to Windows peak working set via psapi (ctypes, KiB),
else 0 (delta assert vacuous, profile timing still checked).
Static pin: no other test imports `resource`.

### QA-03 — `read_text()` without encoding (cp1252 trap). FIXED.
Verified: `index.html` fails cp1252 decode outright; `style.css`
decodes as mojibake. AST sweep added `encoding="utf-8"` to every
`read_text`/`write_text` call lacking it: 414 calls in 101 test
files (incl. the three named files) and the backend reads in
`gateway_config.py`/`instincts.py` (plus `feature_flags.py` by
hand); scripts were already clean by AST (grep hits were
multi-line calls). Remaining grep `read_text()` hits: 2, both inside
string fixtures of generated code
(`test_p4_e3_test_gate.py`, `test_p3_12_spec_workflow.py`) —
justified, AST guard does not false-positive on them. Static guard
test pins the sweep over `tests/`, `scripts/`, `mainfiles/backend/`.
Note: `open()` without encoding was out of the named scope and is
not swept; the guard covers the `*_text` class that bit.

### QA-04 — `mp.get_context("fork")` has no Windows equivalent. FIXED.
Workers were already module-level, so both cross-process tests now
use `spawn` (Windows default) on every platform — behaviour proven
here under spawn (in the 29-passed neighbour run); ready/join
timeouts raised 10s→30s for spawn startup on a laptop. Static pin:
no `get_context("fork")` in tests.

### QA-05 — `relative_to` vs forward-slash allowlist. FIXED.
`test_p1_security_enforcement.py` now `.as_posix()`; swept all
sibling stringified `relative_to` in tests (stab8, smoke handlers,
p11 perf, opt8, legacy quarantine snapshot keys, fin5, design
tokens, closeout) — most were empty-list/message-only, now uniform.
Static pin: every `relative_to(...)` in tests is followed by
`.as_posix()`.

### QA-08 — isolated runner died in a non-git copy. FIXED.
Reproduced: `git ls-files` CalledProcessError 128 in a scratch
non-git tree. Fix: filesystem-walk fallback when git is missing or
not a repository, with the git route's exclusions (.venv/venv/any
`pyvenv.cfg` dir, caches, `test-results`, node_modules) plus live
state that must never enter a snapshot (`mainfiles/history`,
`uploads`, `models`, `.chromadb`, LAN certs, `.env*`,
`feature_flags.json`/`gateway.json`/`extensions_state.json`/
`setup_presets.json`/`instincts.json`, `*.db/*.sqlite*`). Git's
"not a repository" stderr suppressed; runner prints its own notice.
Evidence: unit test on a simulated downloaded copy (only source
files copied) + end-to-end non-git scratch run exit 0. Downloaded
copy now tests safely — and QA-01's conftest guard protects even a
direct pytest there.

### QA-07 — slop gate waivers. TRUE CAUSE FOUND (not CRLF); FIXED.
Waivers NOT deleted. CRLF hypothesis disproved: checker on a
CRLF-converted frontend tree (154 files) gives 0 FAIL / 1 WARN,
identical to LF (`splitlines` + substring evidence). True cause:
waiver `file` values are forward-slash, `Finding.file` was
`str(path)` — backslash-separated on Windows — so
`f.file.endswith(w.file)` never matched: every waiver stale, every
waived finding unwaived. Proven by simulation (kept=1, stale=1).
Fix: findings carry `path.as_posix()`, and `apply_waivers`
normalises separators on both sides. Gate here still 0 FAIL / 1
WARN; probe tests pin the Windows-path match and CRLF cleanliness.

### OBS-01 — `/api/code-graph/review` ~18 s. FIXED (quadratic).
Measured here: cold graph build 10.2–10.8 s (already
threadpool/background), fingerprint probe 0.15 s, but warm
`review_graph` 19.3–20.0 s — orphan check rescanned all 27,994
edges per symbol (7,420 symbols ≈ 208M iterations). Fix: collect
calls/extends endpoints in the existing single edge pass; orphan =
symbol not in that set. Identical findings (1,264 before/after on
the real graph; synthetic-graph orphan set exact). Warm review now
0.010–0.013 s. Honest remaining budget: first-ever (cold) review
still waits on the ~10 s graph build on this VM (background-served
when a stale graph exists); the route also re-probes fingerprints
(0.15 s) after the freshness check — kept, it is the drift report.

## Evidence summary
- New `tests/test_p23_qa_windows.py`: 12 tests (QA-01/06 probe +
  guard + end-to-end direct pytest, conftest-order pin, encoding
  sweep, resource/fork pin, as_posix pin, runner fallback, slop
  Windows/CRLF, review-graph correctness+speed).
- Isolated runner: probe+feature_flags+security 29 passed;
  palette/draft/accessibility/slop/graph-teaching/performance
  cluster 88 passed; stab10/polish/p9/stab8/closeout/fin5/opt8/
  smoke/p11/design-tokens 96 passed; chroma-guard/setup-presets/
  p4-b1/saved-themes/extensions/providers 171 passed.
- Slop gate 0 FAIL / 1 WARN; `ruff check tests/ conftest.py` +
  touched backend files clean (scripts keep their 7 pre-existing
  ruff findings, count unchanged); no JS touched, first-load
  untouched.

## Leftovers / honest notes
- Windows itself not available here: QA-02/04/05/07 fixes are
  proven by simulation/static pins + spawn-on-Linux; a re-run on
  Abhishek's laptop is the real confirmation.
- `open()`-without-encoding and call-time state files without env
  overrides recorded above, not swept/redirected.
- Cold code-graph build (~10 s here) unchanged; only the quadratic
  review is fixed.
