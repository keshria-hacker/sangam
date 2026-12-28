"""Lane V — pre-owner honest-label riders (PROG-PREOWNER-02/03/04).

1. Council is ONE model with three lenses, labelled so everywhere;
   the dry-route seat distribution across several models is a
   hypothetical preview only, never executed routing.
2. Every clipboard copy routes through the LAN-safe helper
   (copyTextToClipboard), incl. shown-once PAT/TOTP/recovery —
   no raw navigator.clipboard bypass on a paired phone.
3. Service-worker shell-version handshake + versioned cache, so
   old/new frontend files never quietly mix.
4. Frontend boot watchdog/global handler: plain error + Reload,
   never a white hang.
First-load stays within the 455,000 B gz budget (repo gzip-walk).
"""
from __future__ import annotations

import asyncio
import gzip
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------- 1 council
def test_council_ui_labels_one_model_three_views():
    popovers = _read("mainfiles/frontend/js/features/composer/popovers.js")
    slash = _read("mainfiles/frontend/js/features/composer/slash.js")
    for text in (popovers, slash):
        assert "Council (one model, three views)" in text
        assert "multi-model discussion" not in text
        assert "several AI helpers" not in text
        assert "panel of AI helpers" not in text
    assert "same model answers as Skeptic, Builder and Pragmatist" in popovers
    assert "not multi-model" in popovers  # Tune disclosure
    # No frontend surface still sells council as multi-model.
    for path in (FRONTEND / "js").rglob("*.js"):
        if "vendor" in path.parts:
            continue
        body = path.read_text(encoding="utf-8", errors="ignore")
        assert "multi-model discussion" not in body, path


def test_council_dry_route_preview_is_hypothetical_truth():
    from backend.council_mode import dry_route_preview, panel_truth, select_panel
    from backend.teams.definitions import get_council_lenses

    panel, name = select_panel(get_council_lenses(), profile="classic")
    assert name == "classic" and len(panel) == 3
    preview = dry_route_preview(
        "Should we ship?", panel, models=["model-a", "model-b"])
    # Distribution is shown, but labelled hypothetical preview only.
    assert preview["seat_distribution_is_hypothetical"] is True
    assert preview["real_run"]["model_count"] == 1
    assert preview["real_run"]["multi_model"] is False
    assert "one model for every lens" in preview["note"]
    assert "hypothetical preview only" in preview["note"]
    assert "does not route lenses to different models" in preview["note"]
    # One/no supplied model: nothing hypothetical to warn about,
    # real run is still one model.
    solo = dry_route_preview("Should we ship?", panel, models=["model-a"])
    assert solo["seat_distribution_is_hypothetical"] is False
    assert solo["real_run"]["label"].startswith("One model, 3 lenses")
    truth = panel_truth(panel, "model-a")
    assert truth["models"] == ["model-a"]
    assert truth["lenses"] == ["skeptic", "builder", "pragmatist"]


def test_council_verdict_carries_panel_truth():
    from backend.council_mode import deliberate
    from backend.teams.definitions import get_council_lenses

    panel, _ = __import__("backend.council_mode", fromlist=["x"]).select_panel(
        get_council_lenses(), profile="classic")
    calls = []

    async def completer(messages):
        calls.append(messages)
        text = messages[-1]["content"]
        if "STANCE:" in text:
            return ("Ship it.\nSTANCE: ship | CONFIDENCE: high | "
                    "DEALBREAKER: no")
        return "Analysis. I disagree on risk; this strengthens care."

    result = asyncio.run(deliberate("Ship?", panel, completer))
    assert "Panel truth: One model, 3 lenses" in result.verdict
    assert "not a multi-model discussion" in result.verdict
    body = result.to_dict()
    assert body["panel_truth"]["model_count"] == 1
    assert body["panel_truth"]["multi_model"] is False
    # The deliberate route names the one model every lens used.
    route = _read("mainfiles/backend/api_routes/deep_routes.py")
    assert 'out["panel_truth"] = panel_truth(lenses, model_id)' in route
    assert "hypothetical seat" in route  # dry-route docstring truth


def test_council_docs_tell_same_truth():
    arch = _read("ARCHITECTURE.md")
    assert "one model, three lenses" in arch
    assert "hypothetical" in arch.split("/teams/council/dry-route")[1][:400]


# -------------------------------------------------------- 2 clipboard
def test_all_clipboard_routes_through_lan_safe_helper():
    offenders = []
    for path in (FRONTEND / "js").rglob("*.js"):
        if "vendor" in path.parts:
            continue
        body = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(FRONTEND).as_posix()
        if rel == "js/shared/utils.js":
            continue  # the helper itself
        if "navigator.clipboard.writeText" in body:
            offenders.append(rel)
        if "execCommand('copy')" in body or 'execCommand("copy")' in body:
            offenders.append(rel)
    assert offenders == [], offenders
    # Rich-text copy is the one other clipboard write, and it falls
    # back to the helper when ClipboardItem refuses.
    chat = _read("mainfiles/frontend/js/features/chat/chat.js")
    assert "navigator.clipboard.write(" in chat
    assert "catch { await copyTextToClipboard(text); }" in chat


def test_shown_once_secrets_use_helper():
    security = _read("mainfiles/frontend/js/features/settings/security.js")
    # PAT, Sangam key, TOTP secret and recovery codes all copy via
    # the one local copyText(), which now uses the helper.
    assert "await copyTextToClipboard(text);" in security
    for needle in ("created.token", "enroll.secret",
                   "verified.recovery_codes"):
        assert needle in security, needle
    auth = _read("mainfiles/frontend/js/features/auth/auth.js")
    assert "copyTextToClipboard(elements.authTokenText.textContent)" in auth
    distribution = _read(
        "mainfiles/frontend/js/features/settings/distribution.js")
    assert "data-show-once-copy" in distribution
    assert "await copyTextToClipboard(text);" in distribution
    utils = _read("mainfiles/frontend/js/shared/utils.js")
    # LAN fallback: insecure-context textarea route + iOS range retry.
    assert "contentEditable" in utils
    assert "selectNodeContents" in utils
    assert utils.count("execCommand('copy')") == 2


# ------------------------------------------------- 3 service worker
def _shell_version(text: str, pattern: str) -> str:
    match = re.search(pattern, text)
    assert match, pattern
    return match.group(1)


def test_shell_version_handshake_tokens_match():
    index = _read("mainfiles/frontend/index.html")
    sw = _read("mainfiles/frontend/sw.js")
    page = _shell_version(index, r"window\.__sangamShell='([^']+)'")
    worker = _shell_version(sw, r"const SHELL_VERSION = '([^']+)'")
    assert page == worker
    # Cache name carries the version: a cached fallback can never
    # be served from a previous shell's cache.
    assert "const CACHE = 'sangam-shell-' + SHELL_VERSION;" in sw
    assert "sangam-v5" not in sw
    # Worker answers the handshake and stamps served responses.
    assert "sangam-shell-version" in sw
    assert "X-Sangam-Shell-Version" in sw
    # Activate still purges every other cache.
    assert "k !== CACHE" in sw
    page_side = _read("mainfiles/frontend/js/shared/service_worker.js")
    assert "askShellVersion" in page_side
    assert "controllerchange" in page_side
    assert "sangamShellUpdate" in page_side
    assert "Reload Sangam" in page_side
    # Never auto-reload over a typed prompt.
    assert "showShellUpdateBanner" in page_side


def test_sw_message_handshake_behaviour(tmp_path):
    node = shutil.which("node")
    assert node, "node required for sw.js behaviour test"
    harness = tmp_path / "sw_handshake.js"
    harness.write_text(r"""
const fs = require('fs');
const vm = require('vm');
const listeners = {};
const sandbox = { console, URL, Headers, Promise, setTimeout,
  Response: { error: () => ({ status: 0, body: 'error' }) },
  caches: { open: async () => ({ match: async () => undefined,
    put: async () => {} }), match: async () => undefined,
    keys: async () => [], delete: async () => true },
  fetch: async () => ({ status: 200, body: 'x',
    headers: { get: () => null }, clone() { return this; } }) };
sandbox.self = sandbox;
sandbox.location = { origin: 'http://127.0.0.1:5500' };
sandbox.addEventListener = (name, fn) => { listeners[name] = fn; };
sandbox.skipWaiting = () => {};
sandbox.clients = { claim: async () => {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), sandbox);
let reply = null;
listeners.message({ data: { type: 'sangam-shell-version' },
  ports: [{ postMessage: (m) => { reply = m; } }] });
let other = 'untouched';
listeners.message({ data: { type: 'something-else' },
  ports: [{ postMessage: () => { other = 'replied'; } }] });
console.log(JSON.stringify({ reply, other }));
""", encoding="utf-8")
    result = subprocess.run(
        [node, str(harness), str(FRONTEND / "sw.js")],
        capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.strip().splitlines()[-1])
    index = _read("mainfiles/frontend/index.html")
    page = _shell_version(index, r"window\.__sangamShell='([^']+)'")
    assert out["reply"] == {"type": "sangam-shell-version",
                            "version": page}
    assert out["other"] == "untouched"


# ---------------------------------------------------- 4 boot watchdog
def test_boot_watchdog_plain_error_and_reload():
    index = _read("mainfiles/frontend/index.html")
    assert "window.__sangamBootFail" in index
    assert "Sangam did not finish loading" in index
    assert "Reload Sangam" in index
    assert "Your chats and settings were not changed" in index
    assert "addEventListener('error'" in index
    assert "addEventListener('unhandledrejection'" in index
    assert "Loading took too long." in index
    assert "20000" in index
    # file: page keeps its own plain message, no watchdog overlay.
    assert "location.protocol!=='file:'" in index
    app = _read("mainfiles/frontend/js/app.js")
    # Shell-up mark on both the app and the pair page paths.
    assert app.count("window.__sangamBooted = 1;") == 2
    # Watchdog is inline before the module script, so a module
    # graph failure is caught too.
    assert index.index("__sangamBootFail") < index.index('src="js/app.js')


# ------------------------------------------------------- first load
def _first_load_files() -> list[Path]:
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
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    return list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]


def test_first_load_within_budget():
    files = _first_load_files()
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    # Base b9f070a2d measured 454,823 (177 headroom); the watchdog
    # is paid for by label/comment trims, lazy files carry the rest.
    # Merge lane 6 (SB-03 settings CAS store + SB-07 tools preview
    # wiring, both eager) re-measured 454,508 (492 B headroom).
    # Bfix-registry lane: clipboard inline style moved to a CSS class,
    # re-measured 454,502 (498 B headroom); budget unchanged.
    assert source_gz <= 455_000, source_gz
<<<<<<< HEAD
    assert source_gz == 421_455, source_gz  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert source_gz == 420_096, source_gz  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f


def test_docs_record_riders():
    for rel in ("docs/planning/CURRENT_STATE.md",
                "docs/planning/NEXT_AGENT.md", "CHANGELOG.md"):
        body = _read(rel)
        assert "honest-riders" in body, rel
        assert "one model" in body.lower(), rel
