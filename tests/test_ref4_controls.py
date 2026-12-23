"""REF-4 — Controls that tell the truth (D-REF-12..15, M-P33, M-P34).

Pure-Python checks for the showThinking schema migration plus live
browser checks (Playwright + scratch server, mock provider) that
toggle a setting and observe the effect in the other surface:

- theme toggle cycles all four themes with a toast, and the old
  System-loss path is gone;
- showThinking (Settings) and the Tune popover share one store;
- Library capability rows are read-only status + a Features link;
- the friendly-editor-only schema rows are gone from Settings;
- Tune shows a divergence indicator and resets to Settings defaults;
- workspace memory lives in Settings > Privacy & Data, not the picker.

Run via the isolated runner only:
  python scripts/run_isolated_tests.py --cached-embeddings \
      --scratch-dir /dev/shm/sangam-ref4 -- tests/test_ref4_controls.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

os.environ.setdefault("TEST_MODE", "1")

# --------------------------------------------------------------------------
# Pure-Python: showThinking schema migration (D-REF-12)
# --------------------------------------------------------------------------


def test_show_thinking_is_three_way_select():
    """D-REF-12: the boolean form is replaced by Show/Collapse/Hide."""
    from backend.schema_migration import SETTINGS_TABLE, validate_setting_value

    entry = SETTINGS_TABLE["showThinking"]
    assert entry["type"] == "select"
    assert entry["default"] == "collapse"
    assert entry["options"] == ["expand", "collapse", "hide"]
    for value in ("expand", "collapse", "hide"):
        assert validate_setting_value("showThinking", value) is True
    for value in (True, False, "show", "yes", 1):
        assert validate_setting_value("showThinking", value) is False


def test_migrate_settings_resets_legacy_boolean_to_collapse():
    """D-REF-12: a stored boolean migrates to the 'collapse' default.

    Behaviour-preserving by design: the boolean never had an effect
    (the live Tune default was always 'collapse'), so no existing user
    sees a behaviour change. The migration is reported as a reset.
    """
    from backend.schema_migration import migrate_settings

    for stored in (True, False):
        migrated, report = migrate_settings({"showThinking": stored})
        assert migrated["showThinking"] == "collapse"
        assert "showThinking" in report["reset_keys"]
    migrated, _ = migrate_settings({"showThinking": "hide"})
    assert migrated["showThinking"] == "hide"


def _api_client(tmp_path, monkeypatch):
    """Sync TestClient on a scratch file DB (same pattern as
    test_agents.py): the conftest async client fixture does not run
    the app lifespan, so its in-memory DB has no tables."""
    import asyncio

    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/ref4.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def test_put_rejects_boolean_show_thinking(tmp_path, monkeypatch):
    """D-REF-12: the boolean form is dead at the API boundary too."""
    client = _api_client(tmp_path, monkeypatch)
    creds = {"username": "ref4_put", "password": "Ref4-Test-Password-123"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    resp = client.put("/api/user/settings",
                      json={"settings": {"showThinking": True}}, headers=headers)
    assert resp.status_code == 422
    resp = client.put("/api/user/settings",
                      json={"settings": {"showThinking": "hide"}}, headers=headers)
    assert resp.status_code == 200, resp.text


# --------------------------------------------------------------------------
# Live browser checks
# --------------------------------------------------------------------------

pytest.importorskip("playwright")


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def _wait_http(url, timeout=180):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.5)
    raise TimeoutError(f"never came up: {url}")


def _find_chromium():
    """Chromium binary for Playwright when HOME is redirected (isolated
    runner): the browser cache lives under the real home, not the
    fixture home. Returns None to use Playwright's default lookup."""
    for suffix in ("*/.cache/ms-playwright/chromium-*/chrome-linux*/chrome",
                   "*/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"):
        hits = sorted(Path("/home").glob(suffix))
        if hits:
            return str(hits[-1])
    return None


@pytest.fixture(scope="module")
def live_app(tmp_path_factory):
    """Scratch backend (mock provider) + static frontend, module-scoped."""
    scratch = tmp_path_factory.mktemp("ref4-live")
    frontend_port = _free_port()
    backend_port = _free_port()
    frontend = ThreadingHTTPServer(
        ("127.0.0.1", frontend_port),
        partial(_QuietHandler, directory=str(_ROOT / "mainfiles/frontend")))
    frontend.request_queue_size = 64
    threading.Thread(target=frontend.serve_forever, daemon=True).start()
    frontend_url = f"http://127.0.0.1:{frontend_port}"
    backend_url = f"http://127.0.0.1:{backend_port}"
    backend_cwd = scratch / "backend-cwd"
    backend_cwd.mkdir()
    (scratch / "code-workspace").mkdir()
    from cryptography.fernet import Fernet

    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE",
                            "APPDATA", "LOCALAPPDATA", "HOME"}}
    env.update(
        TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
        PYTHONPATH=str(_ROOT / "mainfiles"),
        MASTER_KEY=Fernet.generate_key().decode(),
        DATABASE_URL=f"sqlite+aiosqlite:///{scratch / 'ref4.db'}",
        ALLOWED_ORIGINS=json.dumps([frontend_url, f"http://localhost:{frontend_port}"]),
        FEATURE_MCP="false", FEATURE_LEARNING="true",
        OLLAMA_AUTO_START="false", OLLAMA_BASE_URL="http://127.0.0.1:1",
        VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none", IMAGE_GEN_ENGINE="none",
        DEPLOYMENT_UPDATE_VERSION="1.10.0",
        WORKSPACE_ROOT=str(scratch / "code-workspace"),
    )
    log_path = scratch / "backend.log"
    log = log_path.open("w", encoding="utf-8")
    boot = (
        "import faulthandler; faulthandler.enable(); "
        "from unittest.mock import AsyncMock; "
        "import backend.providers.ollama as local_provider; "
        "local_provider.OllamaProvider.list_models = AsyncMock(return_value=[]); "
        "from backend import providers; "
        "from backend.providers import model_discovery; "
        "providers.fetch_ollama_models = AsyncMock(return_value=[]); "
        "model_discovery._ollama_reachable = AsyncMock(return_value=False); "
        "from backend.api_routes import chat_stream_routes; "
        "chat_stream_routes.recall_with_status = AsyncMock(return_value=([], {})); "
        "chat_stream_routes.extract_from_turn_background = lambda *a, **k: None; "
        "chat_stream_routes.extract_from_turn_llm_background = lambda *a, **k: None; "
        f"import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={backend_port})"
    )
    backend = subprocess.Popen(
        [sys.executable, "-u", "-c", boot], cwd=backend_cwd, env=env,
        stdout=log, stderr=subprocess.STDOUT)
    try:
        _wait_http(backend_url + "/api/health")
        assert backend.poll() is None, f"backend exited; see {log_path}"
        # The backend is single-user: register the one shared account
        # here; each test logs in as it through the UI.
        username = f"ref4_{uuid.uuid4().hex[:8]}"
        password = "Ref4-Test-Password-123"
        _register(backend_url, username, password)
        yield {"frontend_url": frontend_url, "backend_url": backend_url,
               "username": username, "password": password}
    finally:
        backend.terminate()
        try:
            backend.wait(timeout=10)
        except subprocess.TimeoutExpired:
            backend.kill()
        frontend.shutdown()
        log.close()


def _register(backend_url, username, password):
    req = urllib.request.Request(
        backend_url + "/api/auth/register",
        data=json.dumps({"username": username, "password": password}).encode(),
        headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=60) as resp:
            assert resp.status in (200, 201), f"register failed: {resp.status}"
    except urllib.error.HTTPError as exc:
        raise AssertionError(
            f"register HTTP {exc.code}: {exc.read().decode(errors='replace')[:500]}"
        ) from exc


@pytest.fixture()
def page(live_app):
    """A logged-in page for the module's shared user (tests reset the
    settings they depend on at the start)."""
    from playwright.sync_api import sync_playwright

    username = live_app["username"]
    password = live_app["password"]
    executable = _find_chromium()
    with sync_playwright() as pw:
        launch = {"executable_path": executable} if executable else {}
        browser = pw.chromium.launch(**launch)
        context = browser.new_context(viewport={"width": 1440, "height": 900},
                                      service_workers="block")
        context.add_init_script(
            "if (window === window.top) localStorage.setItem('sangam:setup-done', '1');")
        context.add_init_script(
            "if (window === window.top) localStorage.setItem('sangam-api-base', "
            f"{json.dumps(live_app['backend_url'] + '/api')});")
        pg = context.new_page()
        pg.goto(live_app["frontend_url"], wait_until="domcontentloaded", timeout=60000)
        # P9-FLOW: first screen is pure welcome; Begin reveals sign-in.
        # Wait for the auth stage to render (welcome or sign-in)
        # before deciding — checking is_visible() right after goto
        # races the welcome panel's first paint.
        pg.locator("#authBegin, #authUsername").first.wait_for(
            state="visible", timeout=30000)
        begin = pg.locator("#authBegin")
        if begin.count() and begin.first.is_visible():
            begin.first.click()
        pg.locator("#authUsername").fill(username)
        pg.locator("#authPassword").fill(password)
        pg.locator("#authSubmit").click()
        pg.locator("#authOverlay").wait_for(state="hidden", timeout=30000)
        pg.locator("#messageInput").wait_for(state="visible", timeout=30000)
        pg.wait_for_timeout(1200)
        yield pg
        browser.close()


def _get_setting(pg, key):
    return pg.evaluate(
        "async (key) => { const m = await import('/js/shared/settings_store.js');"
        " return m.getSetting(key); }", key)


def _set_setting(pg, key, value):
    pg.evaluate(
        "async ({key, value}) => { const m = await import('/js/shared/settings_store.js');"
        " m.setSetting(key, value); }", {"key": key, "value": value})
    pg.wait_for_timeout(300)


def _open_settings(pg, category):
    # D-SB-13: the footer Settings button is gone — Settings opens via
    # the Ctrl+, shortcut (same openSettings() path the palette uses).
    pg.keyboard.press('Control+,')
    pg.locator(".sp-page").wait_for(state="visible", timeout=10000)
    pg.wait_for_timeout(800)
    cat = pg.locator(f".sp-cat[data-cat='{category}']")
    if cat.count():
        cat.first.click()
        pg.wait_for_timeout(800)


def _go_chat(pg):
    tab = pg.locator("[data-tab-id='main']")
    if tab.count():
        tab.first.click()
        pg.locator("#messageInput").wait_for(state="visible", timeout=15000)
        pg.wait_for_timeout(600)


def _toast_text(pg):
    return pg.locator(".toast").last.text_content() if pg.locator(".toast").count() else ""


# ------------------------------------------------------------------ D-REF-13


def test_theme_toggle_cycles_all_five_with_toast(page):
    """D-REF-13: Dark -> Light -> System -> High contrast -> OLED black
    (P7-11b added OLED to the cycle), toast each time.

    D-SB-2: the sidebar-footer toggle is gone, so the cycle is driven
    through its surviving path — the Ctrl+Shift+T shortcut (same
    toggleTheme, appearance.js:66). The mobile-topbar [data-theme-toggle]
    button is the other surviving mouse path.
    """
    _set_setting(page, "theme", "dark")
    page.wait_for_timeout(1200)
    for expected, label in (("light", "Theme: Light"), ("system", "Theme: System"),
                            ("contrast", "Theme: High contrast"),
                            ("oled", "Theme: OLED black"), ("dark", "Theme: Dark")):
        page.keyboard.press("Control+Shift+T")
        page.wait_for_timeout(300)
        assert _get_setting(page, "theme") == expected
        assert label in _toast_text(page), f"no toast for {expected}"
    assert page.evaluate(
        "document.documentElement.getAttribute('data-theme')") == "dark"


def test_theme_toggle_preserves_system_and_high_contrast(page):
    """D-REF-13 (old System-loss path is gone): one click from System
    must not destroy it, and one click from High contrast must not
    destroy that either.

    D-SB-2: driven via Ctrl+Shift+T (see the test above) — the removed
    footer toggle is not the behaviour under test; the cycle is.
    """
    _set_setting(page, "theme", "system")
    page.wait_for_timeout(1200)
    page.keyboard.press("Control+Shift+T")
    page.wait_for_timeout(300)
    assert _get_setting(page, "theme") == "contrast"
    page.keyboard.press("Control+Shift+T")
    page.wait_for_timeout(300)
    assert _get_setting(page, "theme") == "oled"  # P7-11b cycle member
    _set_setting(page, "theme", "contrast")
    page.wait_for_timeout(1200)
    assert page.evaluate(
        "document.documentElement.hasAttribute('data-high-contrast')") is True
    page.keyboard.press("Control+Shift+T")
    page.wait_for_timeout(300)
    assert _get_setting(page, "theme") == "oled"


# ------------------------------------------------------------------ D-REF-12


def test_show_thinking_setting_and_tune_share_one_store(page):
    """D-REF-12, toggle-setting-then-observe, both directions.

    Settings row is a 3-way select (Show/Collapse/Hide, default
    Collapse); changing it updates the Tune popover's Thinking block
    control and the shared localStorage pref, and vice versa.
    """
    # Start from the default so the test is independent of run order.
    _set_setting(page, "showThinking", "collapse")
    page.wait_for_timeout(1200)
    _open_settings(page, "chat")
    row = page.locator(".sp-setting-row[data-key='showThinking']")
    assert row.count() == 1
    select = row.locator("select")
    assert select.input_value() == "collapse"
    assert [o.text_content() for o in select.locator("option").all()] == [
        "Show", "Collapse", "Hide"]
    select.select_option("hide")
    page.wait_for_timeout(400)
    assert page.evaluate("localStorage.getItem('sangam:thinking-display')") == "hide"
    assert _get_setting(page, "showThinking") == "hide"
    _go_chat(page)
    # P46-CHAT calm composer: Tune lives behind More.
    page.locator("#composerMoreBtn").click()
    page.locator("#tuneBtn").click()
    page.wait_for_timeout(600)
    assert page.locator("#tuneThinking").input_value() == "hide"
    page.locator("#tuneThinking").select_option("expand")
    page.wait_for_timeout(400)
    assert page.evaluate("localStorage.getItem('sangam:thinking-display')") == "expand"
    page.keyboard.press("Escape")
    _open_settings(page, "chat")
    row = page.locator(".sp-setting-row[data-key='showThinking']")
    assert row.locator("select").input_value() == "expand"
    assert _get_setting(page, "showThinking") == "expand"


# ------------------------------------------------------------------ D-REF-14


def _open_library_extensions(page, kind=None):
    _go_chat(page)
    # D-SB-12: the rail is gone — Library opens from the palette.
    page.keyboard.press('Control+p')
    page.locator('#paletteInput').fill('Open Library')
    page.locator('#paletteInput').press('Enter')
    page.wait_for_timeout(800)
    ext = page.locator(".library-tab[data-libtab='extensions']")
    if ext.count():
        ext.first.click()
    page.wait_for_timeout(1000)
    if kind:
        page.locator("#libKindFilter").select_option(kind)
        page.wait_for_timeout(600)


def test_library_capability_rows_are_read_only(page):
    """D-REF-14: capability rows have no toggle; flag-backed rows show
    the enforced On/Off state plus a link to Settings -> Features."""
    _open_library_extensions(page, kind="capability")
    rows = page.locator(".sg-card")  # P7-UI-2 card grid
    assert rows.count() == 7
    assert page.locator(".sg-card input[data-toggle-ext]").count() == 0
    voice = page.locator(".sg-card", has_text="capability:voice")
    assert voice.locator("[data-capability-flag='voice']").text_content() == "On"
    assert voice.locator("[data-lib-features-link]").count() == 1
    assert voice.locator("[data-lib-features-link]").text_content() == \
        "Settings → Features"
    memory = page.locator(".sg-card", has_text="capability:memory")
    assert "Always on" in memory.text_content()
    # Plain words now: "Always available", not "Not toggleable".
    assert "Always available" in memory.text_content()
    assert "Not toggleable" not in memory.text_content()
    assert memory.locator("[data-lib-features-link]").count() == 0
    # The link opens Settings at the Features section.
    voice.locator("[data-lib-features-link]").click()
    page.wait_for_timeout(1200)
    assert page.locator(".sp-section-title", has_text="Features").count() >= 1
    assert page.locator("[data-feature='voice']").count() == 1
    # Toggling Voice in Features is reflected back in Library.
    # The toggle is a label.switch wrapping the checkbox (a real user
    # clicks the switch; clicking the input directly is intercepted by
    # the label). Assert the checkbox state, not aria-pressed — that
    # attribute belonged to the button-era toggle and is gone with the
    # switch markup.
    page.locator(".sp-setting-row", has_text="Voice").locator("label.switch").click()
    page.wait_for_timeout(800)
    assert page.locator("[data-feature='voice']").is_checked() is False
    _open_library_extensions(page, kind="capability")
    voice = page.locator(".sg-card", has_text="capability:voice")
    assert voice.locator("[data-capability-flag='voice']").text_content() == "Off"
    # Restore Voice so later tests in this module see the default flags.
    _open_settings(page, "agents")
    page.locator(".sp-setting-row", has_text="Voice").locator("label.switch").click()
    page.wait_for_timeout(800)
    assert page.locator("[data-feature='voice']").is_checked() is True


# ------------------------------------------------------------------ D-REF-15


def test_friendly_editor_only_rows_are_gone(page):
    """D-REF-15: no schema rows for customShortcuts, customThemeTokens
    or routingCostCapUsd; P51B84-SETTINGS removed the Advanced JSON
    duplicate editor for routing/combos (the friendly editor is the
    one place); search for 'cost cap' lands on the Routes control."""
    _open_settings(page, "general")
    assert page.locator(".sp-setting-row[data-key='customShortcuts']").count() == 0
    assert page.locator(".sp-setting-row[data-key='customThemeTokens']").count() == 0
    _open_settings(page, "appearance")
    assert page.locator(".sp-setting-row[data-key='customThemeTokens']").count() == 0
    _open_settings(page, "models")
    assert page.locator(".sp-setting-row[data-key='routingCostCapUsd']").count() == 0
    # P7-UI-2 grouped settings: routing keys live in the Routing group.
    page.locator("[data-settings-group='routing']").click()
    page.wait_for_timeout(600)
    assert page.locator(".sp-setting-row[data-key='routingRules']").count() == 0
    assert page.locator(".sp-setting-row[data-key='modelCombos']").count() == 0
    assert page.locator("#routeAdd").count() == 1
    # Search still finds the cost-cap editor, not a schema row.
    search = page.locator("#spSearchInput")
    search.fill("cost cap")
    page.wait_for_timeout(600)
    assert page.locator(".sp-setting-row[data-key='routingCostCapUsd']").count() == 0
    assert page.locator("text=Per-run cost cap").count() >= 1


# ------------------------------------------------------------------ M-P33


def test_tune_divergence_indicator_and_reset(page):
    """M-P33: Tune values diverging from Settings defaults are named
    in place, and 'Reset to defaults' restores them."""
    _set_setting(page, "defaultTemperature", 1.2)
    _set_setting(page, "defaultMaxTokens", "2048")
    _go_chat(page)
    # P46-CHAT calm composer: Tune lives behind More.
    page.locator("#composerMoreBtn").click()
    page.locator("#tuneBtn").click()
    page.wait_for_timeout(600)
    divergence = page.locator("[data-tune-divergence]")
    # Live values (0.7 / Auto from startup) already diverge from the
    # new defaults; the indicator names both.
    assert divergence.is_visible()
    assert "temperature 0.7 (default 1.2)" in divergence.text_content()
    assert "longest reply Auto (default 2048)" in divergence.text_content()
    page.locator("#tuneTokens").select_option("512")
    page.wait_for_timeout(400)
    assert "longest reply 512 (default 2048)" in divergence.text_content()
    page.locator("[data-tune-reset]").click()
    page.wait_for_timeout(400)
    assert page.locator("#tuneTokens").input_value() == "2048"
    assert page.locator("#tuneTemp").input_value() == "1.2"
    assert not divergence.is_visible()
    assert page.locator("[data-tune-reset]").text_content() == "Reset to defaults"


# ------------------------------------------------------------------ M-P34


def test_workspace_memory_lives_in_privacy_not_picker(page):
    """M-P34: the '+' picker has no workspace/draft toggles; Privacy &
    Data > Data retention has the workspace-memory checkbox, wired to
    the same store (enabling writes the session key, disabling clears
    it)."""
    _go_chat(page)
    page.locator("#tabAdd").click()
    page.wait_for_timeout(600)
    picker = page.locator("#tabPicker")
    assert "Remember open workspaces" not in picker.text_content()
    assert "Recover Chat drafts" not in picker.text_content()
    assert "Recover Documents drafts" not in picker.text_content()
    page.keyboard.press("Escape")
    _open_settings(page, "privacy")
    retention = page.locator("section[aria-label='Data retention']")
    checkbox = retention.locator("[data-privacy-workspace-memory]")
    assert checkbox.count() == 1
    assert checkbox.is_enabled()
    assert checkbox.is_checked() is False

    def has_session_key():
        return page.evaluate(
            "() => Object.keys(localStorage).some((k) => k.startsWith('sangam:workspaces:'))")

    assert has_session_key() is False
    checkbox.check()
    page.wait_for_timeout(400)
    assert has_session_key() is True
    checkbox.uncheck()
    page.wait_for_timeout(400)
    assert has_session_key() is False
