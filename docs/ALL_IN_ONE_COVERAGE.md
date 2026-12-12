# ALL_IN_ONE_COVERAGE.md — Verified capability map (85 entries)

> **Snapshot note (refreshed 2026-12-12, Phase 9 P9-DOCS):** the 85-row map below was re-verified 2026-12-07 and has not been re-verified since; Phase 3–9 added many capabilities that are not rows here (one Sangam key gateway, QR pairing, calendar/email/automations/budgets, ledgers, plain-language labels). Treat rows as the Dec-7 verified map, not an exhaustive current feature list — current state is `docs/planning/RESUME.md` (729/4/0) and `ARCHITECTURE.md`.

**Date:** 2026-12-07 (re-verified row-by-row against the current tree — stabilisation batch 13, D-STAB13-5; originally 2026-10-26) · **Branch:** `integration/full-program`

**Note on naming:** this map lists Sangam's own capabilities using internal slugs.
Names of external reference projects are deliberately not listed here.

**Method — not blind trust:** every row cites a file or route that was checked to
exist in this tree. "Shipped" means: a Sangam-native implementation of the
capability exists, is reachable, and is covered by a batch test or an older test.
"Native-equivalent" means the user-visible shape is covered by a different
Sangam-native mechanism, a documented catalogue row, or a deliberately smaller
safe subset — the row states what is missing. "Excluded" means deliberately not
built, with the reason in the row. An exclusion is an honest outcome, not a gap
left unaccounted for.

**Counts: shipped 59 · native-equivalent 23 · excluded 3 · total 85 · unaccounted 0.**

**Dec-6 platform surfaces not in this map:** this map's scope is the Oct-2026 reference-derived capability set (85 rows, enforced by `tests/test_coverage_audit_batch6.py`). The Dec-6 platform surfaces — voice VAD/summarize/detect-language/ask, image analyze/edit, connectors, notifications, skills discovery/provenance, compare analysis, structured-output repair, output validation, goals/tasks — are documented in the README Dec-6 section and `ARCHITECTURE.md` §13.2, not by renumbering this map.

**Destinations:** Chat (pinned, never closes) / Home / Work / Create / Knowledge /
Library / Settings, plus independent feature tabs for every tool section
(frontend `js/features/tabs/`), "+" new-tab picker, mount-once state.

**Standing exclusions (apply to every row):** voice cloning, video generation,
unrestricted exploitation, CAPTCHA/WAF bypass, DDoS, RAT, phishing, third-party
targeting, deployment engines, arbitrary code execution, multi-user RBAC.
Single-user, vanilla JS, SQLite, modular monolith throughout.

## Definitive table

| # | Capability | Class | Evidence (file / route) + what is NOT built |
|---|------|-------|----------------------------------------------|
| 1 | adhd-output-check | shipped | `response_quality/adhd.py` (`pre_send_check`, `restate_state`) + chat wiring |
| 2 | slop-detection | shipped | `response_quality/structure.py` (detect-only) + `response_quality/eval.py` checklist; `POST /quality/preview` gains `structure` + `eval` |
| 3 | typed-memory-notes | shipped | Typed memories, rooms/drawers, `memory/observations.py`, `memory/markdown_notes.py`, graph-edge confidence decay; recall adds batch-12 temporal fusion (`memory/retrieval.py::score_memory_candidates` + `temporal_factors`, near-duplicate groups demoted ×0.5) |
| 4 | code-agent-loop | shipped | `code_agent.py` (write/edit/run, SSE, TDD, approval gate) + `agent_runtime/sandbox.py` default context; Docker runtime not ported, container isolation not live-verified |
| 5 | design-systems | shipped | `media_pipeline/design.py` + `POST /design-systems[/{id}/critique\|/transform]`; stock search/staging not ported |
| 6 | team-fanout | shipped | Teams fan-out/fan-in + SSE per-specialist + Stop/Retry + typed `ask`/`gate` nodes + worktree handoff (`worktrees.py`) |
| 7 | science-pack | shipped | Science skill pack + validated frontmatter in registry + verify; 177-skill breadth not curated (content, not code) |
| 8 | classroom | shipped | `learn_routes.py` (`/learn/outline`, `/learn/quiz`, `/learn/grade`) + guarded slide/lesson outline; no slide editor, no video |
| 9 | code-memory | shipped | `research/code_memory.py` (refresh-if-stale, `change_impact`); no watcher daemon (on-demand, single-user) |
| 10 | agent-steering-loop | shipped | `agent_runtime/loop.py` (steering queue, abort at step boundaries, parallel planning, compaction + branch resume) |
| 11 | voice-studio | shipped | `voice/service.py` + `media_pipeline/audio.py`: chunked TTS, audiobook plan, timed dubbing; voice cloning excluded; dub without supplied segments is 422 |
| 12 | model-routing | shipped | `gateway_config.py` + `providers/fallback_chain.py` strategies + session pinning; not a full provider gateway |
| 13 | chat-organisers | native-equivalent | Chat export, palette, `prompt_transform` starter graphs; eval harness now built (`api_routes/eval_routes.py`, `POST /evals/tasks` + approve/run, multi-model eval, Dec 6); multi-user excluded |
| 14 | spec-chain | shipped | `spec_chain.py` (spec/plan/tasks/coverage) + `POST /devqa/spec/constitution/check` + `POST /devqa/spec/mvp-order`; clarify gate built (`CHAIN_STAGES` includes `clarify`, ≤5 questions written back into the spec); checklist artifacts not built |
| 15 | knowledge-graph | shipped | `knowledge_graph.py` + `graph_provenance.py` (provenance labels, memory wings, rooms/drawers) + code-map hubs/surprising links |
| 16 | platform-checks | native-equivalent | `GET /devqa/platform/health-actions` + checks catalogue (read-only, documented-only tweaks); nothing executed server-side |
| 17 | instincts-injection | shipped | `instincts.py` + `prompt_injection.py` wired into `/chat/stream` (warn-only); hook matchers and reviewer library not wired |
| 18 | async-approvals | shipped | `agent_runtime/approval.py` async channel (risky call waits in tray; run continues with independent calls) |
| 19 | diagram-ir | shipped | `diagram_ir.py` typed IR family (architecture, erd, sequence, workflow, timeline) with validation + diagnostics (batch-12: `unpinned-measured` parity, `self-loop`, duplicate ids, typed-id format, `bad-evidence-ref`, measured overlap + suggested move, `clipped`, `low-contrast`); other renderers not ported |
| 20 | local-analytics | shipped | Opt-in analytics (`/analytics/*`, Arena leaderboard) + declared event taxonomy + funnels; no second tracker |
| 21 | teams-hive | shipped | Fan-out/fan-in + hive mode (inbox-drain, critical-only escalation, single-committer path); third-party assets not reused |
| 22 | image-styles | shipped | `image_gen/styles.py` (20 original styles), performance presets as engine-parameter bundles, deterministic wildcard+style expansion, PNG masks; AI upscale stays labelled local resize |
| 23 | media-stages | shipped | `media_pipeline/stages.py` (stages, checkpoints, revision caps, honest `known:false` cost) + SRT/VTT/ASS + storyboard prompts; video output excluded |
| 24 | human-input-nodes | shipped | Workflow `human_input` node (pause + exactly-once resume) + variable-pool validation + starter graphs |
| 25 | crawl-helpers | shipped | `crawl_job.py` helpers (frontier ordering, scoring, filter chain, chunking, link graph) threaded into the live crawl job: `knowledge_routes.py` imports `run_crawl`, which calls `score_url`, `url_allowed_by_filters`, `parse_links`, `robots_allowed` |
| 26 | node-catalogue | native-equivalent | Typed catalogue over the engine's closed node set; fan-out and sub-flow documented; no new executable nodes invented |
| 27 | browser-agent-gates | native-equivalent | Two separately gated modes with allowlist + per-mode approval + isolated profile; structured extract (SG-0651), review step (`browser_agent.store_browser_review`), pause/resume (SG-0655) built Dec 5–6; DOM-snapshot action and judge verification not built |
| 28 | design-critique | shipped | Measured critique (computed WCAG contrast, hairline, tiny type, hard-offset shadows, overflow risk) + bolder/quieter/distill token transforms; raster metrics not ported |
| 29 | skill-eval-gates | shipped | Declared `scripts.json` manifest + blind A/B publish gate + original `design-taste` skill |
| 30 | security-workflow | shipped | Scope-file hard check, finding fingerprinting + dedup, CVSS guard, guided phases; WAF bypass excluded |
| 31 | notebook-timeline | shipped | `GET /notebooks/{id}/timeline` + notebook-scoped deep-research; multi-speaker podcast not built |
| 32 | model-fit | shipped | `model_fit.py`: weighted scores, bandwidth roofline estimate, measured-benchmark override, honest "not fit" labelling; rubric routing matrix not built |
| 33 | markdown-notes | shipped | `memory/markdown_notes.py` (dated typed notes, browsable directory, normalize merge) |
| 34 | debate-mode | native-equivalent | Position ledger, scenario branches, closing report + endpoints; thousand-agent simulation not built |
| 35 | memory-ops | shipped | `memory/ops.py` ADD/UPDATE/DELETE/NONE op loop (preview never writes; apply needs confirm + known ids) |
| 36 | diagram-verifier | shipped | `diagram_ir.verify_layout` + `POST /diagrams/verify` (grid, accent, measured overlap + suggested move, `clipped` vs canvas, `low-contrast` WCAG ≥ 3.0; optional `canvas` + `background` params, batch 12) + `POST /diagrams/export` |
| 37 | pattern-catalogue | shipped | `research/catalogue.py` as data: named LLM patterns mapped to Sangam operations; nothing auto-installs |
| 38 | review-schema | shipped | `teams/review_schema.py` severity-tier schema (blocker/suggestion/nit) + roster validation |
| 39 | symbol-search | shipped | `code_graph_queries.py` BM25 + IDF + test de-rank + extends edges; concept layer not built |
| 40 | quality-checklists | native-equivalent | `/quality/check` findings + code-graph orphans + layering check; not separate engines |
| 41 | ranked-findings | shipped | Ranked must-fix report contract in `/quality/check` + original `smallest-change-review` skill |
| 42 | council-mode | shipped | `council_mode.py` panel selection, seat locking, restate gate, Chairman synthesis, enforcement re-prompts; duo/triad modes (batch 12: duo tie broken only by a pre-locked domain seat, triad "Strongest argument per option") |
| 43 | sandbox-preflight | native-equivalent | Failing-closed pre-flight gates + documented VM profiles; VM launch, hypervisor claims, OS images excluded |
| 44 | runs-mirror | shipped | Research jobs mirrored into Runs; no task-board shape |
| 45 | observation-ledger | shipped | Claim + verbatim quote evidence + proof count + refinement history + expiry; standing pages not built |
| 46 | eval-proposer | shipped | `agent_runtime/orchestration.py` `propose_from_eval`: propose (never silently apply) with eval delta evidence |
| 47 | skill-recommend | shipped | `skills/recommend.py` stack detection + importer + SHA-256 lockfile verify; no new installer |
| 48 | writing-lint-rules | shipped | Deterministic lint rules wired into `writing_lint.lint_text` + `/quality/lint` (suggest, never rewrite) |
| 49 | test-tags | native-equivalent | Tags + suite report verdict + JS rules as findings; agent-explore mode and self-healing locators not built |
| 50 | cassette-tests | shipped | `POST /devqa/qa/cassette-to-test` (review-only) + `POST /devqa/qa/replay-diff`; credential-bearing cassettes rejected; live recording not built |
| 51 | contract-shape-tests | native-equivalent | Drift test (`tests/test_docs_routes_drift.py`) covers route presence, not per-route response schemas; runtime output validation exists (`POST /api/output/validate`, Dec 6) but no per-route response-schema drift test |
| 52 | runtime-driver | shipped | `agent_runtime/drivers.py` `RuntimeDriver` protocol + local command driver; API exposes detection only |
| 53 | approvals-tray | shipped | Persistent "Needs you" tray (frontend `agents/hub.js`) fed by the async approval channel |
| 54 | code-evidence | shipped | Code-graph answers carry evidence blocks (sources file:line, dropped counts, freshness pointer) |
| 55 | service-health | native-equivalent | Registered URLs, live probes with `trust_env=False`, uptime history; not a deployment platform |
| 56 | task-graph | shipped | Subagent-per-task TaskGraph (blocking edges, ready frontier, review gates) + four-stop-rule; evals require failing baseline |
| 57 | skill-description-budgets | shipped | Description word-budget check + trigger-accuracy evals in publish path |
| 58 | ticket-graph | shipped | Same TaskGraph engine for ticket flows + skill-to-skill invocation rule |
| 59 | runtime-driver-dup | native-equivalent | Same portable mechanism (drivers.py) from a separate reference; desktop shell not applicable to a web app |
| 60 | tool-probing | native-equivalent | Availability probing + wholesale rejection of excluded categories; install lifecycle not built |
| 61 | sandbox-sessions | native-equivalent | Gates + computed coverage ledger; reusable labelled sessions with caps not built |
| 62 | staged-workflows | native-equivalent | Covered by orchestration flows + skill system; no plugin-host-specific hooks (not applicable) |
| 63 | agent-fleet-hosting | excluded | Undetectable agent-fleet hosting conflicts with Sangam's guardrails; different product |
| 64 | deep-research | shipped | `research/deep_research.py` state machine (plan/breadth/depth/curate/compress) + cited report writer that 422s on uncited claims |
| 65 | bootstrap-command | shipped | `skills/bootstrap.py` command skills (approval-gated, argv-only, 4000-char cap, banned-pattern scan) |
| 66 | coding-guidelines | shipped | Original-wording coding-guidelines skill in the engineering pack, auto-fired for code runs |
| 67 | workspace-packs | shipped | `research/pack.py` + `POST /knowledge/packs` (workspace-gated, credential filtering, chunk splits) |
| 68 | mcp-catalogue | shipped | Curated MCP server catalogue entries (data only): flags, install route, risk, equivalent; nothing executes |
| 69 | turn-contract | shipped | Frozen `TurnContract` with no-substitution rule + slow-tool promotion rule in `agent_runtime/loop.py` |
| 70 | natural-rewrite | shipped | `POST /quality/humanize` + per-message button (readability only); detection-evasion guarantees excluded |
| 71 | code-map-staleness | native-equivalent | Stale/rebuilt flag on refresh; embedding search + job-specific modes not built |
| 72 | evidence-rule | native-equivalent | "No evidence, no claim" adopted for research reports; no recon/exploit pipeline imported |
| 73 | autonomous-pentests | excluded | Autonomous exploitation excluded by standing guardrail; engagement shape + checklists only, per-run approved |
| 74 | scene-planner | native-equivalent | Scene-plan validation + still prompts (`POST /media/storyboard`); video renderer excluded |
| 75 | model-catalogue-ref | native-equivalent | Catalogue reference row; provider/engine registries are the real catalogue |
| 76 | source-graph | shipped | `GET /research/jobs/{id}/source-graph` over the job's own sources only; no enrichers or third-party targeting |
| 77 | skill-drafts | shipped | `skills/reverse.py` + `POST /skills/propose-from-transcript` + drafts saved outside the skills root (never auto-loaded) |
| 78 | safety-ablation | excluded | Model-safety removal tooling — excluded entirely; no endpoint, no flag |
| 79 | media-graph | shipped | `media_pipeline/graph.py` typed node graph executed only via wired handler callables; unknown-node code execution rejected |
| 80 | chat-organisers-v2 | native-equivalent | Prompt templates, folders, shareable presets (`/devqa/chat/*`); multi-user shapes excluded |
| 81 | chat-shares | native-equivalent | Same generic shapes; accounts/SSO/code environments excluded |
| 82 | answering-engine-ref | native-equivalent | Search/research shape already covered by websearch + research jobs; catalogue row only |
| 83 | webhook-inbox | native-equivalent | `/devqa/platform/notifications/*` with required webhook secret; no external push, no websocket |
| 84 | decision-shape-ref | native-equivalent | Decision shape (options + probabilities + abstain) documented as future pattern; no weights run |
| 85 | image-overlay | shipped | `media_pipeline/overlay.py` + `POST /media/overlay`: validated annotations, standalone SVG render, source untouched |

## Corrections log (audit trail)

1. **spec wizard retired** — the retired spec wizard module is absent; the chain is
   `spec_chain.py` + the devqa constitution/mvp-order routes. Enforced by test.
2. **override note** — the async-approvals shape (row 18) supersedes an earlier
   "reference only" classification of that mechanism.
3. **runtime drivers + staged workflows (rows 59/62)** — reclassified
   *native-equivalent* (not excluded) after source reads confirmed their portable
   mechanisms are already in this tree.
4. **catalogue reference notes** — rows 75/82/84 are real, searchable catalogue rows
   (`kind=reference_note`), verified by `tests/test_coverage_audit_batch6.py`.
5. **Dec-7 re-verification (stabilisation batch 13, D-STAB13-5)** — every row
   re-checked against the current tree: row 25 flips native-equivalent →
   shipped (live crawl job uses the helpers), counts 58/24/3 → 59/23/3;
   rows 2/3/13/14/19/27/36/42/51 evidence refreshed (paths corrected,
   Dec-6/7 batch additions recorded); row 27's "DOM-snapshot + judge not
   built" and row 51's "no per-route schema drift test" re-verified still
   true by grep. The 85-row scope is kept; Dec-6 platform surfaces are
   documented in README + ARCHITECTURE §13.2 instead.
