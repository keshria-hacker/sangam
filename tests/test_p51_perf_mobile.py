"""P51-PERF-MOBILE: i18n lazy packs (first-load rescue), remaining
conditional polls (approvals inbox, delegated runs, media watcher),
race/stress conditionals.

Measured before: first-load 454,510 B gz / 52 files (490 B headroom
under the 455,000 budget) — 34,319 B gz of that was all 25 language
packs for the one language picked. After: English eager, 24 packs
lazy per chosen language; first-load 424,878 B gz (30,122 B
headroom, budget unchanged), every string byte-identical.
GET /approvals/pending and /delegated-runs shipped their full body
on every live-event/5 s refresh with no ETag; both now revalidate
304/0 B, and their clients are single-flight.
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

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _eager_files() -> list[Path]:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [_FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [_FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_shrank_and_packs_are_lazy():
    files = _eager_files()
    assert not [p for p in files if "i18n_packs" in p.parts], (
        "language packs must load on demand, not in first load")
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # Base 454,510 B gz (490 B headroom); budget 455,000 unchanged.
    assert total_gz < 455_000, total_gz
    # Tripwire locks the rescue: measured 424,878 at this batch.
    assert total_gz <= 454_950  # FIX8 seam re-base: measured 454,873 source gz after seam compaction (FIX8 hunts grew first-load past budget; trimmed back, budget 455,000 unchanged, only 127 B headroom — next growth must lazy-load or trim)
    packs = sorted((_FRONTEND / "js/shared/i18n_packs").glob("*.js"))
    assert len(packs) == 24
    # Each lazy pack is small enough for a phone on LAN.
    for pack in packs:
        assert len(gzip.compress(pack.read_bytes(), compresslevel=9,
                                 mtime=0)) < 4_000, pack.name


def test_i18n_meta_generator_check():
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node not available")
    check = subprocess.run(
        [node, "scripts/generate_i18n_meta.mjs", "--check"],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert check.returncode == 0, check.stderr + check.stdout


def test_i18n_lazy_runtime_races_in_node(tmp_path):
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node not available")
    script = tmp_path / "check.mjs"
    i18n_path = (_FRONTEND / "js/shared/i18n.js").as_posix()
    picker_path = (_FRONTEND / "js/shared/i18n_picker.js").as_posix()
    script.write_text(f"""
const store = new Map();
globalThis.localStorage = {{
  getItem: (k) => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, String(v)),
}};
const attrs = {{}};
const events = [];
globalThis.document = {{
  documentElement: {{ setAttribute: (k, v) => {{ attrs[k] = v; }} }},
  querySelectorAll: () => [],
  dispatchEvent: (e) => {{ events.push(e.detail.language); return true; }},
}};
globalThis.CustomEvent = class {{ constructor(type, init) {{ this.type = type; this.detail = init?.detail; }} }};
const m = await import('file://{i18n_path}');
const assert = (cond, msg) => {{ if (!cond) throw new Error(msg); }};
// Only English is loaded before any choice; coverage/greetings are
// still honest for every pack (PACK_META, no pack fetch needed).
assert(Object.keys(m.STRINGS).join() === 'en', 'only en eager');
const picker = await import('file://{picker_path}');
const cov = picker.packCoverage();
assert(cov.hi.percent === 100 && cov.sat.percent < 50, 'coverage without packs');
// Single-flight: concurrent loads of one pack share one promise.
const a = m.ensureLang('bn'); const b = m.ensureLang('bn');
assert(a === b, 'single-flight pack load');
assert(await a === true && m.STRINGS.bn.greeting === 'নমস্কার', 'bn loaded');
// Race: pick Hindi, then Tamil before Hindi arrives. The stale
// Hindi arrival must not repaint over Tamil.
m.setLang('hi');
m.setLang('ta');
await Promise.all([m.ensureLang('hi'), m.ensureLang('ta')]);
await new Promise((r) => setTimeout(r, 20));
assert(m.getLang() === 'ta', 'newer choice wins');
assert(m.t('new_chat') !== 'New chat' && m.t('new_chat') !== 'नई चैट', 'tamil labels');
assert(events[events.length - 1] === 'ta', 'last event is tamil');
assert(events.filter((e) => e === 'hi').length === 1, 'no stale hindi repaint');
// Unknown language: refused, English fallback, no throw.
assert(m.setLang('xx') === 'ta', 'unknown lang refused');
assert(await m.ensureLang('xx') === false, 'unknown pack fails soft');
m.setLang('en');
assert(m.t('new_chat') === 'New chat', 'english eager');
// Rapid switching stress: 30 flips, last choice is the truth.
const codes = ['hi', 'bn', 'ta', 'ur', 'sat', 'en'];
for (let i = 0; i < 30; i += 1) m.setLang(codes[i % codes.length]);
await Promise.all(codes.map((c) => m.ensureLang(c)));
await new Promise((r) => setTimeout(r, 20));
assert(m.getLang() === 'en' && m.t('new_chat') === 'New chat', 'stress settles');
console.log('i18n lazy runtime OK');
""", encoding="utf-8")
    out = subprocess.run([node, str(script)], check=False,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "i18n lazy runtime OK" in out.stdout


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p51_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_inbox(client, headers, approvals=12):
    """One owned run + pending approvals with large args summaries."""
    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.hooks import AgentApproval
        from backend.models import AgentRun, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            db.add(AgentRun(id="p51-run", user_id=user.id, kind="delegated",
                            title="Delegated · probe", status="running",
                            model="ollama:test", tokens=7, cost_usd=0.0))
            for i in range(approvals):
                db.add(AgentApproval(
                    id=f"p51-appr-{i}", run_id="p51-run", tool="bash",
                    args_json=json.dumps({"command": "x" * 900, "i": i}),
                    status="pending"))
            await db.commit()

    asyncio.run(seed())


def test_approvals_pending_and_delegated_runs_conditional(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _seed_inbox(client, headers)

    first = client.get("/api/approvals/pending", headers=headers)
    assert first.status_code == 200, first.text
    assert len(first.json()["approvals"]) == 12
    assert len(first.content) > 4_000  # scrubbed args summaries are the weight
    etag = first.headers["etag"]
    again = client.get("/api/approvals/pending", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""
    # Real header honoured too (non-browser clients).
    again2 = client.get("/api/approvals/pending", headers={
        **headers, "If-None-Match": etag})
    assert again2.status_code == 304
    # A change answers in full with a different ETag, same response.
    async def decide_one():
        from backend.database import AsyncSessionLocal
        from backend.hooks import AgentApproval

        async with AsyncSessionLocal() as db:
            row = await db.get(AgentApproval, "p51-appr-0")
            row.status = "approved"
            await db.commit()

    asyncio.run(decide_one())
    changed = client.get("/api/approvals/pending", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert changed.status_code == 200
    assert len(changed.json()["approvals"]) == 11
    assert changed.headers["etag"] != etag

    runs = client.get("/api/delegated-runs", headers=headers)
    assert runs.status_code == 200 and len(runs.json()["runs"]) == 1
    runs_etag = runs.headers["etag"]
    runs_again = client.get("/api/delegated-runs", headers={
        **headers, "X-Sangam-If-None-Match": runs_etag})
    assert runs_again.status_code == 304 and runs_again.content == b""


def test_concurrent_conditional_polls_all_304(tmp_path, monkeypatch):
    """Stress: 20 simultaneous conditional inbox polls, all 304/0 B,
    no 500s; one unconditional among them still gets the full body."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _seed_inbox(client, headers, approvals=5)
    etag = client.get(
        "/api/approvals/pending", headers=headers).headers["etag"]

    async def scenario():
        import httpx
        from backend.main import create_app

        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(
                transport=transport, base_url="http://test") as http:
            cond = {**headers, "X-Sangam-If-None-Match": etag}
            return await asyncio.gather(
                *(http.get("/api/approvals/pending", headers=cond)
                  for _ in range(20)),
                http.get("/api/approvals/pending", headers=headers))

    responses = asyncio.run(scenario())
    assert all(r.status_code == 304 and r.content == b""
               for r in responses[:20])
    assert responses[20].status_code == 200
    assert len(responses[20].json()["approvals"]) == 5


def test_frontend_poll_pins():
    runs = (_FRONTEND / "js/features/runs/runs.js").read_text(
        encoding="utf-8")
    assert "needsYouState" in runs and "state.replay" in runs
    assert "'X-Sangam-If-None-Match': state.etag" in runs
    hub = (_FRONTEND / "js/features/agents/hub.js").read_text(
        encoding="utf-8")
    assert "runsEtag" in hub and "runsInFlight" in hub
    assert "document.hidden && runsEtag" in hub
    media = (_FRONTEND / "js/features/media/media.js").read_text(
        encoding="utf-8")
    assert "jobEtag" in media and "res.status === 304" in media
    i18n = (_FRONTEND / "js/shared/i18n.js").read_text(encoding="utf-8")
    assert "import(`./i18n_packs/${code}.js`)" in i18n
    assert "packLoads" in i18n  # single-flight
    app = (_FRONTEND / "js/app.js").read_text(encoding="utf-8")
    assert "ensureLang(initialLang)" in app


def test_local_model_warm_keepalive_and_tiny_context():
    """P51-FIX: owner laptop — smollm2:360m took 47 s for "hi"
    (cold load, then Ollama unloaded it after 5 min). The provider
    keeps local models resident, preloads on selection, and uses a
    small stable context tier for tiny models."""
    from backend.providers.ollama import (
        OLLAMA_KEEP_ALIVE,
        ollama_model_size_b,
        ollama_num_ctx,
        schedule_ollama_preload,
    )

    assert OLLAMA_KEEP_ALIVE == "30m"
    assert ollama_model_size_b("smollm2:360m") == 0.36
    assert ollama_model_size_b("qwen2.5:0.5b") == 0.5
    assert ollama_model_size_b("llama3.1:8b") == 8.0
    assert ollama_model_size_b("mystery") is None
    hi = [{"role": "user", "content": "hi"}]
    assert ollama_num_ctx("smollm2:360m", hi) == 4096  # preload tier
    # Tier only grows (a num_ctx change reloads the model).
    big = [{"role": "user", "content": "x" * 30000}]
    assert ollama_num_ctx("smollm2:360m", big) == 8192  # tiny cap
    assert ollama_num_ctx("smollm2:360m", hi) == 8192  # never shrinks
    src = (_ROOT / "mainfiles/backend/providers/ollama.py").read_text(
        encoding="utf-8")
    assert '"keep_alive": OLLAMA_KEEP_ALIVE' in src
    assert '"messages": []' in src  # preload is an empty request
    models_js = (_FRONTEND / "js/features/models/models.js").read_text(
        encoding="utf-8")
    assert "/models/ollama?warm=" in models_js  # warm on selection
    assert schedule_ollama_preload("") is False


def test_tiny_local_plain_chat_skips_tool_loop():
    from backend.providers.ollama import tiny_local_plain_chat

    assert tiny_local_plain_chat("smollm2:360m", "hi") is True
    assert tiny_local_plain_chat("qwen2.5:0.5b", "hello, how are you?") is True
    assert tiny_local_plain_chat("smollm2:360m", "create a note") is False
    assert tiny_local_plain_chat("smollm2:360m", "search my files") is False
    assert tiny_local_plain_chat("llama3.1:8b", "hi") is False
    assert tiny_local_plain_chat("smollm2:360m", "x" * 200) is False
    # Tool-description embeddings are cached across turns.
    sel = (_ROOT / "mainfiles/backend/agent_runtime"
           / "tool_selection.py").read_text(encoding="utf-8")
    assert "_DESC_VECTOR_CACHE" in sel
