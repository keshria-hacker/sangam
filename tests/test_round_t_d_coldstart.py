"""Round T lane D — cold-start llm/httpx deferral.

Reproduced on base 6464caee6: ``import backend.main`` loaded 951
modules including backend.llm, backend.providers (every provider
implementation), backend.websearch and httpx/httpcore, before the
app could answer the welcome screen or /health. The eager entry
points were api.py's llm/websearch re-exports, chat_stream_routes'
provider imports, chats_routes, context_manager's annotation-only
ModelInfo import (which runs providers/__init__), gateway's llm
import, http_client's top httpx import and response_events'
isinstance-only httpx import.

Fix defers all of them to first use (proxies/wrappers/module
__getattr__ keeping the historical names and patch points), with
backend.main's background warm-up loading llm/websearch/httpx
during welcome/sign-in. A message sent before the warm finishes
loads them inline on that one turn — slower once, never a false
ready (health still waits for DB init; splash unchanged).

Measured on this shared VM (parallel lanes, wall times swing):
951 -> 772 modules at ``import backend.main``; interleaved
base/after CPU median ~1.88 s -> ~1.74 s. Wall-clock saving is
inside VM noise and is not claimed as seconds. Routes (24 at
import) and tables (188) hashes unchanged. First chat on the mock
provider, settings search landings and backup/import/share/restore
words verified in real Chromium at desktop 1280 and 390px.
One-click restore is still not built and is not faked here.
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


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=300, check=False)


def test_startup_import_defers_llm_providers_websearch_httpx():
    code = (
        "import sys, backend.main\n"
        "heavy = [m for m in ('httpx', 'httpcore', 'backend.llm',\n"
        "         'backend.providers', 'backend.websearch')\n"
        "         if m in sys.modules]\n"
        "print(heavy)\n"
        "print(len(sys.modules))\n"
        "from backend.database import Base\n"
        "paths = sorted(f\"{sorted(getattr(r, 'methods', []) or [])} \"\n"
        "               f\"{getattr(r, 'path', '')}\"\n"
        "               for r in backend.main.app.routes)\n"
        "import hashlib\n"
        "print(hashlib.sha256('\\n'.join(paths).encode()).hexdigest()[:16],"
        " len(paths))\n"
        "print(hashlib.sha256('\\n'.join(sorted(Base.metadata.tables))"
        ".encode()).hexdigest()[:16], len(Base.metadata.tables))\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "[]", proc.stdout
    # 951 at base; exact count can drift with unrelated imports, so
    # pin the ceiling the deferral earned, not a brittle equality.
    assert int(lines[1]) <= 800, proc.stdout
    # Routes unchanged from base 6464caee6; tables 188 -> 192
    # (RAF-F re-pin: +RAA-F computer_control x3 +RZ-A folder_grants,
    # both intentional features after this test was written).
    assert lines[2] == "fe47d83206e05a5f 24", proc.stdout
    assert lines[3] == "b6510a5252a17dc3 192", proc.stdout


def test_lazy_surfaces_resolve_to_real_objects():
    code = (
        "import sys\n"
        "from backend import api\n"
        "assert 'llm' in dir(api) and 'websearch' in dir(api)\n"
        "assert 'backend.llm' not in sys.modules\n"
        "llm = api.llm\n"
        "assert llm is sys.modules['backend.llm']\n"
        "assert api.websearch is sys.modules['backend.websearch']\n"
        # Patch point: patching backend.api.llm.<name> patches the
        # real module the handlers call through their proxies.
        "from backend.api_routes import chat_stream_routes as csr\n"
        "assert csr.llm.registry is llm.registry\n"
        "assert csr.thinking_where('ollama') == 'on this computer'\n"
        "assert len(csr.PROVIDERS) == 11\n"
        "assert 'mock' in csr._routable_providers()\n"
        "assert len(csr._routable_providers()) == 12\n"
        "from backend.providers.gemini import GEMINI_CHAT_IMAGE_BYTES\n"
        "assert csr.GEMINI_CHAT_IMAGE_BYTES == GEMINI_CHAT_IMAGE_BYTES\n"
        "assert csr.get_catalog_model('nope::nope') is None\n"
        "from backend import gateway\n"
        "assert gateway.llm.registry is llm.registry\n"
        "from backend.api_routes import chats_routes\n"
        "assert chats_routes.llm.registry is llm.registry\n"
        "assert chats_routes.get_catalog_model('nope::nope') is None\n"
        "print('lazy-ok')\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.splitlines()[-1] == "lazy-ok"


def test_http_client_and_response_events_without_eager_httpx():
    code = (
        "import sys\n"
        "import backend.http_client as hc\n"
        "import backend.response_events as re_\n"
        "assert 'httpx' not in sys.modules\n"
        "client = hc.sync_client(timeout=1)\n"
        "assert type(client).__name__ == 'Client'\n"
        "client.close()\n"
        "assert 'httpx' in sys.modules\n"
        "import httpx\n"
        "err = re_.normalize_error(httpx.ReadTimeout('slow'))\n"
        "assert err.category.value == 'timeout', err\n"
        "err = re_.normalize_error(httpx.ConnectError('down'))\n"
        "assert err.category.value == 'network_error', err\n"
        "print('httpx-lazy-ok')\n"
    )
    proc = _run(code)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.splitlines()[-1] == "httpx-lazy-ok"


def test_warm_loads_deferred_provider_paths():
    src = (_ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    warm = src[src.index("def _warm_first_chat_paths"):]
    warm = warm[:warm.index("def _startup_warning")]
    for mod in ("llm", "websearch", "httpx"):
        assert mod in warm


def test_first_load_within_budget():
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
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
<<<<<<< HEAD
    assert total == 421_455, total  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert total == 420_096, total  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    assert total <= 455_000
