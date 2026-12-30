"""Lane G6: speed + honest labels + desktop splash logic.

Reproduced at base dde940aec before fixing:
- SplashState.can_reveal was True in preparing/error with all
  flags set; late note_* callbacks resurrected flags after
  error/close; status/error wording raised OverflowError on
  inf elapsed; attached wording overrode ready/error; retry in
  the opening stage said "reload" even with a dead backend;
  frontend_ready accepted a foreign "<title>SangamFake" page and
  built URLs from unvalidated ports; a transient FocusWatcher
  show failure burned the request (no retry, no ack);
  wait_for_focus_ack raised/hung on garbage timeout/clock.
- modules_for_path scanned 103 modules / 266 prefixes on every
  request (~1.6-2.1 ms/call measured); palette-search and
  chat-open lazy modules sat at preload positions 76-92.
- A saved (untested) pool key was labelled "Working" with the
  green online class; the Ollama row claimed online even when
  Ollama was not running; mock/gateway models were labelled
  cloud in model fit.
First-load budget 455,000 B gz unchanged (454,782 at base).
"""
from __future__ import annotations

import gzip
import math
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT), str(_ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend import lazy_routes, model_fit  # noqa: E402

from desktop import shell, startup  # noqa: E402

# ------------------------------------------------------------ splash


def test_reveal_only_from_opening_stage():
    state = startup.SplashState()
    state.note_backend_ready()
    state.note_frontend_ready()
    state.note_page_ready()
    assert not state.can_reveal  # preparing: flags alone never reveal
    assert state.move(startup.STAGE_WAITING_BACKEND)
    assert not state.can_reveal
    assert state.move(startup.STAGE_OPENING_WORKSPACE)
    assert state.can_reveal
    assert state.move(startup.STAGE_ERROR)
    assert not state.can_reveal  # error shown: no reveal


def test_late_notes_do_not_resurrect_after_error_or_close():
    state = startup.SplashState()
    assert state.move(startup.STAGE_ERROR)
    state.note_backend_ready()
    state.note_page_ready()
    assert not state.backend_ready and not state.page_ready
    # Retry resets, then a fresh attempt can note again.
    assert state.move(startup.STAGE_PREPARING)
    state.note_backend_ready()
    assert state.backend_ready
    # Re-entering preparing clears the failed attempt's flags.
    assert state.move(startup.STAGE_PREPARING)
    assert not state.backend_ready
    assert state.move(startup.STAGE_CLOSED)
    state.note_page_ready()
    assert not state.page_ready and not state.can_reveal


def test_wording_survives_garbage_elapsed_and_attached_truth():
    for bad in (float("inf"), float("-inf"), float("nan"), "soon", True):
        assert startup.status_text(
            startup.STAGE_WAITING_BACKEND, elapsed_s=bad)
        assert startup.error_text("timeout", elapsed_s=bad)
    assert "already starting" not in startup.status_text(
        startup.STAGE_ERROR, attached=True)
    assert "could not finish" in startup.status_text(
        startup.STAGE_ERROR, attached=True)
    assert startup.status_text(
        startup.STAGE_READY, attached=True) == "Sangam is ready."
    assert "Still starting" not in startup.status_text(
        startup.STAGE_CLOSED, elapsed_s=90)


def test_retry_action_dead_backend_is_not_reload():
    opening = startup.STAGE_OPENING_WORKSPACE
    assert startup.retry_action(
        owned=True, proc_alive=True, stage=opening) == "reload"
    assert startup.retry_action(
        owned=True, proc_alive=False, stage=opening) == "respawn"
    assert startup.retry_action(
        owned=False, proc_alive=False, stage=opening) == "recheck"


class _Resp:
    status = 200

    def __init__(self, body):
        self._body = body
        self.read_sizes = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n):
        self.read_sizes.append(n)
        return self._body[:n]


def test_frontend_ready_title_word_and_port():
    ok = _Resp(b"<title>Sangam \xe2\x80\x94 workspace</title>")
    assert startup.frontend_ready(8001, opener=lambda u, timeout: ok)
    assert ok.read_sizes == [8192]  # bounded probe, not whole page
    fake = _Resp(b"<title>SangamFake bank</title>")
    assert not startup.frontend_ready(
        8001, opener=lambda u, timeout: fake)
    called = []
    for bad_port in ("8001/../../evil", 0, 65536, True, None, 80.5):
        assert not startup.frontend_ready(
            bad_port,
            opener=lambda u, timeout: called.append(u) or ok)
    assert called == []  # garbage port never builds a URL


def test_wait_for_frontend_garbage_clock_still_times_out():
    class Proc:
        def poll(self):
            return None

    assert startup.wait_for_frontend(
        8001, Proc(), timeout_s=1, ready_fn=lambda _p: False,
        sleep_fn=lambda _s: None,
        clock=lambda: float("nan")) == "timeout"


def test_focus_watcher_transient_show_failure_retries(tmp_path):
    calls = [0]

    def show():
        calls[0] += 1
        if calls[0] == 1:
            raise RuntimeError("transient")

    watcher = startup.FocusWatcher(tmp_path, show, pid=111)
    token = startup.request_focus(tmp_path, pid=222)
    assert not watcher.poll_once()  # show failed: no ack yet
    assert watcher.poll_once()  # next poll retries and acks
    assert calls[0] == 2
    assert startup.wait_for_focus_ack(
        tmp_path, token, timeout_s=0.1, sleep_fn=lambda _s: None)
    assert not watcher.poll_once()  # honoured once after success
    assert calls[0] == 2


def test_wait_for_focus_ack_garbage_inputs(tmp_path):
    assert not startup.wait_for_focus_ack(
        tmp_path, "deadbeef", timeout_s="soon",
        sleep_fn=lambda _s: None, clock=lambda: float("nan"))
    assert not startup.wait_for_focus_ack(tmp_path, None)  # type: ignore[arg-type]
    assert not startup.wait_for_focus_ack(
        tmp_path, "deadbeef", timeout_s=float("inf"),
        sleep_fn=lambda _s: None, clock=lambda: float("inf"))


def test_watchdog_loading_app_after_pause_is_judged():
    fired = []
    wd = shell._StartWatchdog(
        fired.append, splash_timeout=10, app_timeout=10,
        clock=lambda: 0.0)
    wd.arm(now=0)
    wd.note_splash_loaded()
    wd.pause()  # error shown, owner deciding
    assert wd.check(now=1000) is None
    # Loading the app without note_retry (some retry path) must
    # still be judged, not look armed while check() stays None.
    wd.note_loading_app(now=100)
    assert wd.check(now=109) is None
    assert wd.check(now=111) == "app" and fired == ["app"]


def test_stale_titlebar_ack_floor_wired():
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "titlebar_ack_floor[0] = bridge._titlebar_counter" in src
    assert "stale titlebar ack ignored" in src
    assert "focus_stop.wait(0.15)" in src


# -------------------------------------------------------------- speed


def _brute_modules_for_path(path):
    tails = lazy_routes._candidate_tails(path)
    out = []
    for name, prefixes in lazy_routes.LAZY_ROUTE_MODULES:
        if name in lazy_routes._loaded:
            continue
        for prefix in prefixes:
            candidates = tails[:1] if prefix.startswith("/") else tails
            pattern = prefix[1:] if prefix.startswith("/") else prefix
            if any(lazy_routes._prefix_matches(pattern, tail)
                   for tail in candidates):
                out.append(name)
                break
    return out


def test_prefix_index_matches_brute_force():
    paths = ["/", "/api/chats", "/api/auth/status", "/api/search",
             "/api/knowledge/search", "/api/artifacts",
             "/api/chats/abc123/messages", "/api/chats/abc/context",
             "/api/tools/search", "/api/v1/chat/completions",
             "/v1/models", "/mcp", "/api/user/profile",
             "/api/user/profile/avatar", "/api/media/xyz",
             "/api/media/graph", "/api/projects/p1/specs",
             "/api/notifications", "/api/notifications/9/read",
             "/api/memory/notes", "/api/skills/foo",
             "/api/gateway/status", "/api/models",
             "/api/unknown-thing/deep"]
    # Every literal prefix as a path, plus a child under it.
    for _name, prefixes in lazy_routes.LAZY_ROUTE_MODULES:
        for prefix in prefixes:
            clean = prefix.lstrip("/").removesuffix("$") \
                .replace("*", "seg")
            paths.append(f"/api/{clean}")
            paths.append(f"/api/{clean}/child")
            paths.append(f"/{clean}")
    for path in paths:
        assert lazy_routes.modules_for_path(path) == \
            _brute_modules_for_path(path), path


def test_search_and_chat_open_modules_preload_early():
    order = lazy_routes.preload_order()
    for name in ("knowledge_routes", "artifacts_routes",
                 "chat_perfection_routes", "chat_depth_routes",
                 "polish_routes"):
        assert order.index(name) < 10, (name, order.index(name))
    assert order[0] == "notifications_routes"  # bell still first


# ------------------------------------------------------------- labels


def _fit_row(provider, name="some-model"):
    rows = model_fit.score_provider_models(
        {"ram_gb": 16, "available_ram_gb": 12},
        [{"id": f"{provider}::{name}", "name": name,
          "provider": provider, "provider_label": provider,
          "context_window": 8192,
          "input_price_per_token_usd": None,
          "output_price_per_token_usd": None}])
    return rows[0]


def test_model_fit_local_cloud_gateway_mock_labels():
    mock = _fit_row("mock", "mock")
    assert mock["local"] is True
    assert "Built-in test model" in mock["fits_label"]
    assert "canned" in mock["note"]
    gateway = _fit_row("gateway")
    assert gateway["local"] is None  # neither local nor cloud
    assert "cannot see" in gateway["fits_label"]
    assert "Cloud model" not in gateway["note"]
    cloud = _fit_row("openai", "gpt-4o")
    assert cloud["local"] is False
    assert "Cloud model" in cloud["note"]
    fit_js = (_ROOT / "mainfiles/frontend/js/features/create/fit.js") \
        .read_text(encoding="utf-8")
    assert "m.local === true ? ' · local'" in fit_js
    assert "' · via gateway'" in fit_js


def test_saved_key_labels_not_working_or_online():
    sections = (_ROOT / "mainfiles/frontend/js/features/settings"
                "/sections.js").read_text(encoding="utf-8")
    assert "healthy:'Saved'" in sections
    assert "healthy:'Working'" not in sections
    assert "when Ollama is running" in sections
    # Saved-only states carry no green online class; a proven
    # connection (c.connected) still does.
    assert "linked ? 'online'" not in sections
    assert "entry.state === 'healthy' ? 'online'" not in sections
    assert 'provider-state online">No key needed' not in sections
    assert "c.connected ? 'online'" in sections


def test_first_load_within_budget():
    fe = _ROOT / "mainfiles/frontend"
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [fe / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
    assert math.isfinite(source_gz)
