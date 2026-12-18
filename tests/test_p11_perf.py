"""Phase 11 P11-PERF: measured performance wins, behaviour pinned.

Measured on base 3dd8df8e (see docs/planning/phase11/P11-PERF.md):
- SQLite NullPool opened a new aiosqlite connection per session
  (1.83 ms median connect+SELECT 1); a file-DB pool reuses
  connections (0.35 ms). In-memory DBs use StaticPool
  (P26-HARNESS: NullPool made every checkout a new empty
  database) and SANGAM_DB_POOL=0 is the file-DB kill switch.
- highlight.js was eager in index.html (127,489 B raw / 43,031 B
  gzipped of first load); it now lazy-loads on first code block
  (ensureHighlight, the KaTeX/Mermaid pattern), plain code as the
  fallback. First-load text: 507,125 B -> 462,045 B gzipped.
- Static gzip level 6 -> 9 (cached per file version):
  -2,685 B across the first-load text set.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


# --- DB pooling -------------------------------------------------------------

def test_sqlite_pool_kwargs_file_memory_and_kill_switch(monkeypatch):
    from backend.database import _sqlite_pool_kwargs
    from sqlalchemy.pool import NullPool, StaticPool

    monkeypatch.delenv("SANGAM_DB_POOL", raising=False)
    pooled = _sqlite_pool_kwargs("sqlite+aiosqlite:////tmp/x/sangam.db")
    assert pooled == {"pool_size": 5, "max_overflow": 10, "pool_timeout": 30}
    for memory_url in ("sqlite+aiosqlite://", "sqlite+aiosqlite:///:memory:",
                       "sqlite://", "sqlite+aiosqlite:///file::memory:?cache=shared"):
        # P26-HARNESS: StaticPool, not NullPool — NullPool gave every
        # checkout a different empty in-memory database.
        assert _sqlite_pool_kwargs(memory_url) == {"poolclass": StaticPool}, memory_url
    for off in ("0", "off", "null", "false", "no"):
        monkeypatch.setenv("SANGAM_DB_POOL", off)
        assert _sqlite_pool_kwargs(
            "sqlite+aiosqlite:////tmp/x/sangam.db") == {"poolclass": NullPool}
        # The kill switch must not resurrect the incoherent
        # NullPool in-memory mode.
        assert _sqlite_pool_kwargs(
            "sqlite+aiosqlite://") == {"poolclass": StaticPool}


def test_pooled_engine_reuses_connection_and_keeps_pragmas(tmp_path, monkeypatch):
    monkeypatch.delenv("SANGAM_DB_POOL", raising=False)
    from backend import database
    from sqlalchemy import text

    monkeypatch.setattr(
        database.settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path.as_posix()}/pool.db")
    database.reset_engine_for_testing()
    try:
        engine = database.get_engine()

        async def probe():
            ids = []
            for _ in range(3):
                async with engine.connect() as conn:
                    raw = await conn.get_raw_connection()
                    ids.append(id(raw.dbapi_connection))
                    fk = (await conn.execute(
                        text("PRAGMA foreign_keys"))).scalar()
                    assert fk == 1
            # Concurrent writers still all land (WAL + busy timeout).
            async with engine.begin() as conn:
                await conn.execute(text("CREATE TABLE t (x INTEGER)"))

            async def write(i):
                async with engine.begin() as conn:
                    await conn.execute(
                        text("INSERT INTO t VALUES (:x)"), {"x": i})

            await asyncio.gather(*[write(i) for i in range(20)])
            async with engine.connect() as conn:
                count = (await conn.execute(
                    text("SELECT COUNT(*) FROM t"))).scalar()
            return ids, count

        ids, count = asyncio.run(probe())
        assert len(set(ids)) == 1, f"connection not reused: {ids}"
        assert count == 20
    finally:
        database.reset_engine_for_testing()


# --- Lazy highlight.js ------------------------------------------------------

def test_highlight_lazy_and_eager_libs_unchanged():
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert "highlight.min.js" not in index
    assert "js/vendor/marked.min.js" in index
    assert "js/vendor/purify.min.js" in index
    markdown = (FRONTEND / "js/shared/markdown.js").read_text(encoding="utf-8")
    assert "export function ensureHighlight()" in markdown
    assert "js/vendor/highlight.min.js" in markdown
    assert "pendingHighlight" in markdown
    # Late highlighting must not flatten reader-chosen line numbers.
    assert "code-line" in markdown
    preview = (FRONTEND / "js/shared/artifact_preview.js").read_text(
        encoding="utf-8")
    assert "ensureHighlight" in preview
    assert (FRONTEND / "js/vendor/highlight.min.js").is_file()


def test_first_load_text_budget_and_wave1_assets_stay_lazy():
    """Static-graph first-load wire (gzip-9) stays under budget, and the
    wave-1 poster TTFs / artwork variants / office+palette JS add
    0 bytes to it."""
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
        for match in import_re.finditer(path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    names = {p.relative_to(FRONTEND).as_posix() for p in seen}
    for lazy in ("workflows", "spreadsheet", "slide_editor", "poster"):
        assert not any(lazy in name for name in names), lazy
    files = list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        # P12-PERF: generated FA subset on first load (full sheet lazy).
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # Measured 462,045 B after P11-PERF (507,125 B before, gzip-6 with
    # eager highlight.js). Budget leaves headroom for small features
    # while catching another eager vendor lib.
    assert total_gz < 480_000, total_gz
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert ".ttf" not in index and "assets/welcome/" not in index


# --- Static gzip level ------------------------------------------------------

def test_static_gzip_level_9_both_servers():
    backend = (ROOT / "mainfiles/backend/frontend_static.py").read_text(
        encoding="utf-8")
    launcher = (ROOT / "scripts/serve_frontend.py").read_text(
        encoding="utf-8")
    assert "compresslevel=9" in backend
    assert "compresslevel=9" in launcher
    assert "compresslevel=6" not in backend
    assert "compresslevel=6" not in launcher


def test_static_response_gzip_roundtrip_and_304():
    from backend.frontend_static import static_file_response

    resp = static_file_response("css/style.css", accept_encoding="gzip",
                                query_string="v=8")
    assert resp.status_code == 200
    assert resp.headers["content-encoding"] == "gzip"
    raw = (FRONTEND / "css/style.css").read_bytes()
    # FIX3-PERF: served CSS is comment-stripped before compression.
    from backend.frontend_static import strip_css_comments

    stripped = strip_css_comments(raw)
    assert gzip.decompress(resp.body) == stripped
    assert len(resp.body) == len(gzip.compress(stripped, compresslevel=9,
                                               mtime=0))
    again = static_file_response(
        "css/style.css", accept_encoding="gzip", query_string="v=8",
        if_none_match=resp.headers["etag"])
    assert again.status_code == 304
