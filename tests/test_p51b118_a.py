"""P51B118-A: first-load reclaim via lazy continuation join.

Measured before (base d3df27855): first-load graph 454,405 B gz /
455,000 budget (595 B headroom), 43 files. joinContinuation (the
Continue prefix+continuation join, ~5 KB gz inside chat.js) is only
needed when a Continue/resume generation starts, yet rode first
load for every session. It now lives verbatim in
chat/continuation_join.js; chat.js dynamic-imports it and awaits it
before any generating state is set, so the paint, message-end and
saved-text joins stay synchronous and identical (display == saved,
FIX42-B). After: 450,103 B gz (reclaim 4,302 B, headroom 4,897 B),
43 files.
"""
import gzip
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
JOIN = (FE / "js/features/chat/continuation_join.js").read_text(
    encoding="utf-8")


def _first_load():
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
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    return total, {p.relative_to(FE).as_posix() for p in files}


def test_first_load_reclaim_at_least_3000():
    total, names = _first_load()
    assert "js/features/chat/continuation_join.js" not in names
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total <= 455_000


def test_chat_lazy_loads_join_only_for_resume():
    # No eager import of the join anywhere in chat.js; the only
    # reference is the dynamic import in the loader.
    assert "from './continuation_join.js'" not in CHAT
    assert CHAT.count("import('./continuation_join.js')") == 1
    assert "export function joinContinuation" not in CHAT
    assert "export function joinContinuation" in JOIN
    # Loader caches the function and clears a failed load for retry.
    assert "joinContinuationFn = m.joinContinuation" in CHAT
    assert "joinContinuationLoad = null; throw err" in CHAT
    # Awaited only for a resume, before generating state is claimed,
    # with the entry guards re-checked after the await window.
    load_at = CHAT.index("joinContinuation = await loadJoinContinuation()")
    assert CHAT.index("if (resumeResponse) {", load_at - 600) < load_at
    assert load_at < CHAT.index("const controller = new AbortController()",
                                load_at)
    assert load_at < CHAT.index("setIsGenerating(true)", load_at)
    guard = CHAT[load_at:CHAT.index(
        "const controller = new AbortController()", load_at)]
    assert "getIsGenerating()" in guard
    assert "getMessages().at(-1) !== previousReply" in guard
    # A failed load leaves the reply untouched with a plain toast.
    assert "Continue could not start" in guard
    # All three joins (paint, message end, saved) keep the exact
    # call shape, so display == saved as before.
    assert CHAT.count(
        "joinContinuation(resumeResponse.content, collected)") == 3


def test_join_module_matches_backend():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    from backend.continuation import join_continuation
    cases = [
        ("I don", "don't know."), ("we", "we're ready"),
        ("The answer is **bo", "bold** text"),
        ("गुरुत्वाकर्षण एक ब", "बल है।"),
        ("Year 202", "2026 plan"), ("Pi is 3.1", "3.14159 approx"),
        ("Items:", "- one\n- two"), ("Hello wor", "world again"),
        ("abc", "def"), ("HELLO WOR", "world again"),
        ("Hello...", "...world"), ("Wait,", " , then go"),
        ("word-", "-wrap"), ("don't", "'t stop"),
        ("A B C", "B C D"), ("very", "very good"),
        ("The answer is", " 42."),
        ("```python\nx = 1\n", "```python\ny = 2\n```"),
        ("", "only"), ("only", ""),
        ("Wait..", "..then go"), ("Wait--", "--then go"),
        ("The answer is 42", "42 is correct"),
    ]
    module = (FE / "js/features/chat/continuation_join.js").as_uri()
    script = (
        f"const m = await import({json.dumps(module)});"
        f"const cases = {json.dumps(cases)};"
        "console.log(JSON.stringify("
        "cases.map(c => m.joinContinuation(c[0], c[1]))))")
    out = subprocess.run([node, "--input-type=module", "-e", script],
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        join_continuation(a, b) for a, b in cases]
