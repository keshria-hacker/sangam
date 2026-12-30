# Sangam scripts

Every file in this folder, grouped by job. Run from the repo root.
A script that is not listed here does not belong here — add it to this
index in the same commit (guarded by `tests/test_p51_structure.py`).

## Run and verify the app

| Script | Job |
|---|---|
| `serve_frontend.py` | Static frontend server with gzip/brotli (used by `start.py`) |
| `ci_pytest.py` | Run one file-based slice of the Python suite under CI coverage |
| `run_isolated_tests.py` | Run pytest from a copy of the tree with isolated data |
| `verify_browser_release.py` | The two isolated Chromium release suites |
| `e2e_walkthrough.py` | End-to-end feature walkthrough |
| `quality.sh` / `quality.ps1` | Local quality gate (Linux/macOS / Windows) |
| `select-affected-tests.py` | Change-aware test selection |
| `check_frontend_modules.mjs` | Frontend JS parse + module link check |
| `check_test_anatomy.py` + `test_anatomy_allowlist.json` | Frontend-test anatomy gate and its pinned allowlist |
| `mutation_sample.py` | Sample-based mutation testing pass |
| `security_poc_gate.py` + `security_poc_baseline.json` | PoC-validated security gate (CI) and its reviewed baseline of known findings (debt to shrink; new HIGH still fails) |
| `skill_ci_gate.py` | Per-skill security + eval CI gate |
| `check_skills.py` | Per-skill checks over every skill on disk |
| `check_skill_index.py` | Regenerate / check the checked-in skill index |

## Audit and measure

| Script | Job |
|---|---|
| `audit_duplication.py` | Duplication audit: routes, frontend definitions, config sources |
| `audit_icons.py` | Icon usage against the icon-family contract |
| `design-slop-check.py` + `design-slop-waivers.json` | Deterministic design-slop checker and its waivers |
| `repomix_audit.sh` + `sweep_dead_code.py` | Repomix pack + dead-code sweep over it |
| `review_passes.py` | Named review passes |
| `benchmark_chat_history.py` | Conversation load/search benchmark (in-memory data) |
| `recall_benchmark.py` | Memory recall benchmark |
| `count_docs_numbers.py` | Count the tree numbers `ARCHITECTURE.md` cites |
| `check_reference_inventory.py` | Validate `docs/planning/REFERENCE_INVENTORY.json` |
| `feature_queue.py` | Requirement coverage and the continuation queue |

## Generate checked-in artifacts

| Script | Job |
|---|---|
| `prepare_artwork.py` | Welcome/scene/devotional artwork variants + manifest |
| `subset_fontawesome.py` | Font Awesome subset shipped on first load |
| `convert_poster_fonts.py` | Poster-export TTFs from the vendored woff2 fonts |
| `vendor_frontend_libs.py` + `vendor_manifest.json` | Vendor frontend libraries for offline first load |
| `generate_i18n_meta.mjs` | i18n catalogue metadata |
| `generate_settings_core.mjs` | Settings core module |
| `generate_feature_inventory.py` | Five-state feature inventory |
| `generate_acceptance_coverage.py` | Per-feature acceptance-test coverage map |
| `generate_sbom.py` | Software-composition record / SBOM |

## Operator tools (touch real data — read before running)

| Script | Job |
|---|---|
| `generate_master_key.py` | Print a new Fernet `MASTER_KEY` for `.env` |
| `prune_orphan_chunks.py` | Prune orphan chunks from the Chroma collection |
| `rehearse_provider_keys_rollback.py` | Rehearse the provider-keys migration rollback |
- `audit_settings_defaults.py` — audit settings defaults for drift.
- `build_requirement_registry.py` — build the requirement registry from the planning records.
- `count_feasibility.py` — count feasibility-study outcomes.
- `count_given_recount.py` — recount the given-project entries.
- `preowner_gate_check.py` — run the pre-owner gate checks.
