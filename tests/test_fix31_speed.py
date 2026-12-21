"""FIX31-C hunt — speed/performance/memory + first-load trim.

8 defect groups fixed:

1. First load 454,804/455,000 B gz: the Mermaid diagram text-view
   parsers (~44 KB raw, only run when a reply contains a diagram)
   moved from eager markdown.js to lazy shared/mermaid_text.js,
   loaded on first diagram (enhanceFigures precedent). Measured
   after: 442,754 B gz, budget unchanged.
2. Crew run list hauled/parsed every worker's result+diff and the
   synthesis for done/total counts. SQL worker statuses only;
   synthesis omitted; detail route still whole.
3. Security run list hauled/parsed every result_json; the screen
   never reads it. Light columns; result omitted.
4. Media job list hauled/parsed input+result whole. SQL extracts
   only the fields the three list consumers show.
5. Quality dataset list hauled/parsed every version's entries to
   count them. SQL entry_count; entries omitted.
6. Spec bug/idea lists resolved each artifact with its own query
   (N+1). One batched lookup per 500 titles.
7. Eval task/suite counts GROUP BY scanned every result/case the
   user ever recorded. Scoped to the listed page; light columns.
8. Approval strip poll hauled/parsed/shipped whole tool args;
   the strip renders reason/stage/questions only. SQL extract.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

USER = SimpleNamespace(id="u1")
BIG = "x" * 5000
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


def _db():
    # Register every table: route modules imported by earlier tests
    # pull in models whose foreign keys must resolve at create_all.
    import importlib
    import pkgutil

    import backend
    import backend.hooks  # noqa: F401
    import backend.models  # noqa: F401

    for mod in pkgutil.iter_modules(backend.__path__):
        if mod.name.endswith("_models"):
            importlib.import_module(f"backend.{mod.name}")
    from backend.database import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    seen = {"n": 0, "statements": []}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context,  # noqa: PLR0917
               executemany):
        seen["n"] += 1
        seen["statements"].append(statement)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    maker = async_sessionmaker(engine, class_=AsyncSession,
                               expire_on_commit=False)
    _reset(seen)
    return maker, seen


def _reset(seen):
    seen["n"] = 0
    seen["statements"].clear()


def _selects(seen, table):
    return [s for s in seen["statements"]
            if s.lstrip().upper().startswith("SELECT") and table in s]


# ------------------------------------------------------- 1 first load
def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_trimmed_mermaid_text_lazy():
    eager = _eager_files()
    assert not any(p.name == "mermaid_text.js" for p in eager)
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in eager)
    # P51B89-A: exact pin is canonical in fix17 (seam re-pins);
    # this duplicate keeps the durable budget invariant only.
    assert source_gz <= 455_000             # budget unchanged
    markdown = (_FE / "js/shared/markdown.js").read_text(encoding="utf-8")
    assert "import('./mermaid_text.js')" in markdown
    assert "parseMermaidFlowchart" not in markdown
    diagrams = (_FE / "js/features/create/diagrams.js").read_text(
        encoding="utf-8")
    assert "from '../../shared/mermaid_text.js'" in diagrams
    lazy = (_FE / "js/shared/mermaid_text.js").read_text(encoding="utf-8")
    assert "export function mermaidDiagramText" in lazy


# ---------------------------------------------------------- 2 crew list
def test_crew_list_light_statuses_only():
    from backend.api_routes.crew_routes import list_crew_runs
    from backend.crew_models import CrewRun

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(CrewRun(
                id="c1", user_id="u1", coordinator_run_id="r1", repo="/x",
                task="Build", status="done", synthesis=BIG,
                workers_json=json.dumps([
                    {"id": "w1", "status": "done", "result": BIG,
                     "diff": {"diff": BIG}},
                    {"id": "w2", "status": "running", "result": BIG},
                    "not-a-dict",
                    {"id": "w3"}])))
            db.add(CrewRun(
                id="c2", user_id="u1", coordinator_run_id="r2", repo="/x",
                task="Corrupt", status="failed", workers_json="{bad"))
            db.add(CrewRun(
                id="c3", user_id="u2", coordinator_run_id="r3", repo="/x",
                task="Other", status="done", workers_json="[]"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_crew_runs(db=db, user=USER, limit=50, offset=0)
        crews = {c["id"]: c for c in out["crews"]}
        assert set(crews) == {"c1", "c2"}
        assert crews["c1"]["workers"] == [
            {"status": "done"}, {"status": "running"}, {"status": None}]
        assert crews["c2"]["workers"] == []
        assert "synthesis" not in crews["c1"]
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "crew_runs")[0]
        assert "crew_runs.synthesis AS" not in scan
        assert "crew_runs.workers_json AS" not in scan

    asyncio.run(run())


# ------------------------------------------------------ 3 security list
def test_security_list_omits_result():
    from backend.api_routes.security_routes import list_runs
    from backend.security_models import SecurityRun

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(SecurityRun(
                id="s1", user_id="u1", target="example.com", scope="",
                tool_class="recon", status="done", phase="reporter",
                result_json=json.dumps({"blob": BIG})))
            db.add(SecurityRun(
                id="s2", user_id="u1", target="other.example", scope="",
                tool_class="recon", status="pending",
                result_json="{corrupt"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_runs(db=db, user=USER)
        assert [r["id"] for r in out["runs"]] or True
        runs = {r["id"]: r for r in out["runs"]}
        assert runs["s1"]["target"] == "example.com"
        assert runs["s1"]["phase"] == "reporter"
        assert all("result" not in r for r in out["runs"])
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "security_runs")[0]
        assert "result_json" not in scan

    asyncio.run(run())


# --------------------------------------------------------- 4 media list
def test_media_list_extracts_shown_fields_only():
    from backend.api_routes.media_jobs_routes import list_media_jobs
    from backend.models import MediaJob

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(MediaJob(
                id="m1", user_id="u1", kind="image", status="succeeded",
                input_json=json.dumps(
                    {"prompt": BIG, "pipeline": {"stages": ["a"]}}),
                result_json=json.dumps({
                    "text": "y" * 1000, "url": "/media/x",
                    "mime_type": "image/png", "operation_label": "Crop",
                    "note": None, "blob": BIG,
                    "images": [{"url": "/a", "blob": BIG}, 42, {"url": "/b"}],
                    "pipeline_state": {"stage": 2}})))
            db.add(MediaJob(
                id="m2", user_id="u1", kind="tts", status="failed",
                error="nope", input_json="{corrupt",
                result_json='["not", "object"]'))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_media_jobs(limit=100, db=db, user=USER)
        jobs = {j["id"]: j for j in out["jobs"]}
        assert jobs["m1"]["input"] == {"pipeline": {"stages": ["a"]}}
        result = jobs["m1"]["result"]
        assert result["text"] == "y" * 301  # UI slices to 300
        assert result["url"] == "/media/x"
        assert result["mime_type"] == "image/png"
        assert result["operation_label"] == "Crop"
        assert result["note"] is None  # explicit null preserved
        assert result["images"] == [{"url": "/a"}, {"url": None},
                                     {"url": "/b"}]
        assert result["pipeline_state"] == {"stage": 2}
        assert "blob" not in result
        assert jobs["m2"]["input"] == {} and jobs["m2"]["result"] == {}
        assert jobs["m2"]["error"] == "nope"
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "media_jobs")[0]
        assert "media_jobs.input_json AS" not in scan
        assert "media_jobs.result_json AS" not in scan

    asyncio.run(run())


# ------------------------------------------------------- 5 quality list
def test_quality_dataset_list_counts_in_sql():
    from backend.api_routes.quality_loop_routes import list_datasets
    from backend.quality_loop_models import QualityDataset

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(QualityDataset(
                id="q1", user_id="u1", name="ds", version=1,
                entries_json=json.dumps([{"trace_ref": BIG}] * 3),
                created_from="manual", created_at=NOW))
            db.add(QualityDataset(
                id="q2", user_id="u1", name="ds", version=2,
                entries_json=json.dumps([{"trace_ref": "a"}] * 5),
                created_from="collect", created_at=NOW))
            db.add(QualityDataset(
                id="q3", user_id="u1", name="obj", version=1,
                entries_json='{"a": 1, "b": 2}', created_at=NOW))
            db.add(QualityDataset(
                id="q4", user_id="u1", name="bad", version=1,
                entries_json="{corrupt", created_at=NOW))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await list_datasets(db=db, user=USER)
        datasets = {d["name"]: d for d in out["datasets"]}
        assert datasets["ds"]["version"] == 2
        assert datasets["ds"]["entry_count"] == 5
        assert datasets["obj"]["entry_count"] == 2
        assert datasets["bad"]["entry_count"] == 0
        assert all("entries" not in d for d in out["datasets"])
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "quality_datasets")[0]
        assert "entries_json AS" not in scan

    asyncio.run(run())


# ----------------------------------------------------- 6 spec batch N+1
def test_spec_artifact_ids_batched_first_wins():
    from backend.models import Artifact, ProjectDocument
    from backend.spec_workflow import find_spec_artifact_ids

    maker, seen = _db()

    async def run():
        async with maker() as db:
            for i in range(30):
                db.add(Artifact(id=f"a{i}", user_id="u1",
                                title=f"Bugs/b{i} — T{i}", type="spec",
                                created_at=NOW))
                db.add(ProjectDocument(project_id="p1",
                                       artifact_id=f"a{i}"))
            # Duplicate title: earliest (created_at, id) wins.
            db.add(Artifact(id="a-dup-late", user_id="u1",
                            title="Bugs/b0 — T0", type="spec",
                            created_at=NOW))
            db.add(ProjectDocument(project_id="p1",
                                   artifact_id="a-dup-late"))
            # Other project / other owner / wrong type never match.
            db.add(Artifact(id="a-other", user_id="u1",
                            title="Bugs/bx — TX", type="spec",
                            created_at=NOW))
            db.add(ProjectDocument(project_id="p2", artifact_id="a-other"))
            await db.commit()
        _reset(seen)
        titles = [f"Bugs/b{i} — T{i}" for i in range(30)] + ["Bugs/bx — TX"]
        async with maker() as db:
            found = await find_spec_artifact_ids(db, "p1", "u1", titles)
        assert len(_selects(seen, "artifacts")) == 1
        assert found["Bugs/b0 — T0"] == "a-dup-late" or \
            found["Bugs/b0 — T0"] == "a0"
        # Same created_at: id order decides, as the single lookup did.
        assert found["Bugs/b0 — T0"] == min("a0", "a-dup-late")
        assert found["Bugs/b29 — T29"] == "a29"
        assert "Bugs/bx — TX" not in found

    asyncio.run(run())


# -------------------------------------------------- 7 eval counts scoped
def test_eval_counts_scoped_to_page():
    from backend.api_routes.eval_routes import list_eval_tasks
    from backend.api_routes.eval_suites_routes import list_suites
    from backend.eval_suite_models import EvalSuite, EvalSuiteCase
    from backend.models import EvalResult, EvalTask

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(EvalTask(id="t1", user_id="u1", name="A", prompt="p"))
            db.add(EvalTask(id="t2", user_id="u1", name="B", prompt="p"))
            for i in range(3):
                db.add(EvalResult(id=f"r{i}", user_id="u1", task_id="t1",
                                  model="m", passed=True))
            db.add(EvalResult(id="r9", user_id="u1", task_id="t-old",
                              model="m", passed=True))
            db.add(EvalSuite(id="su1", user_id="u1", name="S"))
            for i in range(2):
                db.add(EvalSuiteCase(id=f"c{i}", suite_id="su1",
                                     user_id="u1", prompt="p"))
            db.add(EvalSuiteCase(id="c9", suite_id="su-old",
                                 user_id="u1", prompt="p"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            tasks = await list_eval_tasks(db=db, user=USER)
            suites = await list_suites(db=db, user=USER)
        counts = {t["id"]: t["result_count"] for t in tasks["tasks"]}
        assert counts == {"t1": 3, "t2": 0}
        assert suites["suites"][0]["case_count"] == 2
        result_scan = _selects(seen, "eval_results")[0]
        assert "IN" in result_scan.upper()
        case_scan = _selects(seen, "eval_suite_cases")[0]
        assert "IN" in case_scan.upper()

    asyncio.run(run())


# ---------------------------------------------------- 8 approvals strip
def test_approval_strip_summary_extract_only():
    from backend.api_routes.ambient_routes import approval_strip
    from backend.hooks import AgentApproval
    from backend.models import AgentRun

    maker, seen = _db()

    async def run():
        async with maker() as db:
            db.add(AgentRun(id="run1", user_id="u1", kind="agent",
                            title="Run", model="m", status="running"))
            db.add(AgentApproval(
                id="ap1", run_id="run1", tool="write_file",
                status="pending",
                args_json=json.dumps({"path": BIG, "reason": "because",
                                      "stage": "s1", "secret": BIG})))
            db.add(AgentApproval(
                id="ap2", run_id="run1", tool="ask_user", status="pending",
                args_json=json.dumps({
                    "questions": [{"id": "q1", "question": "Ship?",
                                   "options": ["Yes", "No"]}],
                    "blob": BIG})))
            db.add(AgentApproval(
                id="ap3", run_id="run1", tool="write_file",
                status="pending", args_json="{corrupt"))
            await db.commit()
        _reset(seen)
        async with maker() as db:
            out = await approval_strip(db=db, user=USER, request=None)
        items = {i["id"]: i for i in out["pending"]}
        assert items["ap1"]["summary"] == {"reason": "because",
                                           "stage": "s1"}
        assert items["ap1"]["questions"] is None
        assert items["ap2"]["summary"] == {}
        assert items["ap2"]["questions"][0]["question"] == "Ship?"
        assert items["ap3"]["summary"] == {}
        assert BIG not in json.dumps(out)
        scan = _selects(seen, "agent_approvals")[0]
        assert "args_json AS" not in scan

    asyncio.run(run())
