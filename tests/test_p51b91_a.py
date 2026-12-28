"""P51B91-A: first-load reclaim + Ollama health-probe URL fix.

1. Settings/tab-surface CSS (long-term memory, voice/provider
   rows, Skills modal, Agent teams, Compare/Arena, Learning)
   moved style.css -> surfaces.css (deferred sheet); no rule
   lost except the exact-duplicate .memory-controls .btn-sm.
2. _probe_ollama_status was the only Ollama call site not
   stripping a trailing slash: OLLAMA_BASE_URL=...:11434/
   probed //api/tags and /health reported http_301/404 while
   chat (which strips) worked.
"""

import asyncio
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _first_load_gz():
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
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0)) for p in files)


def test_first_load_reclaimed_within_budget():
    # Was 454,841 (159 B headroom); reclaim must be real, not a repin.
<<<<<<< HEAD
    assert _first_load_gz() == 421_455  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert _first_load_gz() == 420_096  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f


def test_moved_surface_rules_live_in_deferred_sheet():
    style = (FE / "css/style.css").read_text(encoding="utf-8")
    surfaces = (FE / "css/surfaces.css").read_text(encoding="utf-8")
    for selector in (".memory-row{", ".voice-egress-row{",
                     ".provider-status-row{display:flex", ".skills-search-wrap{\n",
                     ".teams-controls{", ".compare-tab{", ".learn-controls{"):
        assert selector in surfaces, selector
        assert selector not in style, selector
    # Generic/first-screen rules stay eager.
    assert ".btn-sm{padding:var(--space-3)" in style
    assert ".icon-btn.recording{" in style
    # The exact duplicate is gone everywhere.
    assert ".memory-controls .btn-sm{" not in style + surfaces


def test_ollama_probe_strips_trailing_slash_and_space(monkeypatch):
    from backend import http_client, main

    seen = {}

    class _Resp:
        status_code = 200

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url):
            seen["url"] = url
            return _Resp()

    monkeypatch.setattr(http_client, "async_client",
                        lambda timeout=None: _Client())
    for base in ("http://localhost:11434/", " http://localhost:11434// ",
                 "http://localhost:11434"):
        monkeypatch.setattr(main.settings, "OLLAMA_BASE_URL", base)
        assert asyncio.run(main._probe_ollama_status()) == "connected"
        assert seen["url"] == "http://localhost:11434/api/tags", base


def test_ollama_probe_empty_base_is_unreachable_without_request(monkeypatch):
    from backend import http_client, main

    def _boom(timeout=None):  # pragma: no cover - must not be called
        raise AssertionError("probe must not request an empty base")

    monkeypatch.setattr(http_client, "async_client", _boom)
    monkeypatch.setattr(main.settings, "OLLAMA_BASE_URL", "  ")
    assert asyncio.run(main._probe_ollama_status()) == "unreachable"
