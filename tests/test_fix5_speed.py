"""FIX5-SPEED (fix-and-perfect round 5, batch SPEED).

Measured before (base 9dd53e38): first load 436,313 B gz
source-graph (budget 455,000), 325,270 B gz served wire after
FIX4's comment strip. Remaining served whitespace (indentation /
alignment) was ~95 KB raw eager JS + ~15 KB raw style.css that
the phone parses on every cold load. After: served JS/CSS are
whitespace-compacted by the same lexers (line numbers, ASI,
template/string/regex content and CSS descendant selectors
preserved), wire ~313 KB gz. Local-model warm-up also starts
earlier and cheaper: the saved default local model warms in
parallel with the catalogue probe, ``GET /models/ollama`` no
longer probes every linked provider to answer an Ollama-only
question (the preload previously waited for the slowest cloud
catalogue), and a tiny plain chat no longer pays an uncached
``/api/show`` fetch before its first token. No budget raised,
no behaviour change. Full table: docs/planning/fix5/SPEED.md.
"""
from __future__ import annotations

import asyncio
import gzip
import importlib.util
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _serve_frontend_module():
    spec = importlib.util.spec_from_file_location(
        "serve_frontend_fix5", _ROOT / "scripts" / "serve_frontend.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_js_whitespace_compacted_content_and_asi_kept():
    from backend.frontend_static import strip_js_comments as strip

    # Indentation/alignment go; newlines (line numbers + ASI +
    # restricted productions) stay.
    assert strip(b"function f() {\n    return\n        x;\n}\n") == \
        b"function f() {\nreturn\nx;\n}\n"
    assert strip(b"const  a   =    1;\n") == b"const a = 1;\n"
    assert strip(b"a\n\n\n  b;\n") == b"a\n\n\nb;\n"
    # Template body is content, interpolation whitespace is not.
    assert strip(b"const t = `a\n  b ${  1  } c`;\n") == \
        b"const t = `a\n  b ${ 1 } c`;\n"
    # Strings/regex keep their spaces; tokens never merge.
    assert strip(b"const s = 'a  b';  const r = /a  b/;\n") == \
        b"const s = 'a  b'; const r = /a  b/;\n"
    assert strip(b"let x = a  +  +b;\n") == b"let x = a + +b;\n"
    # U+2028 is a line terminator: it must stay one.
    assert strip("return\u2028x;\n".encode()) == b"return\nx;\n"
    # Idempotent on its own output.
    once = strip(b"if (x) {\n    y(  1,   2 );\n}\n")
    assert strip(once) == once


def test_css_whitespace_compacted_selectors_and_calc_kept():
    from backend.frontend_static import strip_css_comments as strip

    # Descendant combinators (incl. pseudo-class) keep their space.
    assert strip(b"a .b, a :hover { color: red; }") == \
        b"a .b,a :hover{color:red;}"
    assert strip(b".x/**/.y { top: 0; }") == b".x .y{top:0;}"
    assert strip(b"a/**/:hover { top: 0; }") == b"a :hover{top:0;}"
    # calc() + keeps its required spaces; media queries survive.
    assert strip(b"a { margin: calc(1px + 2px); }") == \
        b"a{margin:calc(1px + 2px);}"
    assert strip(
        b"@media screen and (min-width: 100px) { a > b { top: 0; } }"
    ) == b"@media screen and (min-width:100px){a>b{top:0;}}"
    # Strings are content; indentation becomes bare newlines.
    assert strip(b'a {\n    content: "a  b";\n}\n') == \
        b'a{\ncontent:"a  b";\n}\n'
    assert strip(b"a { font-family: Georgia, serif; }") == \
        b"a{font-family:Georgia,serif;}"
    once = strip(b".a  .b {\n  color :  red ;\n}\n")
    assert strip(once) == once


def test_served_corpus_twins_line_counts_idempotent():
    from backend.frontend_static import (
        strip_css_comments,
        strip_js_comments,
    )

    twin = _serve_frontend_module()
    for path in sorted(_FRONTEND.rglob("*.js")):
        source = path.read_bytes()
        served = strip_js_comments(source)
        assert twin._strip_js_comments(source) == served, path
        assert served.count(b"\n") == source.count(b"\n"), path
        assert strip_js_comments(served) == served, path
    css_files = sorted(_FRONTEND.rglob("*.css"))
    assert len(css_files) >= 5
    for path in css_files:
        source = path.read_bytes()
        served = strip_css_comments(source)
        assert twin._strip_css_comments(source) == served, path
        assert served.count(b"\n") == source.count(b"\n"), path
        assert strip_css_comments(served) == served, path


def _first_load_files() -> list[Path]:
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


def test_first_load_wire_after_whitespace_compaction():
    from backend.frontend_static import (
        strip_css_comments,
        strip_html_comments,
        strip_js_comments,
    )

    def served(path: Path) -> bytes:
        data = path.read_bytes()
        if path.suffix == ".css":
            return strip_css_comments(data)
        if path.suffix in (".js", ".mjs"):
            return strip_js_comments(data)
        if path.suffix == ".html":
            return strip_html_comments(data)
        return data

    files = _first_load_files()
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    wire_gz = sum(len(gzip.compress(served(p), 9, mtime=0)) for p in files)
    # Budget unchanged; wire measured ~313 KB gz at this batch
    # (325,270 before whitespace compaction).
    assert source_gz <= 455_000, source_gz
    assert wire_gz <= 320_250, wire_gz  # FIX9 seam re-base: measured 320,010 merged (speed lazy stream-metrics freed ~2.7 KB source, chat/sec/ui added JS back; source 453,363, budget 455,000 unchanged, 1,637 B headroom)
    assert wire_gz < source_gz - 115_000


def test_ollama_models_answer_without_probing_every_provider(monkeypatch):
    """GET /models/ollama?warm= must not wait on cloud catalogues:
    the preload starts after the local /api/tags answer alone."""
    from backend.api_routes import models_routes

    async def fake_fetch_ollama_models(**kwargs):
        return [SimpleNamespace(
            id="ollama::ollama/qwen2.5:0.5b", name="qwen2.5:0.5b",
            provider_id="ollama", provider_label="Ollama",
            litellm_id="ollama/qwen2.5:0.5b", context_window=None,
            capabilities=None, input_price_per_token_usd=None,
            output_price_per_token_usd=None)]

    async def exploding_list_models(*args, **kwargs):
        raise AssertionError("full provider probe must not run")

    warmed = []
    monkeypatch.setattr(models_routes, "fetch_ollama_models",
                        fake_fetch_ollama_models)
    monkeypatch.setattr(models_routes.llm, "list_models",
                        exploding_list_models)
    monkeypatch.setattr(models_routes, "schedule_ollama_preload",
                        warmed.append)

    entries = asyncio.run(models_routes.get_provider_models(
        "ollama", warm="qwen2.5:0.5b", db=None,
        user=SimpleNamespace(id="u1")))
    assert [(e.id, e.name, e.provider) for e in entries] == [
        ("ollama::ollama/qwen2.5:0.5b", "qwen2.5:0.5b", "ollama")]
    assert warmed == ["qwen2.5:0.5b"]

    # A model that is not installed never preloads.
    warmed.clear()
    asyncio.run(models_routes.get_provider_models(
        "ollama", warm="not-installed:9b", db=None,
        user=SimpleNamespace(id="u1")))
    assert warmed == []


def test_boot_warms_saved_default_before_catalogue_probe():
    models_js = (_FRONTEND / "js/features/models/models.js").read_text(
        encoding="utf-8")
    # FIX7-SPEED: pin follows the force parameter added after FIX5.
    load = models_js.index(
        "export async function loadProvidersAndModels(force = false)")
    warm = models_js.index("getSetting('defaultModel')", load)
    probe = models_js.index("readModelCatalog(getModels()", load)
    assert warm < probe
    assert "warmLocalModel({ provider: 'ollama', name: local[1] })" \
        in models_js


def test_tiny_plain_chat_skips_details_fetch():
    source = (_ROOT / "mainfiles/backend/api_routes"
              / "chat_stream_routes.py").read_text(encoding="utf-8")
    tiny = source.index("_tiny_plain = (")
    fetch = source.index("await read_ollama_chat_details(payload.model)")
    assert tiny < fetch
    # The skip is only for the no-reasoning, no-image plain turn;
    # other turns keep the capabilities fetch and the tool skip.
    block = source[tiny:fetch]
    assert "not reasoning_effort" in block
    assert "not needs_image_capability" in block
