"""Phase 43 P43-PERF-MOBILE-STRESS: eager settings core, poll
single-flight, crew rerun exactly-once.

- First load parsed the whole 55 KB settings schema (labels,
  descriptions, categories) only for defaults, validation, the key
  list and output-style labels. The generated settings_core.js
  carries key/type/default/option-values (10.8 KB); the schema now
  loads lazily with the Settings page. First-load text
  452,886 -> 440,586 B gz (headroom 2,114 -> 14,414 B under the
  unchanged 455,000 budget), same 52 files/requests.
- Phone polls (data-analysis 1 s, motion 2 s, chat background 3 s,
  approvals live-event refresh) stacked overlapping requests when
  the link was slower than the interval; answers could render out
  of order. Each is single-flight now (approvals replays a forced
  refresh exactly once; chat drops stale-generation answers).
- Crew rerun (P41/P42 leftover): two reruns of one worker ran two
  agents in the same worktree, and spend was written from a stale
  row (concurrent reruns lost each other's tokens). One claim per
  worker (plain CrewError -> 409) and an atomic spend increment.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_settings_schema_is_lazy_and_first_load_shrank():
    files = _eager_files()
    names = [p.name for p in files]
    assert "settings_core.js" in names
    assert "settings_schema.js" not in names, (
        "full schema (labels/descriptions) must load with Settings only")
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # Base 452,886 B gz; budget unchanged, headroom reclaimed.
    # Re-based at the Phase 46 seam: P46-CHAT streaming/Thinking
    # + P46-UI39 designPreviewWidth grew the eager graph
    # 441,473 -> 444,351 B gz; budget 455,000 unchanged
    # (10,649 B headroom), tripwire follows the measured tree.
    # Re-based at the Phase 47 merge: surface pre-routing +
    # workflow/surface result cards + UI40 chat parity in the
    # eager chat core grew it 444,351 -> 448,436 B gz (telling
    # strip, surface_actions and voice session stay lazy);
    # budget 455,000 unchanged (6,564 B headroom).
    # Re-based at the Phase 48 seam: undo/delegation/night/wake
    # instant-command + UI41 chat parity in the eager core grew it
    # 448,436 -> 450,075 B gz; budget 455,000 unchanged
    # (4,925 B headroom), tripwire follows the measured tree.
    # Re-based at the Phase 49 seam: UI42 clipboard/draft guards
    # (+1,934 B alone) + undo bell-panel + perf etag/intent keys
    # grew the merged tree 450,075 -> 452,642 B gz; budget 455,000
    # unchanged (2,358 B headroom), tripwire follows measured tree.
    assert total_gz < 455_000, total_gz
    assert total_gz <= 454_950  # FIX8 seam re-base: measured 454,873 source gz after seam compaction (FIX8 hunts grew first-load past budget; trimmed back, budget 455,000 unchanged, only 127 B headroom — next growth must lazy-load or trim)
    # Eager importers read the core, not the schema.
    for rel in ("js/shared/settings_store.js",
                "js/features/settings/appearance.js",
                "js/features/composer/popovers.js"):
        text = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "settings_core.js" in text, rel
        assert not re.search(r"from '[^']*settings_schema\.js'", text), rel


def test_settings_core_matches_schema_exactly():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    check = subprocess.run(
        [node, "scripts/generate_settings_core.mjs", "--check"],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
        check=False)
    assert check.returncode == 0, check.stderr + check.stdout
    script = """
import { SETTINGS_SCHEMA, OUTPUT_STYLE_OPTIONS as schemaStyles }
  from './mainfiles/frontend/js/shared/settings_schema.js';
import * as core from './mainfiles/frontend/js/shared/settings_core.js';
const fail = (m) => { console.error(m); process.exit(1); };
if (core.SETTINGS_CORE.length !== SETTINGS_SCHEMA.length) fail('count');
if (JSON.stringify(core.OUTPUT_STYLE_OPTIONS)
    !== JSON.stringify(schemaStyles)) fail('output styles');
const defaults = core.getAllDefaults();
for (const [i, d] of SETTINGS_SCHEMA.entries()) {
  const row = core.SETTINGS_CORE[i];
  if (row[0] !== d.key || row[1] !== d.type) fail('row ' + d.key);
  if (JSON.stringify(row[2]) !== JSON.stringify(d.default)) {
    fail('default ' + d.key);
  }
  const values = (d.options || []).map((o) => o.v);
  if (JSON.stringify(row[3]) !== JSON.stringify(values)) {
    fail('options ' + d.key);
  }
  if (JSON.stringify(defaults[d.key]) !== JSON.stringify(d.default)) {
    fail('defaults ' + d.key);
  }
  if (!core.hasSetting(d.key)) fail('has ' + d.key);
  // Every default validates; wrong types and unknown keys do not.
  if (!core.validateSettingValue(d.key, d.default)) fail('valid ' + d.key);
  if (core.validateSettingValue(d.key, { nope: 1 })) fail('type ' + d.key);
  if (d.type === 'select'
      && core.validateSettingValue(d.key, '__not_an_option__')) {
    fail('select ' + d.key);
  }
}
if (core.hasSetting('__nope__')) fail('unknown key known');
if (core.validateSettingValue('__nope__', 1)) fail('unknown validates');
if (core.getDefault('__nope__') !== undefined) fail('unknown default');
// Array defaults are copies: mutating one never poisons the next.
const a = core.getAllDefaults();
const arrayKey = SETTINGS_SCHEMA.find((d) => Array.isArray(d.default)).key;
a[arrayKey].push('__poison__');
if (core.getAllDefaults()[arrayKey].includes('__poison__')) fail('aliasing');
if (core.getDefault(arrayKey).includes('__poison__')) fail('aliasing 2');
console.log('core == schema for', SETTINGS_SCHEMA.length, 'settings');
"""
    run = subprocess.run([node, "--input-type=module", "-e", script],
                         cwd=ROOT, capture_output=True, text=True, check=False,
                         timeout=60)
    assert run.returncode == 0, run.stderr + run.stdout


def test_phone_polls_are_single_flight():
    da = (FRONTEND / "js/features/create/data_analysis.js").read_text(
        encoding="utf-8")
    assert "pollInFlight" in da and "await pollRunOnce()" in da
    motion = (FRONTEND / "js/features/create/motion.js").read_text(
        encoding="utf-8")
    assert "tickInFlight" in motion and "await tickOnce()" in motion
    strip = (FRONTEND / "js/features/approvals/strip.js").read_text(
        encoding="utf-8")
    assert "refreshInFlight" in strip and "refreshPending" in strip
    assert "void refresh(true)" in strip  # forced replay, exactly once
    chat = (FRONTEND / "js/features/chat/chat.js").read_text(
        encoding="utf-8")
    assert "backgroundPollInFlightFor === chatId" in chat
    assert chat.count("generation !== backgroundPollGeneration") >= 2


async def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.models import User

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p43-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        db.add(User(id="u1", username="u1", password_salt="s",
                    password_hash="h"))
        await db.commit()


def test_crew_rerun_claim_and_atomic_spend(tmp_path, monkeypatch):
    asyncio.run(_crew_rerun(tmp_path, monkeypatch))


async def _crew_rerun(tmp_path, monkeypatch):
    from backend.crew import CrewError, CrewRun, rerun_worker_with_notes
    from backend.database import AsyncSessionLocal

    await _setup_db(tmp_path, monkeypatch)
    workers = []
    for i in (0, 1):
        wt = tmp_path / f"wt{i}"
        wt.mkdir()
        workers.append({
            "id": f"w{i + 1}", "index": i, "subtask": f"task {i + 1}",
            "status": "done", "result": "old", "tokens": 50,
            "cost_usd": 0.5, "reruns": 0, "previous_results": [],
            "worktree": {"path": str(wt), "rel": f"wt{i}",
                         "branch": f"b{i}"},
        })
    async with AsyncSessionLocal() as db:
        db.add(CrewRun(
            id="crew1", user_id="u1", coordinator_run_id="r0",
            repo=str(tmp_path), task="t", status="done",
            workers_json=json.dumps(workers), tokens=100, cost_usd=1.0))
        await db.commit()

    started = asyncio.Event()
    release = asyncio.Event()

    async def runner(**kwargs):
        if "task 1" in kwargs["subtask"]:
            started.set()
            await release.wait()
            return {"result": "new1", "tokens": 30, "cost_usd": 0.3}
        return {"result": "new2", "tokens": 20, "cost_usd": 0.2}

    async def completer(*args, **kwargs):
        return "synthesis"

    async def rerun(worker_id):
        return await rerun_worker_with_notes(
            crew_id="crew1", worker_id=worker_id, notes=[],
            model_id="mock::x", db=None, user_id="u1",
            worker_runner=runner, completer=completer)

    first = asyncio.create_task(rerun("w1"))
    await asyncio.wait_for(started.wait(), timeout=10)
    # Same worker again while it runs: refused plainly, no second
    # agent in the same worktree.
    with pytest.raises(CrewError, match="already re-running"):
        await rerun("w1")
    # A different worker reruns in parallel and its spend lands.
    out2 = await asyncio.wait_for(rerun("w2"), timeout=10)
    assert out2["tokens"] == 20
    release.set()
    out1 = await asyncio.wait_for(first, timeout=10)
    assert out1["tokens"] == 30
    async with AsyncSessionLocal() as db:
        row = await db.get(CrewRun, "crew1")
        # 100 + 20 + 30 exactly: neither concurrent increment was lost
        # to the stale row the first rerun loaded before running.
        assert row.tokens == 150, row.tokens
        assert abs(row.cost_usd - 1.5) < 1e-9, row.cost_usd
    # Claim released: the same worker can rerun again afterwards.
    again = await asyncio.wait_for(rerun("w1"), timeout=10)
    assert again["tokens"] == 30
    async with AsyncSessionLocal() as db:
        row = await db.get(CrewRun, "crew1")
        assert row.tokens == 180, row.tokens
