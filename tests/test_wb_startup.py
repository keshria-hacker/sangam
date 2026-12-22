"""WB-STARTUP: cold-open verification fixes (owner-approved 2026-12-15).

Primary signal: "the app is getting broke... malfunctioning unable to
open perfectly" on the owner's Windows laptop. Each test pins one
reproduced cold-open defect:

- launcher readiness budget (~8 s) shorter than a normal cold start
  (measured 13-22 s to first /api/auth/status 200), so it printed
  "Backend failed to start" and never opened the browser;
- fresh-install MASTER_KEY generation importing `cryptography` under
  the system Python, where it is not installed;
- free_port killing any unrelated app holding 8001/5500;
- LAN+TLS opening the 5500 page, which then calls the HTTPS backend
  over HTTP and reports "Could not reach Sangam" on the laptop;
- an expired/damaged LAN certificate killing startup outright;
- a BOM'd .env (Windows Notepad) silently losing MASTER_KEY.
"""
import base64
import importlib.util
import socket
import subprocess
import sys
import time
from pathlib import Path

from cryptography.fernet import Fernet  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("start_launcher_wb", ROOT / "start.py")
launcher = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(launcher)


class _FakeProc:
    def __init__(self, exited=False):
        self._exited = exited

    def poll(self):
        return 1 if self._exited else None


def test_wait_for_ready_is_patient_beyond_old_budget():
    # Backend answers only after 30 s of polling: the old ~8 s budget
    # declared failure; the wait must keep going while it is alive.
    ticks = {"t": 0.0}
    progress = []

    def clock():
        return ticks["t"]

    def sleep(seconds):
        ticks["t"] += seconds

    status = launcher.wait_for_ready(
        _FakeProc(), _FakeProc(), timeout_s=180,
        ready_fn=lambda: ticks["t"] >= 30,
        sleep_fn=sleep, clock=clock, progress_fn=progress.append)
    assert status == "ready"
    assert progress  # plain-words progress, not a silent hang
    assert launcher.READY_TIMEOUT_SECONDS >= 120


def test_wait_for_ready_reports_exited_backend_at_once():
    status = launcher.wait_for_ready(
        _FakeProc(exited=True), _FakeProc(), timeout_s=180,
        ready_fn=lambda: False, sleep_fn=lambda _s: None)
    assert status == "backend_exited"


def test_wait_for_ready_reports_dead_frontend():
    status = launcher.wait_for_ready(
        _FakeProc(), _FakeProc(exited=True), timeout_s=180,
        ready_fn=lambda: False, sleep_fn=lambda _s: None)
    assert status == "frontend_exited"


def test_ensure_env_file_generates_fernet_key_without_cryptography(
        tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("MASTER_KEY=\n", encoding="utf-8")
    monkeypatch.setattr(launcher, "ENV_FILE", env_file)
    monkeypatch.setattr(launcher, "ENV_EXAMPLE", tmp_path / ".env.example")
    monkeypatch.delenv("MASTER_KEY", raising=False)
    # Block cryptography entirely: the launcher runs under the system
    # Python on a fresh Windows machine, where it is absent.
    monkeypatch.setitem(sys.modules, "cryptography", None)
    monkeypatch.setitem(sys.modules, "cryptography.fernet", None)
    launcher.ensure_env_file()
    line = [ln for ln in env_file.read_text(encoding="utf-8").splitlines()
            if ln.startswith("MASTER_KEY=")][0]
    key = line.split("=", 1)[1].strip()
    assert len(base64.urlsafe_b64decode(key)) == 32  # Fernet key shape
    Fernet(key.encode())  # and the backend accepts it


def test_ensure_env_file_tolerates_bom(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_bytes(b"\xef\xbb\xbfMASTER_KEY=\nOTHER=1\n")
    monkeypatch.setattr(launcher, "ENV_FILE", env_file)
    monkeypatch.setattr(launcher, "ENV_EXAMPLE", tmp_path / ".env.example")
    monkeypatch.delenv("MASTER_KEY", raising=False)
    launcher.ensure_env_file()
    text = env_file.read_text(encoding="utf-8")
    assert "OTHER=1" in text
    key = [ln for ln in text.splitlines()
           if ln.startswith("MASTER_KEY=")][0].split("=", 1)[1]
    assert len(base64.urlsafe_b64decode(key)) == 32


def _spawn_listener(port, marker=""):
    code = (
        "import socket, time; "
        "s = socket.socket(); "
        "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); "
        f"s.bind(('127.0.0.1', {port})); s.listen(1); time.sleep(60) "
        f"# {marker}"
    )
    proc = subprocess.Popen([sys.executable, "-c", code])
    for _ in range(50):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.1)
    return proc


def _free_test_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_free_port_never_kills_foreign_app():
    port = _free_test_port()
    proc = _spawn_listener(port)
    try:
        foreign = launcher.free_port(port)
        assert proc.poll() is None, "unrelated app was killed"
        assert proc.pid in foreign
    finally:
        proc.kill()


def test_free_port_clears_stale_sangam():
    port = _free_test_port()
    # Command line carries the Sangam backend marker, like a stale
    # uvicorn from a previous run.
    # P51B116-D: only THIS copy's server may be cleared, so the
    # marker carries this folder's venv interpreter like a real
    # stale backend command line does.
    proc = _spawn_listener(
        port, marker=f"{ROOT}/venv/bin/python -m uvicorn "
                     "backend.main:app")
    try:
        foreign = launcher.free_port(port)
        proc.wait(timeout=10)
        assert foreign == []
    finally:
        if proc.poll() is None:
            proc.kill()


def test_tls_open_url_is_backend_same_origin():
    assert launcher.open_url(tls=False) == "http://127.0.0.1:5500"
    assert launcher.open_url(tls=True) == "https://127.0.0.1:8001"
    env = launcher.backend_env(lan=True, tls=True)
    assert env["SANGAM_OPEN_URL"] == "https://127.0.0.1:8001"
    assert env["PYTHONUTF8"] == "1"


def test_tls_usable_rejects_garbage_cert(tmp_path):
    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    cert.write_text("not a certificate", encoding="utf-8")
    key.write_text("not a key", encoding="utf-8")
    assert launcher.tls_usable(cert, key) is False
    assert launcher.tls_usable(tmp_path / "missing.pem", key) is False


def test_start_bat_keeps_window_open_on_failure():
    bat = (ROOT / "start.bat").read_text(encoding="utf-8")
    assert "if errorlevel 1" in bat
    assert "pause" in bat


# --- stale assets after an update (heuristic HTTP caching) ---

def test_frontend_server_revalidates_every_asset():
    import http.client
    import threading

    spec = importlib.util.spec_from_file_location(
        "serve_frontend_wb", ROOT / "scripts" / "serve_frontend.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)
    server = serve.build_server("127.0.0.1", 0, serve.DEFAULT_ROOT)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        expectations = {
            "/": "no-store",
            "/index.html": "no-store",
            "/js/app.js?v=20261011c": "no-cache",
            "/js/core/state.js": "no-cache",
            "/css/style.css?v=8": "no-cache",
            "/sw.js": "no-cache",
            "/assets/logo.png": "no-cache",
        }
        for path, expected in expectations.items():
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("GET", path, headers={"Accept-Encoding": "gzip"})
            resp = conn.getresponse()
            resp.read()
            assert resp.status == 200, path
            cache = resp.getheader("Cache-Control") or ""
            assert expected in cache, (path, cache)
            assert "max-age" not in cache, (path, cache)
            conn.close()
    finally:
        server.shutdown()
        server.server_close()


def test_backend_static_revalidates_assets():
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.frontend_static import static_file_response

    for rel, query in (("js/app.js", "v=20261011c"),
                       ("css/style.css", "v=8"),
                       ("js/core/state.js", ""),
                       ("sw.js", "")):
        resp = static_file_response(rel, accept_encoding="gzip",
                                    query_string=query)
        assert resp.headers["cache-control"] == "no-cache", rel
    index = static_file_response("index.html", accept_encoding="gzip")
    assert index.headers["cache-control"] == "no-store"


def test_service_worker_forces_revalidation():
    sw = (ROOT / "mainfiles" / "frontend" / "sw.js").read_text(
        encoding="utf-8")
    # P39-MOBILE: revalidation is an explicit ETag exchange now
    # (If-None-Match -> 304 serves cached bytes); freshness is the
    # same, the warm-reload bytes are not. See test_p39_mobile.py.
    assert "If-None-Match" in sw
    assert "cache: 'no-store'" in sw


def test_pricing_never_imports_litellm():
    # First chat turn must not pay the multi-second litellm import
    # (WB-STARTUP) just to look up a price.
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.providers import pricing

    saved_module = sys.modules.pop("litellm", None)
    saved_cache = pricing._table_cache
    pricing._table_cache = None
    try:
        prices = pricing.model_prices("openai/gpt-4o-mini")
        assert prices is not None
        assert prices[0] > 0 and prices[1] > 0
        assert "litellm" not in sys.modules
        assert pricing.model_prices("no-such-model-xyz") is None
    finally:
        pricing._table_cache = saved_cache
        if saved_module is not None:
            sys.modules["litellm"] = saved_module


def test_auth_screen_waits_for_starting_backend():
    auth = (ROOT / "mainfiles" / "frontend" / "js" / "features"
            / "auth" / "auth.js").read_text(encoding="utf-8")
    assert "90000" in auth  # patient deadline, not 3 quick attempts
    assert "still starting" in auth
    assert "Could not reach Sangam" in auth  # honest end state stays


def test_version_check_not_called_before_login():
    appearance = (ROOT / "mainfiles" / "frontend" / "js" / "features"
                  / "settings" / "appearance.js").read_text(
                      encoding="utf-8")
    assert "STORAGE_KEYS.ACCESS_TOKEN" in appearance


def test_config_env_bom_and_db_path_quoting():
    config = (ROOT / "mainfiles" / "backend" / "config.py").read_text(
        encoding="utf-8")
    assert 'env_file_encoding="utf-8-sig"' in config
    assert "_url_quote" in config


def test_sqlite_engine_unquotes_db_path(tmp_path, monkeypatch):
    # A folder with a space and ? must open the DB in that folder,
    # not in a literal %20/%3F sibling (WB-STARTUP).
    import asyncio
    from urllib.parse import quote

    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend import database
    from backend.config import settings

    folder = tmp_path / "My Sangam?files"
    folder.mkdir()
    db_file = folder / "sangam.db"
    url = "sqlite+aiosqlite:///" + quote(db_file.as_posix(), safe="/:")
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    engine = database._create_engine()

    async def _touch():
        from sqlalchemy import text

        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE t (id INTEGER)"))
        await engine.dispose()

    asyncio.run(_touch())
    assert db_file.exists()


def test_log_sink_failure_never_kills_startup(monkeypatch):
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend import main as backend_main

    calls = []

    def flaky_add(sink, enqueue=True, **kwargs):
        calls.append(enqueue)
        if enqueue:
            raise OSError("No space left on device")

    monkeypatch.setattr(backend_main.logger, "add", flaky_add)
    backend_main._add_log_sink(object(), level="INFO")
    assert calls == [True, False]  # fell back to synchronous sink


def test_first_chat_warm_is_background_and_gated():
    source = (ROOT / "mainfiles" / "backend" / "main.py").read_text(
        encoding="utf-8")
    assert "_warm_first_chat_paths" in source
    assert "SANGAM_FIRST_CHAT_WARM" in source
    assert "first_chat_warm_task" in source
