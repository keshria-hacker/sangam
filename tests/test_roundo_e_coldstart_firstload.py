"""Round O lane E — cold-start import slice + first-load trim.

Reproduced on base 79dce22be (fresh subprocess, isolated env):
``import backend.main`` loaded backend.contracts (157 KB, only for
PaginationParams via eager chats routes), backend.rag (218 KB, via
api re-exports + chat-stream), backend.memory.store/extract/
retrieval and backend.summarizer (via chat-stream) before first
paint — even though backend.main's background warm-up already
loads memory.store + rag + contracts during welcome/sign-in.
974 modules, 188 tables, import CPU median 2.05 s on the loaded
shared VM (wall far noisier). First load 454,812/455,000 B gz
(188 B headroom): Design Studio / Code Agent / Image Studio tab
CSS sat in the render-blocking sheet though none of it matches
the first screen. The composer's lazy chunks (slash menu,
triggers, format toolbar, ghost) also failed silently.

Fixes: PaginationParams/paginate move to light backend.pagination
(contracts re-exports identical objects); api rag re-exports
resolve through the existing lazy __getattr__; chat-stream
memory/rag/summarizer names are call-time wrappers keeping the
historical patch points; the three tab CSS blocks plus their
equal-specificity later overrides move to deferred surfaces.css
in original relative order (chat-first .btn-danger/.file-chip-
thumb stay eager); composer chunk failure says so once, plainly.
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _first_load_gz() -> int:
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
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)


def test_cold_start_defers_heavy_first_chat_modules():
    code = (
        "import sys, backend.main\n"
        "heavy = ['backend.contracts', 'backend.rag',"
        " 'backend.memory.store', 'backend.memory.extract',"
        " 'backend.memory.retrieval', 'backend.summarizer']\n"
        "print([m for m in heavy if m in sys.modules])\n"
        "from backend.database import Base\n"
        "print(len(Base.metadata.tables))\n"
        # Everything still resolves, identical objects.
        "from backend.contracts import PaginationParams as ViaContracts\n"
        "from backend.pagination import PaginationParams\n"
        "assert ViaContracts is PaginationParams\n"
        "import backend.api as api\n"
        "from backend.rag import index_document, retrieve_relevant_chunks\n"
        "assert api.index_document is index_document\n"
        "assert api.retrieve_relevant_chunks is retrieve_relevant_chunks\n"
        "print('lazy-ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=180, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "[]", proc.stdout
    assert lines[1] == "192"  # base 189 (pin was stale) + RAA-F 3 tables, proc.stdout
    assert lines[-1] == "lazy-ok"


def test_pagination_clamps_never_422_or_500():
    from backend.pagination import PaginationParams, paginate

    assert PaginationParams(limit=0).limit == 1
    assert PaginationParams(limit=9999).limit == 200
    assert PaginationParams(limit="x").limit == 50
    assert PaginationParams(offset=-5).offset == 0
    assert PaginationParams(offset=10**23).offset == 100_000_000
    page = paginate([1, 2], 5, PaginationParams(limit=2, offset=2))
    assert page["pagination"] == {
        "total": 5, "limit": 2, "offset": 2, "has_more": True}


def test_chat_stream_wrappers_call_real_functions(monkeypatch):
    import asyncio

    from backend import rag
    from backend.api_routes import chat_stream_routes as csr

    monkeypatch.setattr(
        rag, "retrieve_relevant_chunks",
        lambda *a, **k: [("chunk", a, k)])
    assert csr.retrieve_relevant_chunks("q", ["f1"]) == [
        ("chunk", ("q", ["f1"]), {})]

    import backend.memory as memory

    async def fake_recall(*a, **k):
        return (["rec"], {"degraded": False})

    monkeypatch.setattr(memory, "recall_with_status", fake_recall)
    assert asyncio.run(csr.recall_with_status("hi")) == (
        ["rec"], {"degraded": False})


def test_tab_css_deferred_with_cascade_preserved():
    style = (_FE / "css/style.css").read_text(encoding="utf-8")
    surfaces = (_FE / "css/surfaces.css").read_text(encoding="utf-8")
    for selector in (".design-studio{display:grid",
                     ".ds-frame{display:block",
                     ".code-agent{display:flex",
                     ".ca-plan-card{",
                     ".image-studio{display:flex",
                     ".gallery-item-actions{",
                     ".image-detail{"):
        assert selector in surfaces, selector
        assert selector not in style, selector
    # Chat-first rules that sat between the moved blocks stay eager.
    assert ".btn-danger{" in style
    assert ".file-chip-thumb{" in style
    assert ".voice-caption{" in surfaces  # RAW-F: stale pin, deferred RAT-F
    # Equal-specificity overrides moved with the base, after it.
    assert surfaces.index(".design-studio{display:grid") < \
        surfaces.index(".design-studio{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)")
    assert surfaces.index(".ds-log{") < \
        surfaces.index(".ds-log{max-height:16rem;}")
    assert surfaces.index(".code-agent{display:flex") < \
        surfaces.index(".code-agent{max-width:75rem;}")
    assert surfaces.index(".image-avail-row{align-items:center") < \
        surfaces.index(".image-avail-row{min-height:2.4rem")
    assert ".ca-file-preview,.ca-map-out{background:transparent;" \
        in surfaces
    assert ".lib-skill-md{background:transparent;" in surfaces  # RAL-F: stale pin, deferred earlier


def test_first_load_real_headroom():
    # Was 454,812 (188 B headroom); reclaim is real, budget same.
    total = _first_load_gz()
    # RAA seam tree measured 453,390. RAC-F: colour-vision
    # pre-paint (+eager) offset by dropping teams/learn boot
    # imports and deferring print/analytics CSS — 454,374 merged.
    # Budget unchanged.
    assert total == 419_074, total  # RAW-F re-pin (budget 455,000, headroom 35,926 B)
    assert 455_000 - total >= 600  # 626 B headroom, budget unchanged


def test_composer_chunk_failure_is_plain_not_silent():
    chat = (_FE / "js/features/chat/chat.js").read_text(
        encoding="utf-8")
    assert "Some composer helpers could not load" in chat
    assert "Chat still works. Reload Sangam" in chat
    # Definition + slash/triggers/format/ghost catches.
    assert chat.count("warnComposerChunk") == 5
