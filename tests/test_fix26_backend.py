"""FIX26-B hunt — backend speed/performance/memory.

6 defect groups fixed:

1. RAG retrieval (embedding + Chroma + BM25 tokenize/rerank) ran
   inline on the event loop in chat streaming, knowledge search
   (all modes + retry), notebook source text, workflow
   retrieve/knowledge_search nodes and scoped lessons — one search
   froze every other chat/phone poll. Now ``asyncio.to_thread``.
2. Persona registry re-read + YAML-parsed every persona file per
   call (~83 ms for the bundled 13, sync on the loop). Now a
   fingerprint-keyed bounded cache returning copies.
3. Workspace tree scans (ponytail reuse/debt, minimalism shortcut
   ledger, code_lsp) materialised ``sorted(rglob("*"))`` over the
   whole tree incl. venv/node_modules/.git and read candidates
   whole; minimalism's skip set missed .venv-linux entirely.
   code_lsp definitions kept AST-parsing after the result cap.
4. docs_symbol_links rebuilt sorted(names) per doc and ran one
   regex search per symbol per doc over 200k chars.
5. Skill registry singleton construction/reload raced across
   threads; SKILL.md parse retained unbounded bodies; registry
   refresh + pack listing ran disk work on the event loop.
6. First load 454,054 B gz (budget 455,000): the LAN http banner
   module was eager though it can only show on non-loopback http.
   Lazy behind a superset guard; 453,020 B gz.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "mainfiles" / "backend"
FE = ROOT / "mainfiles" / "frontend"


# ------------------------------------------------- 1 RAG off the loop
def test_workflow_retrieve_node_runs_off_event_loop(monkeypatch):
    import backend.rag_visibility as visibility
    from backend import rag
    from backend.workflows import _run_node

    seen = {}

    def fake_retrieve(query, file_ids, top_k=5):
        seen["thread"] = threading.get_ident()
        return [{"citation": {"file_id": file_ids[0], "excerpt": query}}]

    async def fake_visible(db, user_id, file_ids):
        return list(file_ids)

    monkeypatch.setattr(rag, "retrieve_hybrid_chunks", fake_retrieve)
    monkeypatch.setattr(visibility, "rag_visible_file_ids", fake_visible)
    node = {"id": "n1", "type": "retrieve",
            "config": {"query": "zebra", "file_ids": ["f1"], "top_k": 3}}
    out = asyncio.run(_run_node(node, {}, {}, db=object(), user_id="u1"))
    assert out == [{"file_id": "f1", "excerpt": "zebra"}]
    assert seen["thread"] != threading.get_ident()


def test_rag_call_sites_use_to_thread():
    sites = {
        "api_routes/chat_stream_routes.py": "retrieve_corrective_chunks",
        "api_routes/knowledge_routes.py": "retrieve_multimodal_chunks",
        "api_routes/notebooks_routes.py": "retrieve_relevant_chunks",
        "workflows.py": "retrieve_hybrid_chunks",
        "learn/classroom.py": "retrieve_scoped_context",
    }
    for rel, fn in sites.items():
        text = (BACKEND / rel).read_text(encoding="utf-8")
        assert "to_thread(\n" in text and fn in text, rel
        # No bare inline call remains (definition/import lines aside).
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith((f"{fn}(", f"chunks = {fn}(",
                                    f"results = {fn}(",
                                    f"retried = {fn}(",
                                    f"sources = {fn}(",
                                    f"_corrective = {fn}(")):
                raise AssertionError(f"{rel}: inline {fn}: {line}")


# ------------------------------------------------- 2 persona cache
def _write_persona(root: Path, slug: str, name: str) -> Path:
    division = root / "eng"
    division.mkdir(parents=True, exist_ok=True)
    path = division / f"{slug}.md"
    path.write_text(
        "---\n"
        f"name: {name}\n"
        "description: d\n"
        "division: eng\n"
        "role: r\n"
        "method: m\n"
        "tags: [x]\n"
        "---\n"
        "body text\n", encoding="utf-8")
    return path


def test_persona_cache_fresh_copies_and_bounded(tmp_path):
    from backend import persona_registry as pr

    path = _write_persona(tmp_path, "coder", "Coder")
    first = pr.load_personas(tmp_path)
    assert first["coder"].name == "Coder"
    # Caller mutation cannot poison the cache.
    first["coder"].tags.append("POISON")
    first["coder"].name = "Hacked"
    second = pr.load_personas(tmp_path)
    assert second["coder"].name == "Coder"
    assert "POISON" not in second["coder"].tags
    # An edit (size change) is picked up on the next call.
    path.write_text(path.read_text(encoding="utf-8").replace(
        "name: Coder", "name: Coder Two"), encoding="utf-8")
    assert pr.load_personas(tmp_path)["coder"].name == "Coder Two"
    # A new file is picked up too.
    _write_persona(tmp_path, "reviewer", "Reviewer")
    assert set(pr.load_personas(tmp_path)) == {"coder", "reviewer"}
    # Cache stays bounded across roots.
    for i in range(pr._PERSONA_CACHE_MAX_ROOTS + 3):
        other = tmp_path / f"root{i}"
        _write_persona(other, "solo", "Solo")
        pr.load_personas(other)
    assert len(pr._PERSONA_CACHE) <= pr._PERSONA_CACHE_MAX_ROOTS


# ------------------------------------------------- 3 tree scans
def _seed_tree(root: Path) -> None:
    (root / "a.py").write_text(
        "# shortcut: cap, trigger-x\ndef alpha():\n    return beta\n",
        encoding="utf-8")
    (root / "b.js").write_text(
        "// shortcut: cap2, no-trigger\nconst beta = 1;\n",
        encoding="utf-8")
    for rel in (".venv-linux/lib", "node_modules/pkg", ".git",
                "__pycache__"):
        folder = root / rel
        folder.mkdir(parents=True)
        (folder / "evil.py").write_text(
            "# shortcut: venv, never\ndef alpha():\n    pass\n" * 20,
            encoding="utf-8")


def test_tree_scans_skip_vendored_dirs(tmp_path):
    from backend.agent_runtime.ponytail import find_codebase_reuse, harvest_debt
    from backend.code_lsp import _iter_code_files, completion, definitions
    from backend.skills.minimalism import scan_shortcuts

    _seed_tree(tmp_path)
    harvest = harvest_debt(tmp_path)
    assert harvest["count"] == 2
    assert {item["file"] for item in harvest["items"]} == {"a.py", "b.js"}
    hits = find_codebase_reuse(tmp_path, ["alpha", "beta"])
    assert [(h["file"], h["line"], h["symbol"]) for h in hits] == [
        ("a.py", 2, "alpha"), ("a.py", 3, "beta"), ("b.js", 2, "beta")]
    # Minimalism used to grep .venv-linux site-packages as user debt.
    ledger = scan_shortcuts(tmp_path)
    assert [(s["file"], s["line"]) for s in ledger["shortcuts"]] == [
        ("a.py", 1)]
    assert [p.name for p in _iter_code_files(tmp_path)] == ["a.py", "b.js"]
    found = definitions(tmp_path, symbol="alpha")
    assert [d["path"] for d in found["definitions"]] == ["a.py"]
    items = completion(tmp_path, "a.py", prefix="alp")["items"]
    assert [i["label"] for i in items] == ["alpha"]


def test_code_lsp_definitions_stop_at_cap(tmp_path):
    from backend.code_lsp import MAX_RESULTS, definitions

    for i in range(30):
        (tmp_path / f"f{i:02d}.py").write_text(
            "def alpha():\n    pass\n" * 20, encoding="utf-8")
    found = definitions(tmp_path, symbol="alpha")
    assert len(found["definitions"]) == MAX_RESULTS


# ------------------------------------------------- 4 docs symbol links
def test_docs_symbol_links_matches_old_regex_semantics(tmp_path):
    from backend.code_depth import docs_symbol_links

    (tmp_path / "one.md").write_text(
        "alpha beta xalpha alpha2 _alpha c++ and a.b here\n",
        encoding="utf-8")
    (tmp_path / "two.md").write_text("beta only\n", encoding="utf-8")
    names = ["alpha", "beta", "c++", "a.b", "xalpha", "missing_name"]
    graph = {"symbols": [{"name": n} for n in names]}
    links = docs_symbol_links(tmp_path, graph)
    # Brute-force old semantics.
    expected = []
    for doc in sorted(tmp_path.rglob("*.md"))[:100]:
        text = doc.read_text(encoding="utf-8")[:200_000]
        for name in sorted(set(names)):
            if len(name) >= 3 and re.search(
                    rf"\b{re.escape(name)}\b", text):
                expected.append({"doc": os.path.relpath(doc, tmp_path),
                                 "symbol": name})
    assert links == expected
    assert docs_symbol_links(tmp_path, graph, limit=2) == expected[:2]
    # Large name set takes the word-set path, same answer.
    many = names + [f"symbol_{i}" for i in range(500)]
    graph = {"symbols": [{"name": n} for n in many]}
    assert docs_symbol_links(tmp_path, graph) == expected


# ------------------------------------------------- 5 skill registry
def test_skill_parse_size_cap_and_discovery_reason(tmp_path):
    from backend.skills.discovery import _parse_failure_reason
    from backend.skills.registry import MAX_SKILL_FILE_BYTES, _parse_skill_file

    skill_dir = tmp_path / "huge"
    skill_dir.mkdir()
    skill = skill_dir / "SKILL.md"
    skill.write_text("---\nname: huge\n---\n", encoding="utf-8")
    with skill.open("ab") as handle:
        handle.truncate(MAX_SKILL_FILE_BYTES + 1)  # sparse body
    assert _parse_skill_file(skill) is None
    assert "too large" in _parse_failure_reason(skill)


def test_skill_registry_singleton_race(monkeypatch):
    import time

    from backend.skills import registry as reg

    builds = []

    class SlowRegistry:
        def __init__(self, extra_roots=None):
            del extra_roots
            builds.append(1)
            time.sleep(0.05)
            self.skills = {}

    monkeypatch.setattr(reg, "SkillRegistry", SlowRegistry)
    monkeypatch.setattr(reg, "_registry", None)
    results = []
    threads = [threading.Thread(
        target=lambda: results.append(reg.get_registry()))
        for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(builds) == 1
    assert len({id(r) for r in results}) == 1


# ------------------------------------------------- 6 first load
def test_first_load_budget_and_banner_lazy():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    assert not any("http-banner" in str(p) for p in seen)
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # 453,623 merged FIX26; merged FIX27 measured 454,505 (A/C UI
    # growth); budget 455,000 unchanged.
    assert source_gz <= 455_000, source_gz  # P51B89-A budget invariant
    app = (FE / "js/app.js").read_text(encoding="utf-8")
    assert "import('./features/settings/http-banner.js')" in app
    assert "window.location.protocol === 'http:'" in app
