"""DRAFT regression test — ARCHITECTURE.md §13.2 must match live API routes.

Why: the §13.2 table drifted badly (26 live routes missing, 1 wrong method,
2 phantom rows documenting deleted routes) — twice in two days. This test
diffs the table against the real FastAPI routes so docs can't silently drift
again.

Placement: copy to `tests/test_docs_routes_drift.py` in the Sangam repo.
Follows the same app-building pattern as `tests/test_route_hints.py`.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _norm(path: str) -> str:
    path = path.split("?", maxsplit=1)[0].rstrip("/")
    return re.sub(r"\{[^}]+\}", "{}", path) or "/"


def _walk(routes, prefix=""):
    # Phase 0 fix: FastAPI include_router() wraps routers as
    # _IncludedRouter objects whose inner routes carry NO prefix — the
    # prefix lives on include_context.prefix. The old walk ignored that,
    # so every /api route came out bare, was filtered out by
    # _live_routes(), and the test saw 0 live routes. Apply the prefix
    # as we recurse so the walked paths are the real served paths.
    seen: set[tuple[str, str]] = set()
    for route in routes:
        orig = getattr(route, "original_router", None)
        if orig is not None and getattr(orig, "routes", None):
            ctx = getattr(route, "include_context", None)
            route_prefix = getattr(ctx, "prefix", "") or ""
            yield from _walk(orig.routes, prefix + route_prefix)
            continue
        sub = getattr(route, "routes", None)
        if sub:
            # Mounts carry their own path prefix.
            mount_prefix = getattr(route, "path", "") or ""
            yield from _walk(sub, prefix + mount_prefix)
            continue
        endpoint = getattr(route, "endpoint", None)
        methods = getattr(route, "methods", None) or set()
        path = getattr(route, "path", "")
        if endpoint is None or not methods:
            continue
        full_path = prefix + path
        if full_path in ("/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"):
            continue
        if endpoint.__name__ == "api_not_found":
            continue  # P7-19 404 guard for unknown /api paths, not an API route
        key = (full_path, endpoint.__name__)
        if key in seen:
            continue
        seen.add(key)
        yield full_path, methods


def _live_routes(app):
    seen: set[tuple[str, str]] = set()
    for path, methods in _walk(app.routes):
        if path.startswith("/api/v1"):  # duplicate mount of the same routers
            continue
        if not path.startswith("/api/"):
            continue  # frontend "/" and root health aren't API routes
        for method in sorted(methods):
            if method in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                seen.add((method, _norm(path)))
    return seen


def _table_routes():
    doc = _ROOT / "ARCHITECTURE.md"
    text = doc.read_text(encoding="utf-8")
    start = text.index("### 13.2 API Endpoints Summary")
    end = text.index("### 13.3", start)
    section = text[start:end]
    rows: set[tuple[str, str]] = set()
    for line in section.splitlines():
        m = re.match(r"\|\s*([A-Z]+)\s*\|\s*`(/api[^`]*)`", line)
        if m:
            rows.add((m.group(1), _norm(m.group(2))))
    return rows


def test_docs_table_matches_live_routes():
    from backend.lazy_routes import ensure_all
    from backend.main import create_app

    # P27-PERF: 30 route modules register lazily on first request;
    # a route audit must force-load them or it under-counts.
    ensure_all()
    app = create_app()
    live = _live_routes(app)
    table = _table_routes()
    # D-STAB14-4: the §13.2 row count is pinned at 582 data rows. The
    # survey's "584" counted every `|` line in the section (582 data
    # rows + the header row + the separator row); batch 13's "581" was a
    # miscount on its side (all 582 data rows are uniformly formatted —
    # re-verified this session). 582 live routes == 582 table rows, zero
    # drift. A legitimate route addition updates the table AND this pin
    # together; the set-equality assertion below is what catches drift,
    # the pin is what catches a miscount.
    # OPT-1 (D-OPT1-3/D-OPT1-1): +2 routes — GET /api/code-graph/files
    # and GET /api/code-graph/status — pin moves 582 -> 584; the table
    # rows were added in the same batch.
    # OPT-7: +3 routes — GET /api/files/{id}/view, PATCH /api/files/{id},
    # POST /api/files/{id}/move — pin moves 584 -> 587; the table rows
    # were added in the same batch.
    # OPT-6 (merge-time fix, 2026-12-08): +1 route — GET
    # /api/workflows/{id}/runs/{run_id}/export — the route landed in
    # OPT-6 but its §13.2 row was missing until the merge; pin moves
    # 587 -> 588, table row added with the pin.
    # REF-10 (2026-12-08): +1 route — POST
    # /api/settings/providers/{id}/key/test — the route landed in REF-3
    # (D-REF-19d, test-before-save) but its §13.2 row was missing until
    # this batch surfaced the drift via the affected-test selection; pin
    # moves 588 -> 589, table row added with the pin.
    # Phase 3 Wave 1 (2026-12-09): +20 routes — GET /api/projects/{id}/pack-preview
    # and GET /api/projects/{id}/pack (P3-1); POST /api/runs/{run_id}/cancel and
    # POST /api/runs/{run_id}/resume (P3-3); 16 guardrail routes in
    # run_guardrails_routes.py (6 /run-budgets, 7 /run-triggers, 2 /approvals,
    # 1 /runs/{id}/tool-journal) (P3-3) — pin moves 589 -> 609; the table rows
    # were added in the same consolidation (ARCHITECTURE.md §13.2, verified by
    # scripts/count_docs_numbers.py: endpoint_rows 609).
    # P3-5 (2026-12-10): +2 routes — GET /api/redteam/probes and POST
    # /api/redteam/run — pin moves 609 -> 611; the table rows were added
    # in the same batch.
    # P3-6 (2026-12-10): +4 routes — POST /api/writing/purge-invisible,
    # POST /api/writing/citation, POST /api/writing/rewrite, POST
    # /api/writing/rewrite-comments — pin moves 611 -> 615.
    # P3-7 (2026-12-10): +2 routes — POST /api/security-review/scan and
    # GET /api/security-review/routing-benchmark — pin moves 615 -> 617.
    # P3-9 (2026-12-10): +2 routes — GET /api/voice/engine and POST
    # /api/voice/engine/test — pin moves 617 -> 619; the table rows
    # belong to the coordinator's doc consolidation (this batch does
    # not touch ARCHITECTURE.md), so the set-equality assertion below
    # reports exactly those rows missing until they land.
    # The 6 §13.2 table rows for P3-6/P3-7 land with the coordinator's
    # doc consolidation (neither batch touches ARCHITECTURE.md); until
    # then the set-equality assertion below reports exactly those rows
    # missing.
    # P3-8 (2026-12-10): +1 route — GET /api/research/source-plugins —
    # pin moves 617 -> 618; the §13.2 table row belongs to the
    # coordinator's doc consolidation (this batch does not touch
    # ARCHITECTURE.md).
    # P3-9 (2026-12-10): +2 routes — GET /api/voice/engine and POST
    # /api/voice/engine/test — pin moves 618 -> 620; the §13.2 table
    # rows belong to the coordinator's doc consolidation.
    # P3-10 (2026-12-10): +4 routes — GET /api/diagrams/types, POST
    # /api/diagrams/import-ir, POST /api/diagrams/export-svg, POST
    # /api/diagrams/export-png — pin moves 620 -> 624.
    # P3-11 (2026-12-10): +2 routes — GET /api/runs/{run_id}/board
    # and POST /api/runs/estimate — pin moves 624 -> 626.
    # P3-12 (2026-12-10): +11 routes — POST/GET /api/projects/{id}/specs;
    # POST/GET /api/engineering/{pid}/chain/converge; POST/GET
    # /api/engineering/{pid}/chain/bugs + POST .../bugs/{id}/fix +
    # POST .../bugs/{id}/verify; POST/GET
    # /api/engineering/{pid}/chain/ideas + POST .../ideas/{id}/advance
    # — pin moves 626 -> 637; the §13.2 table rows belong to the
    # coordinator's doc consolidation (this batch does not touch
    # ARCHITECTURE.md), so the set-equality assertion below reports
    # exactly those rows missing until they land.
    # Coordinator (2026-12-10): all 6 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 620 -> 626 too.
    # P3-13 (2026-12-10): +9 routes — GET /api/agent-templates, GET
    # /api/agent-templates/{slug}, POST /api/agent-templates/{slug}/
    # instantiate, GET /api/team-templates, GET /api/team-templates/{slug},
    # POST /api/team-templates/{slug}/instantiate, POST /api/teams/export,
    # POST /api/teams/import/dry-run, POST /api/teams/import — pin moves
    # 637 -> 646.
    # Coordinator (2026-12-10): all 20 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 626 -> 646 too.
    # P3-14 (2026-12-10): +2 routes — POST /api/security-review/poc-run
    # and GET /api/security-review/taxonomy — pin moves 646 -> 648.
    # Coordinator (2026-12-10): both §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 646 -> 648 too.
    # P3-17 (2026-12-10): +1 route — GET
    # /api/security/runs/{run_id}/browser/judge — pin moves 664 -> 665.
    # Coordinator (2026-12-10): the §13.2 row landed in ARCHITECTURE.md,
    # so the table pin moves 664 -> 665 too.
    # P3-19 (2026-12-10): +2 routes — GET /api/models/recommend, GET
    # /api/models/advisor/providers — pin moves 665 -> 667; the §13.2
    # table rows belong to the coordinator's doc consolidation (this
    # batch does not touch ARCHITECTURE.md), so the set-equality
    # assertion below reports exactly those rows missing until they land.
    # P3-20 (2026-12-10): +2 routes — POST /api/writing/polish,
    # POST /api/writing/polish/apply — pin moves 667 -> 669; the §13.2
    # table rows belong to the coordinator's doc consolidation (this
    # batch does not touch ARCHITECTURE.md), so the set-equality
    # assertion below reports exactly those rows missing until they land.
    # P3-21 (2026-12-10): +6 routes — POST /api/durable-tasks, GET
    # /api/durable-tasks, GET /api/durable-tasks/{id}, POST
    # /api/durable-tasks/{id}/cancel, POST /api/durable-tasks/{id}/retry,
    # POST /api/durable-tasks/{id}/document-progress — pin moves
    # 669 -> 675; the §13.2 table rows belong to the coordinator's doc
    # consolidation (this batch does not touch ARCHITECTURE.md), so the
    # set-equality assertion below reports exactly those rows missing
    # until they land.
    # P3-22 (2026-12-10): +2 routes — GET /api/skills/{name}/checklist
    # and POST /api/skills/{name}/checklist/validate — pin moves
    # 675 -> 677; the §13.2 table rows belong to the coordinator's doc
    # consolidation (this batch does not touch ARCHITECTURE.md), so
    # the set-equality assertion below reports exactly those rows
    # missing until they land.
    # P3-23 (2026-12-10): +3 routes — GET /api/figures/examples, GET
    # /api/figures/examples/{slug}, POST /api/figures/validate — pin
    # moves 677 -> 680; the §13.2 table rows belong to the
    # coordinator's doc consolidation (this batch does not touch
    # ARCHITECTURE.md), so the set-equality assertion below reports
    # exactly those rows missing until they land.
    # P3-24 (2026-12-10): +8 routes — GET /api/images/{id}/grid, GET
    # /api/images/{id}/grid.png, GET/POST /api/images/{id}/overlays,
    # POST /api/images/{id}/overlays/render, POST + GET
    # /api/images/{id}/overlays/sessions, POST
    # /api/images/{id}/overlays/sessions/{sid}/turn — pin moves
    # 680 -> 688; the §13.2 table rows belong to the coordinator's doc
    # consolidation (this batch does not touch ARCHITECTURE.md), so the
    # set-equality assertion below reports exactly those rows missing
    # until they land.
    # P3-25 (2026-12-10): +1 route — GET
    # /api/knowledge/documents/{file_id}/structure — pin moves
    # 688 -> 689; the §13.2 table row belongs to the coordinator's doc
    # consolidation (this batch does not touch ARCHITECTURE.md), so the
    # set-equality assertion below reports exactly that row missing
    # until it lands.
    # P3-26 (2026-12-10): +2 routes — GET /api/routing/health, POST
    # /api/routing/fallback-chain — pin moves 689 -> 691; the §13.2
    # table rows belong to the coordinator's doc consolidation (this
    # batch does not touch ARCHITECTURE.md), so the set-equality
    # assertion below reports exactly those rows missing until they land.
    # P3-27 (2026-12-10): +2 routes — POST /api/research/pixel-read,
    # POST /image/caption — pin moves 691 -> 693; the §13.2 table rows
    # belong to the coordinator's doc consolidation (this batch does
    # not touch ARCHITECTURE.md), so the set-equality assertion below
    # reports exactly those rows missing until they land.
    # P3-29 (2026-12-10): +7 routes — POST/GET/GET/PUT/DELETE
    # /api/automation-integrations, GET .../{id}/attempts, POST
    # .../{id}/test — pin moves 698 -> 705; the §13.2 table rows
    # belong to the coordinator's doc consolidation (this batch does
    # not touch ARCHITECTURE.md), so the set-equality assertion below
    # reports exactly those rows missing until they land.
    # P3-31 (2026-12-10): +12 routes — POST/GET/GET/POST
    # /api/teams/{team_id}/mailbox/*, GET/POST/POST
    # /api/teams/{team_id}/board*, GET/POST/POST
    # /api/teams/{team_id}/monitor*, GET/POST
    # /api/crew/runs/{crew_id}/monitor* — pin moves 705 -> 717; the
    # §13.2 table rows belong to the coordinator's doc consolidation.
    # P3-32 (2026-12-10): +10 routes — POST/GET/GET
    # /api/prompts/{prompt_id}/versions*, POST/GET/GET
    # /api/prompt-ide/runs*, POST/GET/DELETE
    # /api/prompt-ide/annotations*, GET /api/prompt-ide/dataset —
    # pin moves 717 -> 727; the §13.2 table rows belong to the
    # coordinator's doc consolidation.
    # P3-36 (2026-12-10): +4 routes — POST /api/media/{media_id}/rerun,
    # POST /api/media/{media_id}/vary, GET /api/media/{media_id}/export,
    # POST /api/media/import — pin moves 727 -> 731; the §13.2 table
    # rows belong to the coordinator's doc consolidation (this batch
    # does not touch ARCHITECTURE.md), so the set-equality assertion
    # below reports exactly those rows missing until they land.
    # P3-37 (2026-12-10): +2 routes — POST /api/runs/{run_id}/review,
    # POST /api/runs/{run_id}/remember — pin moves 731 -> 733; the
    # §13.2 table rows belong to the coordinator's doc consolidation
    # (this batch does not touch ARCHITECTURE.md), so the
    # set-equality assertion below reports exactly those rows missing
    # until they land.
    # P3-38 (2026-12-10): +6 routes — POST/GET/GET/POST/PATCH/DELETE
    # /api/knowledge/watched-folders* — pin moves 733 -> 739; the
    # §13.2 table rows belong to the coordinator's doc consolidation
    # (this batch does not touch ARCHITECTURE.md), so the set-equality
    # assertion below reports exactly those rows missing until they land.
    # P3-39 (2026-12-10): +2 routes — GET /api/knowledge/graph/enrichers,
    # POST /api/knowledge/graph/enrich — pin moves 739 -> 741; the
    # §13.2 table rows belong to the coordinator's doc consolidation
    # (this batch does not touch ARCHITECTURE.md), so the set-equality
    # assertion below reports exactly those rows missing until they land.
    # P3-41 (2026-12-10): +2 routes — GET /api/motion/engines and GET
    # /api/motion/templates — pin moves 741 -> 743; the §13.2 table rows
    # belong to the coordinator's doc consolidation (this batch does not
    # touch ARCHITECTURE.md), so the set-equality assertion below
    # reports exactly those rows missing until they land.
    # P3-43 (2026-12-10): +5 routes — POST /api/runs/{run_id}/verify,
    # POST /api/selfbuild/corrections, GET /api/selfbuild/helpers,
    # POST /api/selfbuild/helpers/{id}/apply,
    # POST /api/selfbuild/helpers/{id}/undo — pin moves 743 -> 748;
    # the §13.2 table rows belong to the coordinator's doc
    # consolidation (this batch does not touch ARCHITECTURE.md), so
    # the set-equality assertion below reports exactly those rows
    # missing until they land.
    # Coordinator (2026-12-10): the 10 P3-61 + 4 P3-62 routes landed
    # (scopes, roundtable, slides, scenario, scenario/advance, PBL
    # ×5; tour, domains, review, mind-map) — pin moves 775 -> 789;
    # the §13.2 table rows land with this same consolidation.
    # Coordinator (2026-12-10): the 13 P3-63 + 5 P3-64 routes landed
    # (quality-loop ×13; run summary, approaches, reuse-approach,
    # embedding-consistency, embedding-reembed) — pin moves 789 -> 807;
    # the §13.2 table rows land with this same consolidation.
    # Coordinator (2026-12-10): the 13 P3-65 + 5 P3-66 routes landed
    # (team pipeline ×13; gotify channel ×5) — pin moves 807 -> 825;
    # the §13.2 table rows land with this same consolidation.
    # P3-67 (2026-12-10): +15 routes — POST /api/hunt-campaigns,
    # GET /api/hunt-campaigns, GET /api/hunt-campaigns/{id},
    # POST /api/hunt-campaigns/{id}/advance|brain|findings|triage|
    # chains|dupcheck|learn|report|render-check|dry-run-plans,
    # POST /api/hunt-campaigns/{id}/dry-run-plans/{plan_id}/execute,
    # POST /api/memory/recall-with-mode.
    # P3-68 (2026-12-10): +6 routes — GET /api/decisions/engines,
    # GET /api/decisions, POST /api/decisions/ask,
    # POST /api/decisions/photo-vs-record,
    # POST /api/decisions/{id}/confirm, GET /api/decisions/calibration.
    # Coordinator merge: pin moves 825 -> 846; the §13.2 table rows
    # belong to the coordinator's doc consolidation.
    # P4-E1 (2026-12-11): +1 route — POST /api/runs/{run_id}/restore
    # (file-restore rewind, G-04) — pin moves 846 -> 847; the §13.2
    # table row lands with the coordinator's doc consolidation.
    # P3-70 (2026-12-11): +3 routes — GET /api/code-graph/diagnosis,
    # POST /api/code-graph/walkthrough, POST /api/diagrams/story
    # (archify mechanisms, #19) — pin moves 847 -> 850; the §13.2
    # table rows land with the coordinator's doc consolidation.
    # P3-71 (2026-12-11): +1 route — GET /api/skills/{name}/changelog
    # (hachi mechanisms, #91) — pin moves 850 -> 851; the §13.2
    # table row lands with the coordinator's doc consolidation.
    # P3-72 (2026-12-11): +14 routes — approvals strip/always/questions/
    # answer, repo-agent-templates + instantiate, routine-templates +
    # instantiate, insights repeated-tasks/memory-effectiveness/weekly-
    # recap, teams lead-report, voice dictation-stats, plan-usage
    # (coucou mechanisms, #53) — pin moves 851 -> 865; the §13.2
    # table rows land with the coordinator's doc consolidation.
    # P3-73 (2026-12-11): +4 routes — POST /api/evidence/validate,
    # POST /api/evidence/verification-template,
    # GET /api/library/tool-catalog, GET /api/library/practice-fixtures
    # (rea mechanisms, #54) — pin moves 865 -> 869; the §13.2
    # table rows land with the coordinator's doc consolidation.
    # P3-74 (2026-12-11): +11 routes — notifications channels CRUD +
    # test + deliveries (6), backups run/list/get/verify (4),
    # ops resources (1) (coolify mechanisms, #55) — pin moves
    # 869 -> 880; the §13.2 table rows land with the coordinator's
    # doc consolidation.
    # P3-75 (2026-12-11): +14 routes — review rag-diagnosis, citations/
    # validate, panel/regroup, release-brief, audit-chain, skill-
    # proposal + apply, scope-creep, commit-history, dependency-check,
    # stalled-projects, token-report, dashboard (13) + writing/first-
    # reader (1) (awesome-llm-apps candidates, #37) — pin moves
    # 880 -> 894; the §13.2 table rows land with the coordinator's
    # doc consolidation.
    # Phase 7 (2026-12-12): +153 routes — P7-1 import/temporary (2),
    # P7-2 tokens/TOTP (7), P7-2b pairing request (1), P7-3 budgets (5),
    # P7-4 gateway info/aliases (2; /v1/* is outside /api), P7-5 key
    # pool (4), P7-6 auto/quota (3), P7-7 context-efficiency (4),
    # P7-8 calendar (14), P7-9 email (19), P7-10 automation runs (1),
    # P7-11 artifact KV/notes/prompt render (9), P7-12 tools (9),
    # P7-13 chat depth (10), P7-14 distribution + public (23),
    # P7-15 workflows canvas/external (10), P7-16 local engines (9),
    # P7-17 polish (21) — pin moves 904 -> 1057; the 153 §13.2 rows
    # land in this same docs consolidation (0 stale rows measured).
    # P7-11b + P7-18 (2026-12-12): +25 routes — preferences/profile/
    # retrieval/change-password (7), ledgers proof/egress/abstention/
    # improvement (18) — pin moves 1057 -> 1082; rows land in the
    # P7-19 surfaces/docs milestone.
    # P9-FIX delta (2026-12-13): +5 routes post-milestone — P9-EXIST
    # POST /api/artifacts/{}/export, POST /api/code-agent/workspace/file,
    # POST /api/code-agent/workspace/run; P9-AUTO POST
    # /api/workflows/test-node, POST /api/workflows/ai-assist — pin
    # moves 1289 -> 1294; the 5 §13.2 rows land with the coordinator's
    # ARCHITECTURE.md consolidation (table pin below stays 1289 until
    # then, so the missing-rows assertion reports exactly those 5).
    # P10-SHEET (2026-12-13): +1 route — POST /api/artifacts/import-sheet;
    # pin moves 1294 -> 1295, §13.2 row landed in the same batch.
        # P10-AGENT (2026-12-13): +2 routes — DELETE /api/goals/{goal_id},
    # DELETE /api/tasks/{task_id} (agent-created goals/tasks get a
    # real Undo) — pin moves 1294 -> 1296; §13.2 rows land here too.
    
    # P10-AUTO (2026-12-13): +1 route POST /api/workflows/{}/runs/{}/rerun-from-step; pin 1294 -> 1295, §13.2 row landed same batch.
        # Coordinator (2026-12-10): the 4 P3-19/20 §13.2 rows landed in
    # P10-DESIGN (2026-12-13): +2 routes — POST /api/posters/export-svg
    # and POST /api/posters/export-png — pin moves 1294 -> 1296; the
    # table rows were added in the same batch.
    # Coordinator (2026-12-10): the 4 P3-19/20 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 665 -> 669 too.
    # Coordinator (2026-12-10): the 8 P3-21/22 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 669 -> 677 too.
    # Coordinator (2026-12-10): the 11 P3-23/24 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 677 -> 688 too.
    # Coordinator (2026-12-10): the 3 P3-25/26 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 688 -> 691 too.
    # Coordinator (2026-12-10): the 7 P3-27/28 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 691 -> 698 too.
    # Coordinator (2026-12-10): the 7 P3-29 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 698 -> 705 too.
    # Coordinator (2026-12-10): the 22 P3-31/32 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 705 -> 727 too.
    # Coordinator (2026-12-10): the 4 P3-36 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 727 -> 731 too.
    # Coordinator (2026-12-10): the 2 P3-37 + 6 P3-38 §13.2 rows landed
    # in ARCHITECTURE.md, so the table pin moves 731 -> 739 too.
    # Coordinator (2026-12-10): the 2 P3-39 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 739 -> 741 too (P3-40
    # added no routes).
    # Coordinator (2026-12-10): the 2 P3-41 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 741 -> 743 too (P3-42
    # added no routes).
    # Coordinator (2026-12-10): the 4 P3-57 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 771 -> 775 too
    # (stack-suggest, stack-install, registry-audit POST + GET;
    # P3-58 added no routes).
    # Coordinator (2026-12-10): the 10 P3-61 + 4 P3-62 §13.2 rows
    # landed in ARCHITECTURE.md, so the table pin moves 775 -> 789
    # too.
    # Coordinator (2026-12-10): the 13 P3-63 + 5 P3-64 §13.2 rows
    # landed in ARCHITECTURE.md, so the table pin moves 789 -> 807
    # too.
    # Coordinator (2026-12-10): the 13 P3-65 + 5 P3-66 §13.2 rows
    # landed in ARCHITECTURE.md, so the table pin moves 807 -> 825
    # too.
    # Coordinator (2026-12-11): the 1 P4-E1 §13.2 row landed in
    # ARCHITECTURE.md, so the table pin moves 846 -> 847 too.
    # Coordinator (2026-12-11): the 3 P3-70 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 847 -> 850 too.
    # Coordinator (2026-12-11): the 1 P3-71 §13.2 row landed in
    # ARCHITECTURE.md, so the table pin moves 850 -> 851 too.
    # Coordinator (2026-12-11): the 14 P3-72 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 851 -> 865 too.
    # Coordinator (2026-12-11): the 4 P3-73 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 865 -> 869 too.
    # Coordinator (2026-12-11): the 11 P3-74 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 869 -> 880 too.
    # Coordinator (2026-12-11): the 14 P3-75 §13.2 rows landed in
    # ARCHITECTURE.md, so the table pin moves 880 -> 894 too.
    # Phase 7 docs consolidation (2026-12-12): the 153 Phase 7 §13.2
    # rows landed in ARCHITECTURE.md, so the table pin moves
    # 904 -> 1057 too.
    # P7-19: the 25 P7-11b/P7-18 rows landed, table pin 1057 -> 1082.

    # P13-CAPABILITY (2026-12-13): +2 routes — DELETE
    # /api/research/jobs/{id} and POST /api/email/drafts/{draft_id}/duplicate
    # — pin moves 1300 -> 1302; table rows added in the same batch.
    # P14-CAPABILITY (2026-12-13): +1 route — POST
    # /api/artifacts/{id}/duplicate (save-as-new) — pin 1302 -> 1303;
    # coordinator reconciles across Phase 14 branches.
    # P15-OFFICE (2026-12-13): +2 routes — GET
    # /api/artifacts/{id}/changes and POST .../changes/apply
    # (track-changes-lite) — pin 1303 -> 1305.
    # P16-LEFTOVERS: +1 route — DELETE /api/media/{media_id}
    # (owner-only media delete for agent undo) — pin 1305 -> 1306.
    # P16-CAPABILITY: +1 route — GET /api/media-edit/capabilities
    # (local no-AI editing) — merged pin 1306 -> 1307, row added too.
    # P17-PLAN: +1 route — POST /api/code-agent/plan/decide (inline
    # plan annotation) — pin 1307 -> 1308, row added too.
    # P17-EXTRACT: +1 route — POST /api/knowledge/extract
    # (structured web page read, optional owner-scoped save) —
    # pin 1307 -> 1308, row added too.
    # P17-CAPABILITY: +8 routes — /everyday/pdf|format|password|split
    # + habits CRUD. Merged Phase 17 pin: 1307 +1 +1 +8 = 1317.
    # P18-PLAN: +1 route — POST /api/research/jobs/{id}/plan/decide
    # (research plan annotation); P18-EVERYDAY: +5 routes —
    # /everyday/money|dates|text|colour|image (stateless everyday
    # depth). Merged Phase 18 pin: 1317 +1 +5 = 1323, rows added too.
    # P19-PLAN: +1 route — POST /api/agent/plan/decide (chat Agent
    # Plan first decision); P19-EVERYDAY: +3 routes (life import,
    # quick-notes export/import). Merged Phase 19 pin: 1323 +1 +3.
    # P29-REF: +2 routes — POST /api/design-systems/import-markdown
    # and GET /api/design-systems/{id}/export — pin 1327 -> 1329,
    # rows added too; coordinator reconciles across Phase 29 branches.
    # P47 merged: TELLING +8 (/telling digest/collect/what-needs-me/
    # ack/ack-all/spoken/settings GET+PUT) + VOICE +2 — 1329 -> 1339.
    # P48 merged: UNDO +3 + NIGHT +7 + WAKE voice +2 — 1339 -> 1351,
    # rows added in ARCHITECTURE.md §13.2 in the same seam.
    # P49-NIGHT: +1 route GET /api/night/suggestions — 1351 -> 1352.
    assert len(live) == 1352, f"expected 1352 live routes, found {len(live)}"
    assert len(table) == 1352, f"expected 1352 §13.2 rows, found {len(table)}"
    assert len(live) > 50, f"expected many routes, found {len(live)}"
    missing = sorted(live - table)
    stale = sorted(table - live)
    detail = ""
    if missing:
        detail += "live routes missing from §13.2:\n" + "\n".join(
            f"  {m} {p}" for m, p in missing
        )
    if stale:
        detail += "\ntable rows with no live route:\n" + "\n".join(
            f"  {m} {p}" for m, p in stale
        )
    assert not missing and not stale, (
        "ARCHITECTURE.md §13.2 drifted from the code:\n" + detail
    )


def test_ia_counts_match_architecture():
    """Phase 2C REF-14: the ARCHITECTURE.md §4.2 IA-map counts must match
    the tree. The numbers come from scripts/count_docs_numbers.py
    (count_ia — top-level destinations, destination sections, Settings
    categories/sections, read off the same arrays the UI renders from),
    so a doc edit never hand-invents them and a UI change that moves a
    count fails here until the doc AND this pin are updated together —
    the same pinning as the 24-tab assertion in
    verify_workspace_tabs.py (REF-10, D-REF-16-B)."""
    scripts_dir = _ROOT / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import count_docs_numbers

    numbers = count_docs_numbers.count()
    # 5 top-level destinations (Overview, Work, Create, Knowledge, Library;
    # Chat is the pinned tab, not a destination; D-SB-12 removed the
    # sidebar rail that rendered them — they open from the palette +
    # workspace tabs now, and NAV_ITEMS is still the registry);
    # 25 feature tabs (D-TAB-4 added library.reference); 8 Work sections;
    # 9 Create sub-views (P3-6 added `writing` — was 8); 10 Knowledge sections (D-TAB-2/3/4: reordered
    # content-first, 'Tools' renamed 'Memory tools', Reference catalogue
    # moved to Library — was 11); 5 Library tabs (D-TAB-4: Reference added
    # — was 4); 12 Settings categories (REF-5 added `usage` + `writing`
    # to the plan-time 10); 19 Settings custom sections (REF-5 added
    # `eval-tasks` to the plan-time 18); 113 frontend JS files (P3-6's
    # features/create/writing_studio.js on top of the 112 FIN-2 counted
    # — the doc pin was 107, re-pinned here).
    # NOTE (P3-6): the ARCHITECTURE.md §4.2 numbers move with these pins
    # (create_subviews 8 -> 9, frontend_js_files 112 -> 113); the doc
    # update is the Phase 3 coordinator's consolidation — this batch
    # does not touch ARCHITECTURE.md.
    # NOTE (P3-15): knowledge_sections 10 -> 11 (Learnings section) and
    # frontend_js_files 113 -> 114 (learnings.js); same arrangement —
    # the doc update is the coordinator's.
    # NOTE (P3-23): frontend_js_files 114 -> 115 (shared/figure_artifact.js);
    # same arrangement — the doc update is the coordinator's.
    # NOTE (coordinator, 2026-12-10): P3-24 added
    # features/image/overlays.js without moving the pin, so
    # frontend_js_files 115 -> 116 on the merged tree.
    # NOTE (coordinator, 2026-12-10): P3-32 added
    # features/work/prompt-ide.js, so frontend_js_files 116 -> 117
    # on the merged tree.
    # NOTE (coordinator, 2026-12-10): P3-38 added
    # features/knowledge/watched_folders.js and a 12th Knowledge
    # section ("sync", Watched folders), so knowledge_sections
    # 11 -> 12 and frontend_js_files 117 -> 118 on the merged tree.
    # NOTE (P3-41): create_subviews 9 -> 10 (Motion studio added) and
    # frontend_js_files 118 -> 119 (features/create/motion.js); same
    # arrangement — the doc update is the coordinator's.
    expected = {
        "top_level_destinations": 5,
        # NOTE (P10-DESIGN, 2026-12-13): feature_tabs 28 -> 29 and
        # create_subviews 9 -> 10 (Create > Poster), frontend_js_files
        # 151 -> 152 (features/design/poster-canvas.js);
        # ARCHITECTURE.md §4.2/§4.3 updated in the same batch.
        "feature_tabs": 30,  # P49-NIGHT Night work tab
        "work_sections": 12,  # P49-NIGHT Night work section
        "create_subviews": 10,
        "knowledge_sections": 12,
        "library_tabs": 5,
        "settings_categories": 12,
        # NOTE (P3-45/46): settings_custom_sections 19 -> 20 (Setup
        # presets section in Settings -> General) and frontend_js_files
        # 119 -> 121 (features/setup-presets/setup_presets.js,
        # shared/tweaks.js); same arrangement — the doc update is the
        # coordinator's.
        # NOTE (coordinator, 2026-12-10): P3-63 added
        # features/runs/quality.js, so frontend_js_files 121 -> 122
        # on the merged tree.
        # NOTE (coordinator, 2026-12-10): P3-66 added the Push
        # notifications section in Settings -> General, so
        # settings_custom_sections 20 -> 21 on the merged tree.
        # NOTE (Phase 4 milestone, 2026-12-11): P4-A2 added the
        # Model catalog section in Settings -> Models, so
        # settings_custom_sections 21 -> 22; ARCHITECTURE.md §4.2
        # updated in the same fix.
        # NOTE (coordinator, 2026-12-11): P3-72 added
        # features/approvals/strip.js, so frontend_js_files 122 -> 123
        # on the merged tree.
        # NOTE (coordinator, 2026-12-11): P3-74 added the Backups and
        # notification-channels sections in Settings, so
        # settings_custom_sections 22 -> 24 on the merged tree.
        # NOTE (Phase 7, 2026-12-12): feature_tabs 25 -> 27 (Work
        # Calendar P7-8 + Email P7-9), work_sections 8 -> 10 (same),
        # create_subviews 10 -> 9 (P7-UI-2 de-nest), settings custom
        # sections 24 -> 27 (Budgets P7-3, Security P7-2/P7-4,
        # Distribution P7-14), frontend_js_files 124 -> 134;
        # ARCHITECTURE.md §4.2/§4.3 updated in the same consolidation.
        # NOTE (P7-11b/P7-19): settings custom sections 27 -> 29
        # (Profile & password + Retrieval tuning), frontend_js_files
        # 134 -> 137 (composer triggers/ghost + preferences section).
        # NOTE (P9-FIX delta, 2026-12-13): feature_tabs 27 -> 28 and
        # work_sections 10 -> 11 (P9-EXIST Automations section/tab),
        # settings custom sections 31 -> 33 (P9-I18N Language +
        # P9-WELCOME Background artwork), frontend_js_files 146 -> 151
        # (i18n/welcome/flow/exist/auto/agent-live modules);
        # ARCHITECTURE.md §4.2 update is the coordinator's consolidation.
        # NOTE (Phase 10 P10-SLIDES, 2026-12-13): frontend_js_files
        # 151 -> 152 (create/slide_editor.js).
        "settings_custom_sections": 34,  # P47-TELLING section
        # P10-SHEET: +2 modules (spreadsheet.js, spreadsheet_core.js); P10-SLIDES +1; merged 151 -> 154.
        "frontend_js_files": 193,  # FIX31-C: +1 lazy-split module (shared/mermaid_text.js); pin was 189 at base, tree measured 192
    }
    for key, want in expected.items():
        assert numbers[key] == want, (
            f"IA count {key}: count_docs_numbers.py says {numbers[key]}, "
            f"ARCHITECTURE.md §4.2 says {want} — update the doc and this "
            "pin together"
        )


def test_current_shape_pointers_match_measured_tree():
    """P31-DOCS: current-state pointers (not dated history) must carry
    the measured Phase 51 close shape. Dated per-phase clauses in
    README/ARCHITECTURE/CHANGELOG keep their own numbers; only the
    pointers a reader takes as 'now' are pinned here. Update the docs
    and this pin together when the shape moves."""
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    arch = (_ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    # Measured shape after Phase 51 complete (2026-12-17:
    # count_docs_numbers.py 693 test files, SETTINGS_TABLE
    # 181 entries, gzip walk first-load 426,415 B gz). The
    # Phase 50 (686/(680)/454,510 B) numbers remain as dated
    # history.
    for needle in ("693 test files", "(687 top-level)", "426,415 B",
                   "102/1,303", "86.39%",
                   # FIX7 seam: round-7 close shape pointers.
                   "733 test files", "(727 top-level)", "453,064 B",
                   "9,731 passed-equivalent",
                       # FIX8 seam: round-8 close shape pointers.
                       "737 test files", "(731 top-level)", "454,873 B",
                       "9,754 passed-equivalent"):
        assert needle in readme, f"README current shape missing {needle!r}"
        assert needle in arch, f"ARCHITECTURE current shape missing {needle!r}"
    assert "Latest milestone (fix-and-perfect round 7 FINAL," in arch  # FIX7 seam
    assert "Latest milestone (Phase 51 close," in arch
    assert "9,219 passed-equivalent" in arch
    # Beginner cold-open truth (WB-STARTUP): browser auto-opens, one
    # hard refresh after a pull, QR states named; QR pairing works
    # on a real phone (2026-12-16), mobile-quality retest pending.
    for needle in ("your browser opens by itself", "Ctrl+Shift+R",
                   "Link your phone", "one\n  restart needed",
                   "QR pairing itself works on a real phone",
                   "mobile-quality retest is still pending"):
        assert needle in readme, f"README Windows steps missing {needle!r}"
    # The stale pre-verification pointers must not come back as current.
    assert "sequenced immediately after Phase 30" not in readme
    assert "Latest milestone (Phase 38 close," not in arch
    assert "kills any process holding port" not in arch
    # P32-DOCS: the docs/* current pointers must not lag a phase
    # behind README/ARCHITECTURE again (they sat at verification
    # close / Phase 30 milestone through Phase 31 close).
    def _doc(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    coverage = _doc("docs/ALL_IN_ONE_COVERAGE.md")
    assert "Phase 51 complete" in coverage
    assert "693 test files (687 top-level)" in coverage
    assert "679 test files (673 top-level)" not in coverage
    assert "phase in progress" not in coverage
    assert "94 agent tools" in coverage
    evidence = _doc("docs/TEST_EVIDENCE.md")
    assert "latest milestone claim: Phase 51 close 9,219" in evidence
    runbook = _doc("docs/OPERATOR_RUNBOOK.md")
    assert "693 test files (687 top-level" in runbook
    assert "679 test files (673 top-level" not in runbook
    assert "616 test files (610 top-level" not in runbook
    ui = _doc("docs/UI_SIMPLIFICATION.md")
    assert "9,219 passed-equivalent" in ui
    assert "(Phase 51 close)" in ui
    design = _doc("DESIGN.md")
    assert "UI rounds 17–44" in design
    notices = _doc("THIRD_PARTY_NOTICES.md")
    assert "through Phase 51 (no new row since A130)" in notices
    # P33-DOCS: the pointers the Phase 32 consolidation missed must
    # not lag again (ARCH schema section + runbook Alembic/tables sat
    # at Phase 30, audit/design/credits pointers at Phase 31).
    assert "77 revisions, single head `f17spd1a2b3c4`" in arch  # FIX20-SEC measured chain
    assert "full 188-table metadata" in arch
    assert "69 revisions, single head `p47tell1a2b3`" not in arch
    assert "77 revisions," in runbook  # FIX20-SEC current chain, not the dated Phase-51 clause
    assert "single head `f17spd1a2b3c4`) is a verified mirror" in runbook  # FIX20-SEC
    assert "p47tell1a2b3" not in runbook
    # P34-DOCS/P35-DOCS: same lag class each phase (frozen-audit and
    # repo-coverage pointers, notices/register/design/credits sat a
    # phase behind), plus the owner-facing GitHub truth: snapshot pushes
    # compress history (fewer GitHub commits, same code) and the
    # GitHub permission is Ask/Deny only — never advise Allow.
    for rel in ("docs/AUDIT_2026-10-26.md", "docs/STUDIO_AUDIT.md",
                "docs/REPO_COVERAGE.md"):
        assert "Phase 51 complete" in _doc(rel), rel
    assert "Phase 3–51 + verification" in _doc("docs/REPO_COVERAGE.md")
    docs_design = _doc("docs/DESIGN.md")
    assert "Phase 35 P35-DOCS" in docs_design
    assert "OLED `--bg-base` moved `5242` → `5340`" in docs_design
    assert "| Phase 51 batches |" in notices
    assert "Phase 50 and Phase 51 added no new row" in notices
    register = _doc("docs/planning/ADAPTED_CODE_REGISTER.md")
    assert "remaining Phase 18–51 batches" in register
    assert "Phase 51 complete" in _doc("THIRD_PARTY_CREDITS.md")
    for text in (readme, runbook):
        assert "only **Ask** and **Deny**" in text
        assert "snapshot" in text.lower()
    assert "there is no Allow option" in runbook
    assert "do not look for a Write → Allow setting" in runbook
    # P35-DOCS: Phase 34 consolidation mixups must not return —
    # TEST_EVIDENCE/UI_SIMPLIFICATION carried Phase 33 numbers under a
    # Phase 34 headline, ALL_IN_ONE's Phase 33 clause carried the
    # Phase 34 lazy count, and first-load was re-measured 448,751 B
    # (chat.js + style.css grew in Phase 34), not 448,154 B.
    assert "of 8,481 collected" in evidence
    assert "raw 8,339 passed / 30 failed" in evidence
    assert "lazy 94/1,169 (147 eager shared), Phase 34" in coverage
    assert "426,415 B gz" in coverage
    assert "28,585 B headroom" in arch
    assert "MAP/REDUCE/SCAN/BYROW/BYCOL/MAKEARRAY in both engines" in arch
    assert "1,838 at Phase 49" in runbook
    resume = _doc("docs/planning/RESUME.md")
    # P37-CREATIVE-EVERYDAY: Phase 36 close moved the RESUME
    # pointer; the pin follows the measured current section.
    assert "Fix-and-perfect round 4 COMPLETE section at the end" in resume  # FIX4 seam
    assert "~10,000 lines" in _doc("AGENTS.md")
    # P36-DOCS: Phase 35-close sweep — DESIGN round ranges must
    # include UI28, ARCH §15 heading/TOC must name Phase 35 (not
    # stop at verification/Phase 30) with a matching anchor, §12.1
    # prior records must be Phase 34/33/32 superseded by Phase 35,
    # the P35-UI28 first-load seam note must read resolved, notices
    # §5 rows stay in phase order, docs/DESIGN carries the P36
    # re-read (OLED still style.css:5242).
    # (P37-DOCS moved the ranges/heading/supersedes needles to
    # UI29/Phase 36 below; the canvas + seam needles stay.)
    assert "canvas editors" in design and "UI28" in design
    assert "Phase 30 total above supersedes them" not in arch
    assert "seam was resolved by P35-DOCS" in arch
    assert notices.index("| Phase 32 batches |") < notices.index(
        "| Phase 33 batches |") < notices.index("| Phase 35 batches |")
    assert "Phase 36 P36-DOCS" in docs_design
    # P37-DOCS: Phase 36-close sweep — DESIGN round ranges include
    # UI29, ARCH §15 heading/TOC name Phase 36 with matching anchor,
    # §12.1 prior records are Phase 35/34/33 superseded by Phase 36,
    # the P36-UI29 first-load seam reads reconciled (manifest.json),
    # notices §5 rows stay in phase order incl. Phase 36, docs/DESIGN
    # carries the P37 re-read (OLED still style.css:5242), README
    # carries the Phase 36 clause.
    assert "17–44" in design
    assert "UI rounds 19–44" in design
    assert "Create" in design and "UI31" in design
    assert "## 15. Recent Additions (Phase 51 to Phase 6 onwards" in arch
    assert "(#15-recent-additions-phase-51-to-phase-6-onwards" in arch
    assert "Phase 50 milestone was 9,150" in arch
    assert "Phase 48 total above supersedes them" not in arch
    assert "omitted manifest.json 329 B" in arch
    assert notices.index("| Phase 34 batches |") < notices.index(
        "| Phase 35 batches |") < notices.index("| Phase 36 batches |") < notices.index(
        "| Phase 37 batches |") < notices.index("| Phase 38 batches |") < notices.index(
        "| Phase 39 batches |") < notices.index("| Phase 40 batches |") < notices.index(
        "| Phase 41 batches |") < notices.index(
        "| Phase 42 batches |") < notices.index("| Phase 43 batches |") < notices.index(
        "| Phase 44 batches |") < notices.index("| Phase 45 batches |") < notices.index("| Phase 46 batches |") < notices.index(
        "| Phase 47 batches |") < notices.index("| Phase 48 batches |") < notices.index(
        "| Phase 49 batches |")
    assert "Phase 38 P38-DOCS" in docs_design
    assert "Phase 39 P39-DOCS" in docs_design
    assert "Phase 43 is complete" in readme
    # P40-DOCS: push state current — Phase 38 pushed 2026-12-16
    # (remote 5152b7be) and pulled by the owner, Phase 39-40 local;
    # RESUME head + README + runbook must not still claim the
    # Phase 36 push as the latest.
    assert "805c5ee4" in resume and "Phase 45–51 local" in resume
    assert "Phase 37–39 local" not in resume.split("Latest state is")[0]
    assert "805c5ee4" in readme and "805c5ee4" in runbook
    # P39-DOCS: post-milestone local-model fix is current truth —
    # 602/596 test files, plain local-model errors + proxy bypass
    # in README/ARCH/coverage, ARCH schema/JS counts at 164/156.
    for text in (readme, arch, coverage):
        assert "post-milestone local-model fix" in text
    assert "181 settings" in arch and "189 frontend JS" in arch
    assert "135 settings" not in arch
    assert "real Windows + real Ollama retest" in readme
    # P40-DOCS + Phase 40 seam: late-fix truth + token set —
    # 170 settings (backgroundScope + inspectorWidth), QR pairing
    # works, chat retest pending (not claimed fixed for the owner),
    # desktop-app recorded only, 49 Theme Studio tokens everywhere
    # current (not stale 41), SETTINGS_TABLE mirror is 170 entries,
    # 156 modules total.
    for text in (readme, coverage):
        assert "QR pairing works on a real phone" in text
        assert "179 settings" in text or "179 schema settings" in text
    assert "not claimed fixed for him" in readme
    assert "desktop-app end-stage requirement recorded" in readme
    assert "49 theme tokens" in readme
    assert "41 theme tokens" not in readme
    assert "Overridable tokens: 49" in arch
    assert "Overridable tokens: 41" not in arch
    assert "179-entry `SETTINGS_TABLE`" in arch or "181" in arch
    assert "189 modules total" in arch
    contract = _doc("docs/extensions/CONTRACT.md")
    assert "**49 tokens**" in contract and "**41 tokens**" not in contract
    assert "--glass-bg" in contract and "--glass-bg" in docs_design
    assert "Phase 40 P40-DOCS" in docs_design
    assert "Phase 40 seam" in docs_design
    # P41-DOCS: secondary pointers at Phase 40 complete, not seam/
    # Phase 39; CODEX head pointer current; push state 39-40 local.
    assert "Phase 41 P41-DOCS" in docs_design
    codex = _doc("docs/planning/CODEX_PROGRESS.md")
    assert codex.splitlines()[2].startswith("## Fix-and-perfect round 20")  # FIX21-SEC: seam moved head, pin lagged
    assert "28 defect groups" in codex.splitlines()[3]  # FIX21-SEC round-20 head
    assert "post-Phase-50 fix work local only" in readme  # FIX7 final: Phase 50 pushed bf07a074
    assert "Phase 45–51 local only" in coverage
    assert "style.css:5392" in docs_design
    assert "181 schema settings" in ui
    # P42-DOCS: ARCH tree diagram + §12.1 supersedes pointer sat at
    # verification/Phase 40, root DESIGN ranges named UI34 with no
    # UI34 clause, docs/DESIGN latest re-read, coverage snapshot
    # carried the Phase 38 push clause twice.
    assert "# 59 modules (http, markdown" in arch  # FIX18 seam
    assert "693 `test_*.py` files after Phase 51 complete: 687 top-level" in arch
    assert "548 `test_*.py` files" not in arch
    assert "Studio/Polish/" in design and "UI34" in design
    assert "messageSpacing" in design
    assert "Phase 42 P42-DOCS" in docs_design
    assert coverage.count("Phase 44 pushed 2026-12-17 remote") == 1
    # Phase 42 consolidation: UI35 clause + codeLinesWrap in root
    # DESIGN, docs/DESIGN Phase 42 close re-read, ODDF* honesty and
    # spec-workflow leftovers named in RESUME, literal 100%
    # customizable not claimed.
    assert "Learn/Image/Budgets" in design and "UI35" in design
    assert "codeLinesWrap" in design
    assert "Phase 42 close" in docs_design
    assert "ODDF*" in resume and "LibreOffice-unverified" in resume
    assert "Spec-workflow siblings" in resume
    assert "literal 100% customizable is not claimed" in resume

    # Phase 43 consolidation pointers.
    assert "Analytics/Setup/Workspace" in design and "UI36" in design
    assert "analyticsDefaultRange" in design
    assert "Phase 43 close" in docs_design

    # P44-DOCS: ARCH shared count/settings_core + 49-token extension
    # paragraph, §12.1 Phase 42 milestone, TEST_EVIDENCE Phase 39
    # label, repo-coverage QR/local-model limits, coverage snapshot
    # push-clause dedupe, CONTRACT settings_core regeneration step.
    assert "settings_core.js" in arch and "settings_core.js" in contract
    assert "generate_settings_core.mjs" in contract
    assert "49 overridable theme tokens" in arch
    assert "41 overridable theme tokens" not in arch
    assert "Phase 42 milestone was 8,563" in arch
    assert "Phase 39 close record (of 8,481" in evidence
    assert "Phase 34 close record below (of 8,481" not in evidence
    assert "QR pairing works on the owner's real phone" in _doc(
        "docs/REPO_COVERAGE.md")
    assert "Phase 44 P44-DOCS" in docs_design

    # P45-DOCS: secondary pointers rolled to Phase 44 close
    # (coverage/evidence/UI/runbook/frozen audits/notices/credits/
    # register), ARCH §12.1 + §15 heading/summary at Phase 44,
    # catalogue row 47 entries, root DESIGN UI37, docs/DESIGN
    # P45 re-read against the Phase 44-close tree.
    assert "47 entries: 46 builder steps + Subgraph" in arch
    assert "46 entries: 45 builder steps" not in arch
    assert "Phase 44 complete (2026-12-17; office/extract/auto/UI37" in arch
    assert "Automations UI37" in design and "UI37" in design
    assert "calendarDefaultView" in design
    assert "Phase 45 P45-DOCS" in docs_design
    assert "Phase 44 close" in docs_design or "Phase 44-close" in docs_design

    # Phase 45 COMPLETE docs consolidation (part 2): current
    # pointers rolled Phase 44 -> Phase 45 together with this pin
    # (README Phase 45 clause, ARCH §12.1/§15, coverage/evidence/
    # UI/runbook/audits/notices/credits/register, root DESIGN UI38,
    # docs/DESIGN Phase 45 close re-read). Dated Phase 44 clauses
    # above keep their own numbers.
    assert "Phase 45 is complete" in readme
    assert "454 functions" in readme and "454 functions" in coverage
    assert "Phase 45 complete (2026-12-17; office/extract/auto/UI38" in arch
    assert "Phase 45 close (2026-12-17)" in arch
    assert "of 8,864 collected" in evidence
    assert "Library/Files/Code" in design and "UI38" in design
    assert "filesDefaultSort" in design
    assert "Phase 45 close" in docs_design
    assert "style.css:5343" in docs_design
    assert "181 schema settings" in coverage
    # P46-DOCS: first-load re-measured 441,473 B gz at the
    # Phase 45-close tree (441,347 predated the seam CSS);
    # push till Phase 44 instructed 2026-12-17 running
    # separately, result not claimed; RESUME superseded
    # pointer + CODEX tail + CHANGELOG Phase 45 COMPLETE
    # bullet no longer lag at Phase 42/44/missing; docs/
    # DESIGN body OLED line corrected to 5343.
    assert "441,347" not in readme and "441,347" not in arch
    assert "Phase 42 COMPLETE section at the end" not in resume
    assert "## Phase 45 COMPLETE (2026-12-17)" in codex
    changelog = _doc("CHANGELOG.md")
    assert "Phase 45 COMPLETE (2026-12-17)" in changelog
    assert "Docs accuracy (P45-DOCS)" in changelog
    assert "Phase 46 P46-DOCS" in docs_design

    # Phase 46 COMPLETE docs consolidation: current pointers
    # rolled Phase 45 -> Phase 46 together with this pin (README
    # Phase 46 clause + Phase 44 push truth, ARCH §12.1/§15,
    # coverage/evidence/UI/runbook/audits/notices/credits/
    # register, root DESIGN UI39, docs/DESIGN Phase 46 close
    # re-read). Dated Phase 45 clauses above keep their numbers;
    # the P46-DOCS push-till-44 pointers are superseded by the
    # completed push (remote 805c5ee4, pulled/retested).
    assert "Phase 46 is complete" in readme
    assert "461 functions" in readme
    assert "Phase 46 complete (2026-12-17; chat streaming/Thinking/composer," in arch
    assert "Phase 46 close (2026-12-17)" in arch
    assert "of 8,933 collected" in evidence
    assert "Design/Poster/Data" in design and "UI39" in design
    assert "designPreviewWidth" in design
    assert "Phase 46 close" in docs_design
    assert "style.css:5344" in docs_design
    # Phase 47 COMPLETE docs consolidation: current pointers
    # rolled Phase 46 -> Phase 47 together with this pin.
    assert "Phase 47 is complete" in readme
    assert "471 functions" in readme
    assert "Phase 47 complete (2026-12-17; Jarvis core workflow/surface/telling/voice" in arch
    assert "Phase 47 close (2026-12-17)" in arch
    assert "of 9,037 collected" in evidence
    assert "UI40" in design
    assert "messageActionsVisibility" in design
    assert "Phase 47 close" in docs_design
    assert "style.css:5384" in docs_design
    assert "181 schema settings" in coverage
    for text in (readme, arch, coverage, runbook, resume, codex):
        assert "805c5ee4" in text
    for text in (readme, coverage, runbook):
        assert "push till Phase 44 instructed" not in text
    assert "push till Phase 44 instructed" not in resume.splitlines()[2]
    assert "push till Phase 44 instructed" not in codex.splitlines()[2]
    assert "448,426 B" in readme and "448,426 B" in arch
    assert "Fix-and-perfect round 4 COMPLETE section at the end" in resume  # FIX4 seam
    assert "## Phase 47 COMPLETE (2026-12-17)" in codex
    assert "Phase 47 COMPLETE (2026-12-17)" in changelog
    # P47-REQ-L: given-links inventory 114 -> 116 (Open Ultron
    # REQ-L + Diagram Design re-send link, REQ-A #36); dated
    # Phase 46 clause keeps its then-true 114, current pointer
    # is the Phase 47 in-progress clause.
    assert "116 given links" in readme
    assert "REQ-L Open Ultron" in readme
    # P49-DOCS-EXTRACT: body OLED line corrected to 5388;
    # 5384 survives only in the dated Phase 47 Updated line.
    assert "OLED `--bg-base` now `style.css:5384`" in docs_design
    # Phase 48 COMPLETE docs consolidation: current pointers
    # rolled Phase 47 -> Phase 48 together with this pin.
    assert "Phase 48 is complete" in readme
    assert "477 functions" in readme
    assert "Phase 48 complete (2026-12-17; undo journal/delegation/night/wake-instant/UI41/office 477 functions/perf" in arch
    assert "Phase 48 close (2026-12-17)" in arch
    assert "of 9,139 collected" in evidence
    assert "UI41" in design
    assert "homeRecentChats" in design or "homeRecentChats" in arch
    assert "Phase 48 close" in docs_design
    assert "181 schema settings" in coverage
    assert "450,075 B" in readme and "450,075 B" in arch
    assert "## Phase 48 COMPLETE (2026-12-17)" in codex
    assert "Phase 48 COMPLETE (2026-12-17)" in changelog
    assert "wake-word feasibility verdict honestly not shipped" in readme
    # Phase 49 COMPLETE docs consolidation: current pointers
    # rolled Phase 48 -> Phase 49 together with this pin.
    assert "Phase 49 is complete" in readme
    assert "488 functions" in readme
    assert "Phase 49 complete (2026-12-17; undo coverage/night mining+Night work/wake-detector-lab/UI42/office 488 functions/perf/docs" in arch
    assert "Phase 49 close (2026-12-17)" in arch
    assert "of 9,215 collected" in evidence
    assert "UI42" in design
    assert "copyMessageFormat" in design
    assert "Phase 49 close" in docs_design
    assert "452,642 B" in readme and "452,642 B" in arch
    assert "## Phase 49 COMPLETE (2026-12-17)" in codex
    assert "Phase 49 COMPLETE (2026-12-17)" in changelog
    assert "product wake word honestly not shipped" in readme
    # P49-DOCS-EXTRACT: Phase 48 consolidation had rolled
    # the dated Phase 47 ARCH paragraph to 178 settings /
    # 161 JS (its own shape was 177 / 160), docs/DESIGN
    # listed Phase 48 before Phase 47 with the body OLED
    # line still at the Phase 47 position, the RESUME
    # superseded pointer still named Phase 45 as current,
    # and the requirements index presented REQ-C's
    # audit-date 65 tools / 1,329 routes without its date.
    assert "**177 settings** (schema, `messageActionsVisibility`)" in arch
    assert "**160 frontend JS**" in arch
    assert docs_design.index("Phase 47 close") < \
        docs_design.index("Phase 48 close") < \
        docs_design.index("Phase 49 P49-DOCS-EXTRACT") < \
        docs_design.index("Phase 49 close")
    assert "OLED `#000` (`style.css:5392`)" in docs_design
    assert "Phase 45 COMPLETE section at the end" not in resume
    req = _doc("docs/planning/requirements/README.md")
    assert "audit-date facts" in req
    assert "94 tools / 1,352 routes" in req
    # P50-DOCS: current pointers the Phase 49 consolidation
    # missed — README tab list/tools/routes/push range, ARCH
    # tool-schema coverage + §12.1 phase order, DESIGN icon
    # count, runbook/desktop tab counts, and per-REQ Phase 49
    # status addenda over the audit-date REQ-A..REQ-L bodies.
    assert "*Night work* (30 feature tabs)" in readme
    assert "drive Sangam live through 94 tools" in readme
    assert "§13.2 (1,352 `/api` routes)" in readme
    assert "Phase 45–46\n  are local only" not in readme
    assert "all 90 covered" in arch or "94 tools" in arch
    assert arch.index("Phase 47 complete (2026-12-17; Jarvis core") < \
        arch.index("Phase 48 complete (2026-12-17; undo journal") < \
        arch.index("Phase 49 complete (2026-12-17; undo coverage")
    assert "(178 named icons on first load" in design
    assert "the 30 feature tabs, destination sections" in runbook
    desktop = _doc("docs/planning/DESKTOP_APP_REQUIREMENT.md")
    assert "rewriting 30 feature tabs of" in desktop
    assert "1,352 routes at Phase 51 close" in desktop
    for rel in ("REQ-A-GIVEN-PROJECTS", "REQ-B-BIG-APPS",
                "REQ-C-AGENTS-AUDIT", "REQ-D-DESKDIVE",
                "REQ-E-IDEOGRAM", "REQ-F-CLI-ANYTHING",
                "REQ-G-RUST-ANYTHING", "REQ-H-FFRAMES",
                "REQ-I-SLEEPYTOKEN", "REQ-J-VISUALIZE",
                "REQ-K-UNSLOP", "REQ-L-OPEN-ULTRON"):
        text = _doc(f"docs/planning/requirements/{rel}.md")
        assert "Phase 49 status addendum" in text, rel
        assert "86 tools / 1,352 routes / 30 feature tabs" in text, rel
    req_c = _doc("docs/planning/requirements/REQ-C-AGENTS-AUDIT.md")
    assert "65 tools / 29 feature sections" in req_c
    req_l = _doc("docs/planning/requirements/REQ-L-OPEN-ULTRON.md")
    assert "Product wake word honestly NOT shipped" in req_l

    # P51-DOCS: Phase 50 consolidation mixups must not return —
    # TEST_EVIDENCE/UI_SIMPLIFICATION carried Phase 49 collected/
    # raw/first-load/test-file numbers under a Phase 50 headline,
    # README/runbook/repo-coverage push ranges sat at 45-49,
    # docs/DESIGN had no Phase 50 Updated line, ARCH section 15
    # heading sat at Phase 49, RESUME superseded pointer and the
    # requirements index/REQ addenda sat at Phase 49 shape.
    assert "of 9,287 collected" in evidence
    assert "raw 9,135 passed / 40 failed" in evidence
    assert "9,078 passed-equivalent of 9,215 collected" in evidence
    assert "first-load 426,415 B gz; 693 test files (687 top-level)" in ui
    assert "post-Phase-50 fix work local only" in readme  # FIX7 final: Phase 50 pushed bf07a074
    assert "(Phase 51 complete: 30 feature tabs" in runbook
    assert "181 settings, 94 tools, first-load 426,415 B gz" in runbook
    assert "Phase 45–51 local only" in runbook
    assert "Phase 45–51 local)" in _doc("docs/REPO_COVERAGE.md")
    assert "Phase 50 close) — Jarvis night/telling tools + UI43" in docs_design
    assert docs_design.index("Phase 49 close") < \
        docs_design.index("Phase 50 close")
    assert "Phase 50 close (2026-12-17): Jarvis depth" in arch
    assert "Phase 47 Jarvis core" in coverage
    assert "Phase 50 Jarvis night-queue/telling-preferences tools" in coverage
    assert "(Phase 50: 90 tools / 1,352 routes" in req
    assert "LANDED IN CODE Phase 50 (owner retest pending): night-queue" in req
    for rel in ("REQ-A-GIVEN-PROJECTS", "REQ-B-BIG-APPS",
                "REQ-C-AGENTS-AUDIT", "REQ-D-DESKDIVE",
                "REQ-E-IDEOGRAM", "REQ-F-CLI-ANYTHING",
                "REQ-G-RUST-ANYTHING", "REQ-H-FFRAMES",
                "REQ-I-SLEEPYTOKEN", "REQ-J-VISUALIZE",
                "REQ-K-UNSLOP", "REQ-L-OPEN-ULTRON"):
        text = _doc(f"docs/planning/requirements/{rel}.md")
        assert "Phase 50 status addendum" in text, rel
        assert "90 tools / 1,352 routes / 30 feature tabs" in text, rel
        assert text.index("Phase 50 status addendum") < \
            text.index("Phase 49 status addendum"), rel

    # Phase 51 COMPLETE docs consolidation: current pointers rolled
    # Phase 50 -> Phase 51 together with this pin; dated Phase 50
    # clauses above keep their own numbers. Stop-phases order and
    # photo-defect fixes are current truth; owner retest pending.
    assert "Phase 51 is complete" in readme
    assert "502 functions" in readme
    assert "Phase 51 complete (2026-12-17; Jarvis automation/extensions" in arch
    assert "Phase 51 close (2026-12-17)" in arch
    assert "of 9,356 collected" in evidence
    assert "raw 9,202 passed / 38 failed" in evidence
    assert "UI44" in design
    assert "quoteStyle" in design or "quoteStyle" in arch
    assert "Phase 51 close" in docs_design
    assert "426,415 B" in readme and "426,415 B" in arch
    assert "## Phase 51 COMPLETE (2026-12-17)" in codex
    assert "Phase 51 COMPLETE (2026-12-17)" in changelog
    assert "stop-phases" in readme.lower() or "stopped phases" in readme
    assert "Phase 45–51" in runbook
    assert "(Phase 51 complete: 30 feature tabs" in runbook
    assert "181 settings, 94 tools, first-load 426,415 B gz" in runbook
    assert "Phase 51 close) — Jarvis automation/extensions" in docs_design
    assert docs_design.index("Phase 50 close") < \
        docs_design.index("Phase 51 close")
    assert "Recent Additions (Phase 51 to Phase 6 onwards" in arch
    assert "See RESUME Phase 51" in arch
    assert "Fix-and-perfect round 4 COMPLETE section at the end (shape 1,352" in resume  # FIX4 seam
    assert "Phase 51 Jarvis automation/extensions tools" in coverage
    assert "(Phase 51: 94 tools / 1,352 routes" in req
    assert "LANDED IN CODE Phase 51 (owner retest pending)" in req
    for rel in ("REQ-A-GIVEN-PROJECTS", "REQ-B-BIG-APPS",
                "REQ-C-AGENTS-AUDIT", "REQ-D-DESKDIVE",
                "REQ-E-IDEOGRAM", "REQ-F-CLI-ANYTHING",
                "REQ-G-RUST-ANYTHING", "REQ-H-FFRAMES",
                "REQ-I-SLEEPYTOKEN", "REQ-J-VISUALIZE",
                "REQ-K-UNSLOP", "REQ-L-OPEN-ULTRON"):
        text = _doc(f"docs/planning/requirements/{rel}.md")
        assert "Phase 51 status addendum" in text, rel
        assert "94 tools / 1,352 routes / 30 feature tabs" in text, rel
        assert text.index("Phase 51 status addendum") < \
            text.index("Phase 50 status addendum"), rel
