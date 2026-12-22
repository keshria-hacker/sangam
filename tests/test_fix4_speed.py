"""FIX4-SPEED (fix-and-perfect round 4, batch SPEED): served wire.

Measured before (base 7ac47928, shared contended VM — bytes exact,
wall noisy): first load 432,762 B gz source-graph (budget 455,000),
406,568 B gz served wire after FIX3's CSS comment strip. The eager
JS graph still shipped ~160 KB of rationale comments (306,704 B gz)
and index.html 62 comments (13,458 B gz, no-store so every reload
re-pays). After: served JS/HTML are comment-stripped by real
lexers (source untouched, licence/source directives kept, line
numbers preserved, fail-closed on anything unlexable), eager JS
227,444 B gz, index 10,545 B gz, first-load wire 324,215 B gz
(-20%). Boot also overlaps the independent models + chat-list
reads. No budget raised, no behaviour change. Full table:
docs/planning/fix4/SPEED.md.
"""
from __future__ import annotations

import gzip
import importlib.util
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


def _serve_frontend_module():
    spec = importlib.util.spec_from_file_location(
        "serve_frontend_fix4", _ROOT / "scripts" / "serve_frontend.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_js_comments_stripped_strings_templates_regex_kept():
    from backend.frontend_static import strip_js_comments as strip

    # Comment markers inside strings/templates/regex are content.
    # (FIX5-SPEED: served whitespace is compacted too — separators
    # never stack, so these pins lost their padding spaces.)
    assert strip(b"const a = '// not a comment'; // real\n") == \
        b"const a = '// not a comment';\n"
    assert strip(b"const t = `x /* keep */ ${/* drop */ 1} // keep`;\n") == \
        b"const t = `x /* keep */ ${ 1} // keep`;\n"
    assert strip(b"const r = /a\\/\\/b[/*]/g; // drop\n") == \
        b"const r = /a\\/\\/b[/*]/g;\n"
    # Division is not a regex; regex after control paren / block.
    assert strip(b"const q = (a + b) / c / d; /* drop */\n") == \
        b"const q = (a + b) / c / d;\n"
    assert strip(b"if (x) /re/.test(y); // drop\n") == \
        b"if (x) /re/.test(y);\n"
    assert strip(b"function f() {} /re/.test(y);\n") == \
        b"function f() {} /re/.test(y);\n"
    assert strip(b"const o = { a: 1 }; const z = o.a / 2;\n") == \
        b"const o = { a: 1 }; const z = o.a / 2;\n"
    # Token separation + ASI: block comment newlines survive.
    assert strip(b"a/**/b;\n") == b"a b;\n"
    assert strip(b"function f() { return /*\n*/ x; }\n") == \
        b"function f() { return\nx; }\n"
    # Licence + source directives + hashbang survive.
    assert strip(b"/*! licence */\n//! licence\n//# sourceMappingURL=x.map\n") == \
        b"/*! licence */\n//! licence\n//# sourceMappingURL=x.map\n"
    assert strip(b"#!/usr/bin/env node\n// drop\nx();\n") == \
        b"#!/usr/bin/env node\n\nx();\n"
    # Minified bundles are skipped whole (lexing mermaid's 2.9 MB
    # cost ~2 s CPU for zero bytes; licence banners are kept
    # anyway) — average line length is the discriminator.
    minified = b"var x=1;// licence\n" + b"y();" * 200
    assert strip(minified) == minified
    # Fail-closed: unterminated constructs return the input.
    for bad in (b"const s = 'oops\n", b"const t = `oops ${x}\n",
                b"/* oops", b"const r = /oops\n", b"function f() {\n",
                b"\xff\xfe// x\n"):
        assert strip(bad) == bad


def test_js_corpus_strips_identically_in_both_servers_and_parses(tmp_path):
    from backend.frontend_static import strip_js_comments

    twin = _serve_frontend_module()
    files = sorted(_FRONTEND.rglob("*.js"))
    assert len(files) >= 180
    stripped_paths = []
    for index, path in enumerate(files):
        source = path.read_bytes()
        stripped = strip_js_comments(source)
        # Twin scanner byte-identical; line numbers preserved;
        # stripping is idempotent.
        assert twin._strip_js_comments(source) == stripped, path
        assert stripped.count(b"\n") == source.count(b"\n"), path
        assert strip_js_comments(stripped) == stripped, path
        out = tmp_path / f"{index}.js"
        out.write_bytes(stripped)
        stripped_paths.append(str(out))
    node = shutil.which("node")
    if node is None:
        return
    # One node process parses every stripped file (module goal,
    # except the classic service worker) — a lexer mistake that
    # corrupts any shipped file fails here, not on the phone.
    script = tmp_path / "parse_all.mjs"
    script.write_text(
        "import { readFileSync } from 'node:fs';\n"
        "import vm from 'node:vm';\n"
        "const files = JSON.parse(process.argv[2]);\n"
        "const swIndex = Number(process.argv[3]);\n"
        "files.forEach((file, i) => {\n"
        "  const code = readFileSync(file, 'utf8');\n"
        "  if (i === swIndex) new vm.Script(code);\n"
        "  else new vm.SourceTextModule(code);\n"
        "});\n", encoding="utf-8")
    sw_index = next(i for i, p in enumerate(files) if p.name == "sw.js")
    import json

    result = subprocess.run(
        [node, "--experimental-vm-modules", str(script),
         json.dumps(stripped_paths), str(sw_index)],
        capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr[-2000:]


def test_html_comments_stripped_raw_text_kept():
    from backend.frontend_static import strip_html_comments as strip

    assert strip(b"<p>a</p><!-- drop --><p>b</p>") == b"<p>a</p><p>b</p>"
    assert strip(b"<!-- one\ntwo -->\n<p>x</p>") == b"\n\n<p>x</p>"
    # Markers in attributes / raw-text elements are content.
    assert strip(b'<a title="<!-- keep -->">x</a>') == \
        b'<a title="<!-- keep -->">x</a>'
    assert strip(b"<script>const s = '<!-- keep -->';</script>") == \
        b"<script>const s = '<!-- keep -->';</script>"
    assert strip(b"<textarea><!-- keep --></textarea>") == \
        b"<textarea><!-- keep --></textarea>"
    assert strip(b"<!--[if IE]>x<![endif]-->") == \
        b"<!--[if IE]>x<![endif]-->"
    # Fail-closed on unterminated markup.
    for bad in (b"<p>x</p><!-- oops", b"<script>oops", b"\xff<!-- x -->"):
        assert strip(bad) == bad
    twin = _serve_frontend_module()
    source = (_FRONTEND / "index.html").read_bytes()
    assert twin._strip_html_comments(source) == strip(source)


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


def test_first_load_wire_and_served_forms():
    from backend.frontend_static import (
        static_file_response,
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
    # Budget unchanged; wire measured 324,215 B gz at this batch.
    assert source_gz <= 455_000, source_gz
    assert wire_gz <= 330_000, wire_gz
    assert wire_gz < source_gz - 100_000

    # The gzip path serves the stripped form; identity serves source.
    for rel, strip in (("js/app.js", strip_js_comments),
                       ("index.html", strip_html_comments)):
        source = (_FRONTEND / rel).read_bytes()
        resp = static_file_response(rel, accept_encoding="gzip")
        assert gzip.decompress(resp.body) == strip(source), rel
        plain = static_file_response(rel)
        body = plain.body if hasattr(plain, "body") else None
        if body is not None:
            assert body == source, rel


def test_boot_overlaps_models_and_chat_list():
    app = (_FRONTEND / "js/app.js").read_text(encoding="utf-8")
    assert "await Promise.all([loadProvidersAndModels(), " \
        "sidebarLoadChatList()]);" in app
    assert "await loadProvidersAndModels();\n    await sidebarLoadChatList();" \
        not in app
