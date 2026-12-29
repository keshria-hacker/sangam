"""Isolated browser for the actual Sangam shell with a deterministic stream."""
import re
import shutil
from contextlib import contextmanager
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / 'mainfiles/frontend'


def _find_chromium():
    """Chromium binary for Playwright when HOME is redirected (isolated
    runner): the browser cache lives under the real home, not the
    fixture home. Same lookup as test_ref4_controls._find_chromium.
    Returns None to use Playwright's default lookup."""
    found = shutil.which("chromium") or shutil.which("chromium-browser")
    if found:
        return found
    # Headless shell first: full Chrome creates a SingletonSocket under
    # TMPDIR and aborts ("Socket path too long") when the isolated
    # scratch path is deep; the headless shell is Playwright's own
    # headless binary and has no singleton socket.
    for suffix in ("*/.cache/ms-playwright/chromium_headless_shell-*/"
                   "chrome-headless-shell-linux64/chrome-headless-shell",
                   "*/.cache/ms-playwright/chromium-*/chrome-linux*/chrome",
                   "*/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"):
        hits = sorted(Path("/home").glob(suffix))
        if hits:
            return str(hits[-1])
    return None


@contextmanager
def shell(width, height):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        executable = _find_chromium()
        launch = {"executable_path": executable} if executable else {}
        browser = pw.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": width, "height": height},
                                has_touch=width <= 640)
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def serve(route):
            path = route.request.url.partition('http://localhost/')[2].split('?')[0]
            if not path:
                # Mount just the workspace modules, without login or app bootstrap.
                html = (FRONTEND / 'index.html').read_text(encoding='utf-8')
                html = re.sub(r'<script type="module" src="js/app.js[^"]*"></script>', '', html)
                return route.fulfill(body=html, content_type="text/html")
            file = FRONTEND / path
            if file.is_file() and file.resolve().is_relative_to(FRONTEND):
                return route.fulfill(path=file)
            return route.fulfill(json=[])

        page.route("**/*", serve)
        page.goto("http://localhost/")
        yield page
        assert not errors
        browser.close()


def mount(page):
    page.evaluate("""async () => {
        document.querySelector('#authOverlay').hidden = true;
        document.querySelector('#authOverlay').style.display = 'none';
        document.querySelector('.app-shell').inert = false;
        document.querySelector('#surfaceStyles').media = 'all';
        (await import('/js/features/sidebar/sidebar.js')).initSidebar();
        const state = await import('/js/core/state.js');
        const model = {id: 'fixture', name: 'Fixture', provider: 'local'};
        state.setModels([model]);
        state.selectModel(model);
        const recovery = await import('/js/features/chat/draft_recovery.js');
        recovery.initDraftRecovery('fixture');
        const tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        const chat = await import('/js/features/chat/chat.js');
        const space = chat.createChatWorkspace(state.pinnedChatWorkspaceState,
          () => document.querySelector('#chatView'));
        space.initChatEvents();
        space.recoverWorkspaceDrafts();
    }""")
