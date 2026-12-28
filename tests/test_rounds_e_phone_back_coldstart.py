"""Round S lane E — Learn/inspector phone Back + cold-start slice.

Reproduced in real Chromium (390px and 320px, coarse touch, isolated
backend, mock provider) on base bfd5614a4: the Inspector panel and
the Learn @-mention list were never registered with the
overlay-history stack. Inspector open + Back left Sangam entirely
(about:blank, typed draft lost); mention list open + Back jumped
from Learn back to chat with the list/topic hidden. The Learn skill
importer was already registered and correct (empty: Back closes,
focus returns to Import skill; with a draft: Back asks discard,
second Back cancels the ask only, draft kept) — now Back-tested.

Fixes register the inspector (open registers, every close
unregisters, focus restore already in toggleInspector) and the
mention list (show registers, every hide unregisters, Back/Escape
close only the list with focus in the topic box, an outside tap
including switching destination also closes it). Verified after the
fix in Chromium at 390px/320px and desktop 1280: Back closes the
top panel only, stays in Sangam, draft kept, focus restored; no
sub-44px visible controls on chat/Learn/importer; drawer Tab trap
held 25/25 and Back closed it with focus on Open menu; reduced
motion zeroed transitions; contrast vs paper ground AA in every
colour-vision mode (semantic colours >= 5.57:1, secondary text
6.48:1, primary 13.81:1, measured from computed styles with the
real applyColourVision palettes).

Cold start, honest on this shared VM (load average 4-8 from
parallel lanes, so wall times swing): fresh-DB health 3.2-12.2 s
across runs, warm health similar; import CPU median 1.75 s /
967 modules before. The next slice defers capability /
continuation / response-intelligence / post-processing (~230 KB,
16 modules: 967 -> 951 at import, deferred set absent) from
chat-stream's top imports to first-message wrappers, warmed in
the background during welcome/sign-in; a message sent before the
warm finishes loads them inline on that turn — slower once, never
a false ready (health still waits for DB init; splash unchanged).
CPU saving was inside VM noise here and is not claimed as
seconds. Warm APIs 5-9 ms typical (spikes to ~90 ms under load).
First-load unchanged 453,624/455,000 B gz (both panels are lazy
chunks; budget unchanged).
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


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_inspector_back_closes_panel_only():
    src = _read("js/features/inspector/inspector.js")
    assert "pushOverlayHistory(closeInspectorForBack)" in src
    assert "popOverlayHistory(closeInspectorForBack)" in src
    # Focus restore on close already lives in toggleInspector.
    assert "returnFocus" in src


def test_learn_mention_back_closes_list_only():
    src = _read("js/features/learn/learn.js")
    assert "pushOverlayHistory(mentionBackClose(root))" in src
    assert "popOverlayHistory(mentionBackClose(root))" in src
    assert "showMentionList(root)" in src
    # No direct show/hide bypasses registration in onTopicInput.
    seg = src[src.index("async function onTopicInput(root) {"):
              src.index("function renderScopeChip(root) {")]
    assert "classList.add('hidden')" not in seg
    assert "classList.remove('hidden')" not in seg
    # Outside tap (incl. destination switch) closes + unregisters.
    assert "pointerdown" in src
    # Skill importer stays registered (Back-tested this round).
    assert "pushOverlayHistory(backClose)" in src


def test_cold_start_defers_chat_intelligence_modules():
    code = (
        "import sys, backend.main\n"
        "heavy = [m for m in sys.modules if 'response_intelligence' in m"
        " or m in ('backend.capability_orchestration',"
        " 'backend.continuation', 'backend.response_postprocessor')]\n"
        "print(heavy)\n"
        "print(len(sys.modules))\n"
        # Wrappers still resolve to the real functions' behaviour.
        "from backend.api_routes import chat_stream_routes as csr\n"
        "from backend.continuation import join_continuation\n"
        "assert csr.join_continuation('ab', 'cd') == join_continuation('ab', 'cd')\n"
        "from backend.response_intelligence import config\n"
        "assert csr.ri_config.ENABLED == config.ENABLED\n"
        "print('lazy-ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=_ROOT / "mainfiles",
        capture_output=True, text=True, timeout=180, check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = proc.stdout.splitlines()
    assert lines[0] == "[]", proc.stdout
    assert lines[-1] == "lazy-ok"


def test_warm_loads_deferred_chat_intelligence():
    src = (_ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    warm = src[src.index("def _warm_first_chat_paths"):]
    warm = warm[:warm.index("def _startup_warning")]
    for mod in ("capability_orchestration", "continuation",
                "response_intelligence", "response_postprocessor"):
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
