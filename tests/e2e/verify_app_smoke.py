"""Portable real-app smoke test using an isolated source snapshot and test provider.

Run with an interpreter containing backend dependencies and Playwright:
    venv/Scripts/python.exe -u tests/e2e/verify_app_smoke.py
Add --zoom-only to run just startup and the keyboard and page zoom check.
Add --visual-only to compare Chat shell screenshots, or
--update-visual-baselines to explicitly capture new platform references.
Add --code-document-only to run the fenced-code Documents interaction.
Add --auto-search-only to run the automatic web-search check.
Add --design-preview-only to check live Design previews and downloads.
Add --perf-only to measure the generation indicator and TTFT with the mock provider.
Add --continue-retry-only to run the continue/retry cluster (SG-0369/0378/0379/0388).
Add --eval-only to run the multi-model-eval cluster (SG-0712/0713/0714).
No .env, user database, uploads, runtime settings or credentials are copied.
Artifacts are retained in ignored test-results/app-smoke for diagnosis.
The isolated application snapshot and its database use native temporary storage.
"""
import argparse
import base64
import csv
import functools
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from contextlib import nullcontext, suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
GENERATED_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1sAAAAASUVORK5CYII="
DESIGN_FIXTURE = ('<!doctype html><title>Saved Design</title><link rel="stylesheet" href="styles/preview.css">'
                  '<script defer src="preview.js"></script><h1>Private Design fixture</h1>'
                  '<img src="pixel.png" alt="Fixture preview image">')

def _audio_fixture():
    clip = io.BytesIO()
    with wave.open(clip, 'wb') as writer:
        writer.setparams((1, 2, 24_000, 0, 'NONE', 'not compressed'))
        writer.writeframes(b'\x00\x00\x50\x00' * 32)
    return base64.b64encode(clip.getvalue()).decode('ascii')


GENERATED_WAV = _audio_fixture()

def _route_collector(routes):
    """Playwright route handler that records matching routes.

    A plain function, NOT a bare ``list.append``: Playwright 1.64's
    ``wrap_handler`` does ``setattr(handler, ...)``, which raises
    ``AttributeError`` on builtin bound methods. FIN-7's ruff PLW0108
    auto-fix inlined every recording lambda to a bare ``.append`` and
    broke the smoke run at startup (and the tabs run at its first such
    site); FIN-10 (D-FIN10-1) routes every recording handler through
    here. ``tests/test_smoke_route_handlers.py`` pins it.
    """
    def handler(route):
        routes.append(route)
    return handler



def _open_composer_more(scope):
    """P39-CHATFIX: secondary composer controls (sources, web search,
    tool selection, background, temporary, activity, token counter)
    live behind the More pill, collapsed on load. Open it (only if
    closed) exactly as a user reaching those controls would."""
    # RAA seam: page scope means the MAIN composer's More, by id and
    # only while visible. The first role match could be a hidden
    # workspace pane's More (aria-expanded already true there), so
    # the old loop never clicked anything, returned silently after
    # 10 s, and #modeBtn stayed invisible for its 30 s timeout
    # (469 PASS, then failure). A momentary count of 0 during a
    # chat re-render likewise broke out instead of waiting.
    page = scope if hasattr(scope, 'wait_for_timeout') else scope.page
    if page is scope:
        more = scope.locator('#composerMoreBtn').filter(visible=True)
    else:
        more = scope.get_by_role(
            'button', name=re.compile(r'^More message options'),
        ).filter(visible=True)
    # P51-FIX: a chat load finishing after the click can reset the
    # menu closed; retry until it is actually open, as a user would.
    # PPT merge seam: check this scope's own panel — a workspace
    # pane's More is not the main composer's #composerMore. Open
    # means really on screen (getClientRects), not merely
    # hidden=false inside a hidden tab view.
    def _is_open():
        if not more.count():
            return False
        if more.first.get_attribute(
                'aria-expanded', timeout=2000) != 'true':
            return False
        if page is scope:
            return page.evaluate(
                "(() => { const el = document.querySelector("
                "'#composerMore'); return !!el && !el.hidden "
                "&& el.getClientRects().length > 0; })()")
        panel = scope.locator('[data-chat-field="composerMore"]')
        return bool(panel.count()) and panel.first.evaluate(
            'el => !el.hidden && el.getClientRects().length > 0')
    for _ in range(40):
        if _is_open():
            return more
        if more.count() and more.first.get_attribute(
                'aria-expanded', timeout=2000) != 'true':
            with suppress(Exception):  # view switched mid-click; loop re-checks
                more.first.click(timeout=2000)
        page.wait_for_timeout(500)
    state = page.evaluate('''() => {
        const btn = document.querySelector('#composerMoreBtn');
        const panel = document.querySelector('#composerMore');
        const rect = btn?.getBoundingClientRect();
        const hit = rect && document.elementFromPoint(
            rect.x + rect.width / 2, rect.y + rect.height / 2);
        return {
            btnAria: btn?.getAttribute('aria-expanded'),
            btnRect: rect && [rect.x, rect.y, rect.width, rect.height],
            hit: hit && (hit.id || hit.className || hit.tagName),
            panelHidden: panel?.hidden,
            panelRects: panel?.getClientRects().length,
            chatViewHidden: document.querySelector('#chatView')?.hidden,
            activeTab: document.querySelector(
                '[data-tab-id][aria-selected="true"]')?.dataset.tabId,
            openDialogs: [...document.querySelectorAll('dialog[open]')]
                .map((d) => d.id || d.className),
            historyState: history.state,
            moreButtons: [...document.querySelectorAll(
                '.composer-more-btn')].map((b) => [
                    b.id || b.dataset.chatField,
                    b.getAttribute('aria-expanded'),
                    b.getClientRects().length]),
        };
    }''')
    raise AssertionError(f'composer More menu did not open: {state}')

def _open_chat_tools(page):
    """Find/Instructions/Branches/Compare live in the Chat tools menu;
    a chat load finishing late can reset it closed, so retry as a
    user would until it is actually open (PR #25 smoke flake)."""
    tools = page.get_by_role('button', name='Chat tools')
    for _ in range(20):
        if tools.first.get_attribute('aria-expanded') == 'true':
            return
        tools.first.press('Enter')
        page.wait_for_timeout(250)
    raise AssertionError('Chat tools menu did not open')

def _close_inspector(page):
    """A toast's dismiss button can sit over the inspector close and
    hovering it pauses auto-dismiss; clear toasts first, as a user
    dismissing the notification would."""
    for _ in range(10):
        toast_closes = page.locator('.toast-close')
        if not toast_closes.count():
            break
        try:
            toast_closes.first.click(timeout=2000)
        except Exception:
            break
    page.get_by_role('button', name='Close inspector').click()


class SmokeDirectory(tempfile.TemporaryDirectory):
    def cleanup(self):
        # Windows may release a terminated child process's working-directory
        # handle shortly after taskkill returns. Retry only permission errors;
        # keep persistent locks and all other cleanup failures visible.
        for attempt in range(20):
            try:
                return super().cleanup()
            except PermissionError:
                if os.name != 'nt' or attempt == 19:
                    raise
                time.sleep(0.25)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        # Reload and browser shutdown can cancel an in-flight static response.
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


class SmokeFrontendServer(ThreadingHTTPServer):
    # Chromium requests several frontend modules in parallel on startup.
    request_queue_size = 64


def register_smoke_account(backend_url):
    account = {'username': 'smokeuser', 'password': 'Smoke-Test-Password-123'}
    request = urllib.request.Request(
        backend_url + '/api/auth/register',
        data=json.dumps(account).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=60) as response:
        assert response.status in (200, 201), f'Registration failed: {response.status}'
        response.read()


def verify_code_document_action(page):
    fixtures = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in fixtures):
        print('SKIP: Opening fenced Chat code needs the pinned parser and sanitizer.', flush=True)
        return
    for fixture in fixtures:
        page.add_script_tag(path=str(fixture))
    code = 'def sample():\n    return "<sample>"\n'
    chat_id = page.evaluate('''async (content) => {
        const {apiPost} = await import('/js/shared/http.js');
        const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
        const chat = await (await apiPost('/chats', {title: 'Fenced code fixture', model: 'mock::smoke-test'})).json();
        await apiPost('/chats/' + chat.id + '/messages', {messages: [
            {role: 'user', content: 'Show a sample function.'},
            {role: 'assistant', content},
        ]});
        await loadChatList();
        return chat.id;
    }''', f'```python\n{code}```')
    page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
    draft = page.locator('#messageInput')
    open_code = page.get_by_role('button', name='Open code in Documents')
    page.get_by_role('button', name='More code actions').click()
    expect(open_code).to_be_visible()
    draft.fill('Keep this draft while reviewing code')
    route_pattern = f'**/api/chats/{chat_id}/messages/*/code-document'
    page.route(route_pattern, lambda route: route.fulfill(status=503, json={'detail': 'Fixture unavailable'}))
    page.get_by_role('button', name='More code actions').click()
    open_code.press('Enter')
    expect(page.locator('.code-document-status')).to_have_text('Could not save code. Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
    page.unroute(route_pattern)
    page.get_by_role('button', name='More code actions').click()
    with page.expect_response(lambda response: response.url.endswith('/code-document')
                              and response.request.method == 'POST') as saved:
        open_code.press('Enter')
    assert saved.value.status == 200
    artifact_id = saved.value.json()['id']
    assert saved.value.request.post_data_json == {
        'language': 'python', 'content': code,
    }
    editor = page.locator('[role="tabpanel"]:visible #ceContent')
    expect(editor).to_have_value(code)
    # P38-ARTIFACT-PANEL: code opens in Documents beside Chat; both
    # tabs are selected and focus moves into the panel.
    expect(page.get_by_role(
        'tab', name='Documents, shown beside current tab')).to_have_attribute(
            'aria-selected', 'true')
    expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
    expect(page.get_by_role(
        'tabpanel', name='Documents, shown beside current tab')).to_be_focused()
    page.locator('#mainTab').click()
    expect(draft).to_have_value('Keep this draft while reviewing code')
    page.locator('#newChatBtn').click()
    page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
    page.get_by_role('button', name='More code actions').click()
    expect(open_code).to_be_visible()
    expect(draft).to_have_value('Keep this draft while reviewing code')
    with page.expect_response(lambda response: response.url.endswith('/code-document')
                              and response.request.method == 'POST') as reopened:
        open_code.press('Enter')
    assert reopened.value.json() == saved.value.json()
    expect(editor).to_have_value(code)
    assert page.evaluate('''async (id) => {
        const {apiFetch} = await import('/js/shared/http.js');
        const {artifacts} = await (await apiFetch('/artifacts?type=code&q=Chat%20code')).json();
        return artifacts.filter(({title}) => title === 'Chat code (python)')
            .map(({id}) => id).join(',') === id;
    }''', artifact_id)
    page.locator('#mainTab').click()
    print('PASS: fenced Chat code reopens the same document after reload and keeps the draft through save failure and retry', flush=True)


def verify_code_completeness(page):
    """SG-0246: a complete generated file round-trips through
    save/reopen with no warning; a truncated file warns and still
    saves verbatim."""
    fixtures = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in fixtures):
        print('SKIP: Complete-file generation needs the pinned parser and sanitizer.', flush=True)
        return
    for fixture in fixtures:
        page.add_script_tag(path=str(fixture))
    complete = 'def sample(x):\n    return x + 1\n'
    truncated = 'def sample(x):\n    return x +\n'
    chat_id = page.evaluate('''async (args) => {
        const {apiPost} = await import('/js/shared/http.js');
        const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
        const chat = await (await apiPost('/chats', {title: 'Completeness fixture', model: 'mock::smoke-test'})).json();
        await apiPost('/chats/' + chat.id + '/messages', {messages: [
            {role: 'user', content: 'Show a complete sample function.'},
            {role: 'assistant', content: args.complete},
            {role: 'user', content: 'Show a truncated sample function.'},
            {role: 'assistant', content: args.truncated},
        ]});
        await loadChatList();
        return chat.id;
    }''', {'complete': f'```python\n{complete}```',
            'truncated': f'```python\n{truncated}```'})
    page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
    open_code = page.get_by_role('button', name='Open code in Documents')
    expect(open_code).to_have_count(2)
    # Complete file: saves, reopens byte-identical, no warning.
    with page.expect_response(lambda response: response.url.endswith('/code-document')
                              and response.request.method == 'POST') as saved:
        open_code.first.press('Enter')
    assert saved.value.status == 200
    assert saved.value.json()['completeness'] == {'complete': True, 'issues': []}
    editor = page.locator('[role="tabpanel"]:visible #ceContent')
    expect(editor).to_have_value(complete)
    expect(page.locator('.code-document-status').first).to_have_text('')
    page.locator('#mainTab').click()
    # Truncated file: warns, still saves verbatim.
    expect(open_code.nth(1)).to_be_visible()
    with page.expect_response(lambda response: response.url.endswith('/code-document')
                              and response.request.method == 'POST') as saved_bad:
        open_code.nth(1).press('Enter')
    assert saved_bad.value.status == 200
    completeness = saved_bad.value.json()['completeness']
    assert completeness['complete'] is False
    assert any('does not parse' in issue for issue in completeness['issues'])
    expect(page.locator('.code-document-status').nth(1)).to_contain_text('looks incomplete')
    expect(page.locator('.code-document-status').nth(1)).to_contain_text('saved as-is')
    expect(editor).to_have_value(truncated)
    page.locator('#mainTab').click()
    print('PASS: complete generated file round-trips with no warning; truncated file warns and saves verbatim', flush=True)


def verify_file_links(page):
    """SG-0249: generated file mentions render as links to the actual
    files; the linkifier links only known files, never code fences."""
    # The pinned parser/sanitizer are the markdown libs the renderer
    # needs — without them replies render as escaped plaintext and
    # no link can appear (same SKIP pattern as the code-document check).
    fixtures = [ROOT / 'test-results' / name for name in ('marked-15.0.7.min.js', 'purify-3.2.4.min.js')]
    if not all(path.is_file() for path in fixtures):
        print('SKIP: File links need the pinned parser and sanitizer.', flush=True)
        return
    for fixture in fixtures:
        page.add_script_tag(path=str(fixture))
    unit = page.evaluate('''async () => {
        const {linkFilePaths, setKnownWorkspaceFiles} = await import('/js/shared/markdown.js');
        setKnownWorkspaceFiles(['app/core.py', 'web/utils.js']);
        return {
          known: linkFilePaths('<p>See app/core.py for the helper.</p>'),
          unknown: linkFilePaths('<p>See docs/nope.py for details.</p>'),
          fence: linkFilePaths('<pre><code>app/core.py</code></pre>'),
          inline: linkFilePaths('<p>Use <code>app/core.py</code> here.</p>'),
          existing: linkFilePaths('<p><a href="https://example.com/x.py">app/core.py</a></p>'),
          dotted: linkFilePaths('<p>See ./web/utils.js next.</p>'),
          trailing: linkFilePaths('<p>Updated app/core.py.</p>'),
          xss: linkFilePaths('<p>See app/core.py &lt;script&gt;alert(1)&lt;/script&gt; here.</p>'),
        };
    }''')
    assert 'data-file-path="app/core.py"' in unit['known']
    assert 'md-file-link' in unit['known']
    assert 'md-file-link' not in unit['unknown']
    assert 'md-file-link' not in unit['fence']
    assert 'md-file-link' not in unit['inline']
    assert 'md-file-link' not in unit['existing']
    assert 'data-file-path="web/utils.js"' in unit['dotted']
    assert 'data-file-path="app/core.py"' in unit['trailing']
    assert unit['trailing'].endswith('.</p>')  # trailing period stays outside the link
    assert 'data-file-path="app/core.py"' in unit['xss']
    assert '<script' not in unit['xss']  # the payload stays escaped text, never a live element
    print('PASS: file linkifier links known paths only, never code fences or existing links', flush=True)
    # End-to-end: Knowledge loads the graph (populating the registry),
    # then a scripted reply mentioning fixture paths renders links,
    # and clicking one opens Knowledge on the file's symbol.
    # D-SB-12: the rail is gone — Knowledge opens from the palette.
    page.keyboard.press('Control+p')
    page.locator('#paletteInput').fill('Open Knowledge')
    page.locator('#paletteInput').press('Enter')
    knowledge = page.locator('#tabbody-tool-knowledge')
    knowledge.locator('#knIncludeCode').check()
    graph = knowledge.locator('#knGraph')
    expect(graph).to_have_attribute('aria-busy', 'false', timeout=30000)
    expect(graph).to_contain_text('formatPrice')
    page.locator('#mainTab').click()
    chat_id = page.evaluate('''async (content) => {
        const {apiPost} = await import('/js/shared/http.js');
        const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
        const chat = await (await apiPost('/chats', {title: 'File links fixture', model: 'mock::smoke-test'})).json();
        await apiPost('/chats/' + chat.id + '/messages', {messages: [
            {role: 'user', content: 'Where is the helper?'},
            {role: 'assistant', content},
        ]});
        await loadChatList();
        return chat.id;
    }''', 'The helper lives in app/core.py and prices in web/utils.js.')
    page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').click()
    core_link = page.locator('a.md-file-link', has_text='app/core.py')
    expect(core_link).to_be_visible()
    expect(page.locator('a.md-file-link', has_text='web/utils.js')).to_be_visible()
    core_link.click()
    expect(knowledge.locator('#knDetail h4')).to_have_text('helper', timeout=10000)
    print('PASS: generated file mentions link to the actual file in Knowledge', flush=True)


def verify_perf_generation_indicator(page):
    """D-PERF-1 (SG-0546): the generating indicator paints before I/O.
    The send path sets the generating state synchronously and yields one
    macrotask so the stop button paints before stream I/O begins — the
    indicator must be visible within 250 ms of the click, while the mock
    provider is still streaming (the check waits for the generation to
    finish after). Measured 114 ms on the first send: the dynamic
    routes.js import + the /api/routing/evaluate round-trip run before
    the indicator by design — the indicator is only set once generation
    is committed, so a routing abort never flashes a false "Generating"
    state. Steady-state sends skip the import. Readiness first: Send stays disabled until the chat
    history load is ready (updateSendAvailability), and the model button
    must show the mock model — a send with no model selected returns
    early with a toast instead of generating. The click itself goes
    through Playwright (like the escalation check); an in-page observer
    records the click timestamp and the indicator timestamp, so the
    measurement is not inflated by the round-trip between test and page."""
    expect(page.locator('#sendBtn')).to_be_enabled(timeout=30000)
    expect(page.locator('#modelSelectorBtn')).to_contain_text('Mock (smoke test)', timeout=30000)
    # The Send click listener attaches in initChatEvents, which also fills
    # the token counter — an empty counter means init has not run yet and
    # the click would do nothing. (Static HTML leaves Send enabled.)
    expect(page.locator('#tokenCounter')).not_to_be_empty(timeout=30000)
    page.locator('#messageInput').fill('Perf probe: what is two plus two?')
    page.evaluate('''() => {
      window.__perfIndicatorMs = null;
      window.__perfClickT0 = null;
      document.querySelector('#sendBtn').addEventListener('click',
        () => { window.__perfClickT0 = performance.now(); }, {once: true});
      const loop = () => {
        if (window.__perfClickT0 === null) { requestAnimationFrame(loop); return; }
        const stop = document.querySelector('#stopBtn');
        if ((stop && stop.offsetParent !== null) || document.title.startsWith('Generating')) {
          window.__perfIndicatorMs = performance.now() - window.__perfClickT0;
          return;
        }
        if (performance.now() - window.__perfClickT0 < 5000) requestAnimationFrame(loop);
      };
      requestAnimationFrame(loop);
    }''')
    page.locator('#sendBtn').click()
    # Poll from Python: wait_for_function(string) is blocked by the app CSP.
    deadline = time.time() + 6
    while page.evaluate("window.__perfIndicatorMs") is None and time.time() < deadline:
        page.wait_for_timeout(25)
    if page.evaluate("window.__perfIndicatorMs") is None:
        state = page.evaluate('''() => ({
          title: document.title,
          sendDisabled: document.querySelector('#sendBtn')?.disabled,
          stopDisplay: document.querySelector('#stopBtn')?.style.display,
          modelButton: document.querySelector('#modelSelectorBtn')?.textContent?.trim(),
          toast: document.querySelector('[data-test-id="toast"], [role="status"]')?.textContent?.trim() || null,
        })''')
        raise AssertionError(f"generation indicator never appeared: {state}")
    result = page.evaluate("({ms: window.__perfIndicatorMs, title: document.title})")
    assert result['ms'] is not None, result
    assert result['ms'] <= 250, result
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    print(f"PASS: generation indicator visible {round(result['ms'], 1)}ms after Send (title: {result['title']!r})", flush=True)


def verify_perf_ttft_mock(page):
    """D-PERF-1 (SG-0210): time-to-first-token in the real app with the
    mock provider — click Send to first assistant text on screen, 5 fresh
    chats. Budgets (local app, deterministic provider): median <= 1000 ms,
    p95 <= 2000 ms. Live-provider TTFT stays BLOCKED (see the row's
    decision text); this is the local-provider portion only."""
    samples = []
    for i in range(5):
        page.locator('#newChatBtn').click()
        expect(page.locator('#sendBtn')).to_be_enabled(timeout=30000)
        expect(page.locator('#modelSelectorBtn')).to_contain_text('Mock (smoke test)', timeout=30000)
        expect(page.locator('#tokenCounter')).not_to_be_empty(timeout=30000)
        page.locator('#messageInput').fill(f'Perf TTFT probe {i}: explain context windows briefly.')
        page.evaluate('''() => {
          window.__perfFirstTokenMs = null;
          window.__perfClickT0 = null;
          document.querySelector('#sendBtn').addEventListener('click',
            () => { window.__perfClickT0 = performance.now(); }, {once: true});
          const loop = () => {
            if (window.__perfClickT0 === null) { requestAnimationFrame(loop); return; }
            const el = document.querySelector('#messages [data-test-id="msg-assistant"] [data-test-id="assistant-response"]');
            if (el && el.textContent.trim().length > 0) {
              window.__perfFirstTokenMs = performance.now() - window.__perfClickT0;
              return;
            }
            if (performance.now() - window.__perfClickT0 < 30000) requestAnimationFrame(loop);
          };
          requestAnimationFrame(loop);
        }''')
        page.locator('#sendBtn').click()
        deadline = time.time() + 31
        while page.evaluate("window.__perfFirstTokenMs") is None and time.time() < deadline:
            page.wait_for_timeout(25)
        if page.evaluate("window.__perfFirstTokenMs") is None:
            state = page.evaluate('''() => ({
              title: document.title,
              sendDisabled: document.querySelector('#sendBtn')?.disabled,
              modelButton: document.querySelector('#modelSelectorBtn')?.textContent?.trim(),
              toast: document.querySelector('[data-test-id="toast"], [role="status"]')?.textContent?.trim() || null,
            })''')
            raise AssertionError(f"no first token on probe {i}: {state}")
        ms = page.evaluate("window.__perfFirstTokenMs")
        assert ms is not None, f'no first token on probe {i}'
        samples.append(round(ms, 1))
        expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    ordered = sorted(samples)
    median = ordered[len(ordered) // 2]
    p95 = ordered[max(0, int(0.95 * len(ordered)) - 1)]
    assert median <= 1000, samples
    assert p95 <= 2000, samples
    print(f'PASS: TTFT with mock provider over 5 sends: {samples} median={median}ms p95={p95}ms', flush=True)


def verify_chat_escalation_suggestions(page):
    """SG-0469/SG-0481/SG-0470/SG-0485: the server's capability decision
    surfaces in Chat as a one-tap chip — code requests offer "Open in
    Code Agent" (prefilled task, run starts), document requests offer
    "Open as artifact" (saved document opens in Documents), plain Q&A
    offers no chip."""
    composer = page.locator('#messageInput')
    reply = page.locator('#messages [data-test-id="msg-assistant"]').last
    composer.fill('Write a Python function to sort a list:\n```python\ndef sort_list(xs):\n    return sorted(xs)\n```')
    page.locator('#sendBtn').click()
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    code_chip = reply.get_by_role('button', name='Open this request in the Code Agent')
    expect(code_chip).to_be_visible()
    code_chip.click()
    expect(page.locator('#caTask')).to_have_value(re.compile('Write a Python function to sort a list'))
    page.locator('#caRun').click()
    expect(page.locator('#caLog')).not_to_contain_text('Nothing runs until you press Run', timeout=10000)
    # No Stop click: with the mock provider the run finishes before a
    # click can land, and the cleared log already proves the run started.
    print('PASS: coding request offers Open in Code Agent, prefills the task, and starts a run', flush=True)
    page.locator('#mainTab').click()
    page.locator('#newChatBtn').click()
    composer.fill('Write a project status report. ' + 'Detail the milestones, risks and next steps for every workstream. ' * 12)
    page.locator('#sendBtn').click()
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    # FIX43-A relevance gate: the artifact chip only offers itself
    # for a long reply (>=600 chars); the mock reply is short, so
    # no chip — a short answer is not pushed into Documents.
    expect(reply.locator('.chat-suggestion')).to_have_count(0)
    print('PASS: document request with a short reply offers no artifact chip (relevance gate)', flush=True)
    page.locator('#mainTab').click()
    page.locator('#newChatBtn').click()
    composer.fill('What is the capital of France?')
    page.locator('#sendBtn').click()
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    expect(reply.locator('.chat-suggestion')).to_have_count(0)
    print('PASS: plain Q&A offers no escalation chip', flush=True)


def verify_chat_auto_web_search(page):
    """SG-0286/SG-0287: ordinary Chat searches the web automatically
    when the request needs current information — with the Web search
    toggle OFF — and says so on the reply; a plain question does not
    search and carries no note. The server-side proof is the fixture
    search result in the provider prompt (controlled_stream asserts
    it); the UI proof is the .chat-auto-search note."""
    composer = page.locator('#messageInput')
    reply = page.locator('#messages [data-test-id="msg-assistant"]')
    # The model catalog loads asynchronously after login; a send
    # before it resolves is silently dropped ("Model required"), so
    # wait for the mock model to be selected first (same wait the
    # perf checks use).
    expect(page.locator('#modelSelectorBtn')).to_contain_text('Mock (smoke test)', timeout=30000)
    tools = page.locator('#toolsBtn')
    _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
    tools.click()
    tool_panel = page.get_by_role('group', name='Tools for this message')
    web_search = tool_panel.get_by_role('checkbox', name='Web search', exact=True)
    expect(web_search).not_to_be_checked()
    page.keyboard.press('Escape')
    expect(tool_panel).to_be_hidden()
    composer.fill('What happened in the news today in smoke')
    page.locator('#sendBtn').click()
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    expect(reply.locator('.chat-auto-search')).to_contain_text('Searched the web automatically')
    print('PASS: news question searches the web automatically with the toggle off and says so', flush=True)
    page.locator('#newChatBtn').click()
    # Starting a new chat reloads history; a send during the reload
    # is silently dropped, so wait until the send button is enabled
    # again before sending the second turn.
    expect(page.locator('#sendBtn')).to_be_enabled(timeout=10000)
    composer.fill('Explain photosynthesis in smoke')
    page.locator('#sendBtn').click()
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    # The reply must exist first — otherwise "no note" passes vacuously.
    expect(reply).to_contain_text('Explain photosynthesis in smoke', timeout=10000)
    expect(reply.locator('.chat-auto-search')).to_have_count(0)
    print('PASS: plain question does not auto-search and carries no auto-search note', flush=True)


def verify_continue_retry_cluster(page, backend_url, db_path=None):
    """SG-0369/0378/0379/0388: continue and retry across reloads and surfaces.

    - SG-0369: an interrupted Chat reply (first turn and later turn)
      survives a reload with default-on draft recovery and
      continues from the partial reply.
    - SG-0378: a failed read-only tool call saved in a reply offers a
      Retry button that re-runs just the tool and shows the result.
    - SG-0379: a failed media job offers Retry, which starts a new job
      with the same kind while the original stays failed.
    - SG-0388: a failed Compare leg offers Retry, which re-runs only
      that model and restores the vote affordances.
    """
    composer = page.locator('#messageInput')
    # The model catalog loads asynchronously after login; a send
    # before it resolves is silently dropped ("Model required"), so
    # wait for the mock model to be selected first (same wait the
    # auto-search check uses).
    expect(page.locator('#modelSelectorBtn')).to_contain_text('Mock (smoke test)', timeout=30000)

    # --- SG-0369: interrupted first turn survives a reload ----------
    # FIN-6 (D-FIN-6-2): the "+" picker toggle moved to Settings ›
    # Privacy & Data in REF-4 (M-P34); drive the same exported setter
    # the Settings checkbox calls.
    assert _chat_draft_recovery_enabled(page) is True
    composer.fill('Interrupt this smoke reply')
    page.locator('#sendBtn').click()
    expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Smoke test reply')
    # Defect B: no message action bar while the reply is still
    # streaming (copy/Speak under Thinking said "Nothing to read
    # aloud"); it returns once the stream ends (Stop below).
    expect(page.locator('#messages .msg-actions:visible')).to_have_count(0)
    # SG-0429: Stop aborts the in-flight stream request itself (the
    # server-side fixture stalls this stream for 30s after the first
    # chunk), not merely hides the button.
    with page.expect_event('requestfailed') as aborted:
        page.locator('#stopBtn').click()
    assert aborted.value.url.endswith('/api/chat/stream'), aborted.value.url
    expect(page.get_by_role('button', name='Continue reply')).to_be_visible()
    page.wait_for_function(
        "() => Object.keys(localStorage).some(key => key.startsWith('sangam:chat-drafts:') "
        "&& localStorage.getItem(key).includes('Interrupt this smoke reply'))")
    page.reload()
    expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
    expect(page.locator('#messages [data-test-id="msg-user"]')).to_contain_text('Interrupt this smoke reply')
    expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Smoke test reply')
    continue_reply = page.get_by_role('button', name='Continue reply')
    expect(continue_reply).to_be_visible()
    # FIN-6: the model catalog loads asynchronously after reload, and a
    # Continue clicked while it is still settling can silently do nothing
    # (observed once in four focused runs, under parallel load: the click
    # landed but no stream request followed within 30 s). Wait for the
    # mock model the same way the first send does above, so late async
    # restores have settled before the click.
    expect(page.locator('#modelSelectorBtn')).to_contain_text('Mock (smoke test)', timeout=30000)
    with page.expect_request('**/api/chat/stream') as continuation:
        continue_reply.click()
    request = continuation.value.post_data_json
    assert request['chat_id'] is None and request['resume_prefix'].startswith('Smoke test reply')
    assert request['messages'] == [{'role': 'user', 'content': 'Interrupt this smoke reply'}]
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    expect(continue_reply).to_have_count(0)
    print('PASS: an interrupted first-turn reply survives reload and continues from the partial reply', flush=True)

    # --- SG-0369: interrupted later turn survives a reload ----------
    saved_chat_id = page.evaluate("async () => (await import('/js/core/state.js')).getActiveChatId()")
    assert saved_chat_id, 'the continued first turn should have saved its conversation'
    composer.fill('Interrupt this smoke reply')
    page.locator('#sendBtn').click()
    # Wait for the second turn's own reply node first: the completed
    # first turn already contains 'Smoke test reply', so waiting for
    # that text alone resolves instantly against the stale node and
    # Stop can land before this turn's first chunk (no partial, no
    # Continue button). The typing node is an [data-test-id="assistant-response"], so
    # the count reaches 2 when this turn starts rendering.
    expect(page.locator('#messages [data-test-id="assistant-response"]')).to_have_count(2)
    expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Smoke test reply')
    with page.expect_event('requestfailed') as aborted_later:
        page.locator('#stopBtn').click()
    assert aborted_later.value.url.endswith('/api/chat/stream'), aborted_later.value.url
    expect(page.get_by_role('button', name='Continue reply')).to_be_visible()
    page.reload()
    expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
    page.locator(f'#chatHistory [data-chat-id="{saved_chat_id}"]').click()
    expect(page.locator('#messages [data-test-id="msg-user"]').last).to_contain_text('Interrupt this smoke reply')
    later_continue = page.get_by_role('button', name='Continue reply')
    expect(later_continue).to_be_visible()
    with page.expect_request('**/api/chat/stream') as later_request:
        later_continue.click()
    later_body = later_request.value.post_data_json
    assert later_body['chat_id'] == saved_chat_id
    assert later_body['resume_prefix'].startswith('Smoke test reply')
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    expect(later_continue).to_have_count(0)
    print('PASS: an interrupted later-turn reply survives reload and continues in its saved conversation', flush=True)

    # --- SG-0378: retry a failed saved tool call ---------------------
    if db_path is None:
        print('SKIP: Chat tool-retry browser check needs the isolated database path.', flush=True)
    else:
        # Seeded directly in the database (the design-ownership pattern):
        # a saved assistant reply with one failed read-only tool call.
        # IDs must be 12 lowercase hex chars — the message renderer only
        # passes a retry source for valid ids.
        import sqlite3

        tool_chat_id = 'c0ffee123456'
        tool_message_id = 'deadbeef0001'
        tool_call = {
            'id': 'call-1', 'name': 'calculate_arithmetic',
            'arguments': json.dumps({'expression': '1+1'}),
            'result': '', 'status': 'completed',
            'error': 'Fixture tool failure', 'retryable': True,
        }
        with sqlite3.connect(str(db_path), timeout=30) as connection:
            user_id = connection.execute(
                "SELECT id FROM users WHERE username = 'smokeuser'").fetchone()[0]
            connection.execute(
                'INSERT INTO chats (id, title, model, owner_id, created_at, updated_at) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (tool_chat_id, 'Continue-retry tool fixture', 'mock::smoke-test', user_id,
                 '2026-12-05T00:00:00+00:00', '2026-12-05T00:00:00+00:00'))
            connection.execute(
                'INSERT INTO messages (id, chat_id, role, content, tool_calls_json, created_at) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (tool_message_id, tool_chat_id, 'assistant',
                 'The calculation failed in the fixture.', json.dumps([tool_call]),
                 '2026-12-05T00:00:00+00:00'))
            connection.commit()
        page.reload()
        expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
        page.locator(f'#chatHistory [data-chat-id="{tool_chat_id}"]').click()
        # RT-A: the summary names the step in plain words (never the
        # raw tool name) and Retry is visible without expanding the
        # collapsed details.
        tool_call_block = page.locator('.tool-call', has_text='Working out the maths')
        expect(tool_call_block).not_to_contain_text('calculate_arithmetic')
        expect(tool_call_block.locator('.tool-call-status')).to_have_text('Failed')
        expect(tool_call_block.locator('.tool-call-error-note')).to_have_text(
            'This step did not finish. You can try it again.')
        retry_tool = tool_call_block.get_by_role(
            'button', name='Retry: Working out the maths')
        expect(retry_tool).to_be_visible()
        retry_tool.click()
        expect(tool_call_block.locator('.tool-call-status')).to_have_text('Completed')
        expect(tool_call_block.locator('.tool-call-result')).to_contain_text('exact_result')
        expect(retry_tool).to_have_count(0)
        print('PASS: a failed read-only tool call retries in place and shows its result', flush=True)

    # --- SG-0379: retry a failed media job ---------------------------
    page.evaluate('''async () => {
        const {openToolTab} = await import('/js/features/tabs/tabs.js');
        openToolTab('create.media');
    }''')
    media = page.locator('[id="tabbody-tool-create"]')
    expect(media.locator('[data-createsub="media"]')).to_have_attribute('aria-selected', 'true')
    media.get_by_role('combobox', name='Media job kind').select_option('image')
    media.get_by_role('textbox', name='Media job input').fill('Smoke retry image')
    media.get_by_role('button', name='Create job').click()
    jobs = media.locator('#mjList')
    # The smoke backend has no image engine (IMAGE_GEN_ENGINE=none),
    # so the job fails deterministically; assert the failure, not just
    # the row, so a future engine that succeeds fails loudly here.
    # RT-A: cards name the job and its state in plain words now
    # ("Generate image" / "Failed"), never raw kind/status codes.
    expect(jobs.locator('.sg-card', has_text='Generate image')).to_contain_text(
        'Failed', timeout=30000)
    failed_row = jobs.locator('.sg-card', has_text='Failed').first
    expect(failed_row).to_contain_text('image making is not set up')
    original_id = failed_row.get_attribute('data-job-id')
    assert original_id, 'the failed media job should carry its id'
    retry_media = failed_row.get_by_role(
        'button', name=re.compile('^Retry Generate image job'))
    retry_media.click()
    expect(jobs.locator('.sg-card', has_text='Generate image')).to_have_count(
        2, timeout=30000)
    # data-job-id is also on the card's Retry/Refresh buttons, so scope
    # the original-card assertion to the card itself.
    expect(jobs.locator(
        f'.sg-card[data-job-id="{original_id}"]')).to_contain_text('Failed')
    print('PASS: a failed media job retries as a new job while the original stays failed', flush=True)

    # --- SG-0388: retry one failed Compare leg -----------------------
    # The Media tab is active, so the Chat composer is hidden — go
    # back to Chat before issuing the /compare slash command.
    page.locator('#mainTab').click()
    expect(page.locator('#messageInput')).to_be_visible()
    compare_models_route = '**/api/models'
    page.route(compare_models_route, lambda route: route.fulfill(json=[
        {'id': 'mock::first', 'name': 'Comparison first model', 'provider_label': 'Mock'},
        {'id': 'mock::second', 'name': 'Comparison second model', 'provider_label': 'Mock'},
    ]))
    page.locator('#messageInput').fill('/compare')
    page.locator('#messageInput').press('Enter')
    compare = page.locator('.compare-tab')
    expect(compare.get_by_role('combobox', name='Comparison model 2')).to_be_visible()
    compare.get_by_role('textbox', name='Compare prompt').fill('Retry one failed leg in smoke')
    compare_stream_route = '**/api/compare/stream'
    canned = ''.join(f'data: {json.dumps(frame)}\n\n' for frame in [
        {'type': 'compare_start', 'models': ['mock::first', 'mock::second']},
        {'type': 'model_start', 'model': 'mock::first'},
        {'type': 'model_chunk', 'model': 'mock::first', 'text': 'Fixture reply from mock::first'},
        {'type': 'model_done', 'model': 'mock::first', 'elapsed_s': 0.1},
        {'type': 'model_start', 'model': 'mock::second'},
        {'type': 'model_error', 'model': 'mock::second', 'error': 'Fixture second-model failure'},
        {'type': 'compare_done'},
    ])
    page.route(compare_stream_route,
               lambda route: route.fulfill(content_type='text/event-stream', body=canned))
    compare.get_by_role('button', name='Compare', exact=True).click()
    first_card = compare.locator('[data-model="mock::first"]')
    second_card = compare.locator('[data-model="mock::second"]')
    expect(first_card).to_contain_text('Fixture reply from mock::first')
    expect(second_card.locator('[data-status]')).to_have_text('Failed')
    expect(second_card).to_contain_text('Fixture second-model failure')
    expect(compare.locator('#cmpStatus')).to_have_text('1 of 2 models returned a reply.')
    expect(compare.get_by_role('button', name='Pick winner')).to_have_count(0)
    page.unroute(compare_stream_route)
    retry_second = second_card.get_by_role('button', name='Retry Comparison second model')
    with page.expect_request(compare_stream_route) as retry_request:
        retry_second.click()
    assert retry_request.value.post_data_json['models'] == ['mock::second']
    expect(second_card.locator('[data-status]')).to_have_text(re.compile(r'^Done'))
    expect(second_card).to_contain_text('Fixture reply from mock::second')
    expect(compare.locator('#cmpStatus')).to_have_text('2 of 2 models returned a reply.')
    expect(compare.get_by_role('button', name='Pick winner')).to_have_count(2)
    page.unroute(compare_models_route)
    print('PASS: a failed Compare leg retries on its own and restores the vote', flush=True)


def verify_eval_cluster(page, backend_url, db_path=None):
    """SG-0712/0713/0714: blind compare, ensemble synthesis, second-model review.

    - SG-0712: with Blind comparison on, the cards show Model A/B (never
      the model names) until a vote, which reveals the mapping — and the
      vote posts the real model ids from the client-side map.
    - SG-0713: Synthesise one answer posts the streamed replies and
      renders the synthesis with per-model attribution (letters while
      blind, names after the reveal).
    - SG-0714: Review by another model posts the reply to a second model
      and renders its verdict + critique under the card.
    """
    expect(page.locator('#modelSelectorBtn')).to_contain_text('Mock (smoke test)', timeout=30000)
    compare_models_route = '**/api/models'
    page.route(compare_models_route, lambda route: route.fulfill(json=[
        {'id': 'mock::first', 'name': 'Comparison first model', 'provider_label': 'Mock'},
        {'id': 'mock::second', 'name': 'Comparison second model', 'provider_label': 'Mock'},
    ]))
    page.locator('#messageInput').fill('/compare')
    page.locator('#messageInput').press('Enter')
    compare = page.locator('.compare-tab')
    expect(compare.get_by_role('combobox', name='Comparison model 2')).to_be_visible()

    # --- SG-0712: blind run hides identities ---------------------------
    compare.locator('#cmpBlind').check()
    compare.get_by_role('textbox', name='Compare prompt').fill('Blind eval fixture prompt')
    compare_stream_route = '**/api/compare/stream'
    canned = ''.join(f'data: {json.dumps(frame)}\n\n' for frame in [
        {'type': 'compare_start', 'models': ['mock::first', 'mock::second']},
        {'type': 'model_start', 'model': 'mock::first'},
        {'type': 'model_chunk', 'model': 'mock::first', 'text': 'Fixture reply from mock::first'},
        {'type': 'model_done', 'model': 'mock::first', 'elapsed_s': 0.1},
        {'type': 'model_start', 'model': 'mock::second'},
        {'type': 'model_chunk', 'model': 'mock::second', 'text': 'Fixture reply from mock::second'},
        {'type': 'model_done', 'model': 'mock::second', 'elapsed_s': 0.2},
        {'type': 'compare_done'},
    ])
    page.route(compare_stream_route,
               lambda route: route.fulfill(content_type='text/event-stream', body=canned))
    compare.get_by_role('button', name='Compare', exact=True).click()
    grid = compare.locator('.cmp-grid')
    expect(grid.locator('.cmp-card-head strong').first).to_have_text(re.compile(r'^Model [AB]$'))
    expect(grid.locator('.cmp-card-head strong').nth(1)).to_have_text(re.compile(r'^Model [AB]$'))
    expect(grid).not_to_contain_text('Comparison first model')
    expect(grid).not_to_contain_text('Comparison second model')
    expect(grid).to_contain_text('Fixture reply from mock::first')
    expect(grid).to_contain_text('Fixture reply from mock::second')
    expect(compare.locator('[data-cmp-recipients]')).to_be_hidden()
    expect(compare.locator('#cmpStatus')).to_have_text('2 of 2 models returned a reply.')
    expect(compare.get_by_role('button', name='Pick winner')).to_have_count(2)
    print('PASS: a blind comparison hides model identities until the vote', flush=True)

    # --- SG-0713: ensemble synthesis ------------------------------------
    synth_route = '**/api/compare/synthesize'
    page.route(synth_route, lambda route: route.fulfill(json={
        'synthesis': 'Combined fixture answer.',
        'synthesis_model': 'mock::first',
        'sources': [{'model': 'mock::first', 'chars': 20}, {'model': 'mock::second', 'chars': 21}],
        'error': None,
    }))
    expect(compare.locator('#cmpSynthModel option')).to_have_count(2)
    expect(compare.locator('#cmpSynthModel option').first).to_have_text(re.compile(r'^Model [AB]$'))
    with page.expect_request(synth_route) as synth_request:
        compare.get_by_role('button', name='Synthesise one answer').click()
    synth_body = synth_request.value.post_data_json
    assert synth_body['synthesis_model'] in ('mock::first', 'mock::second')
    assert [r['model'] for r in synth_body['replies']] == ['mock::first', 'mock::second']
    assert 'Fixture reply from mock::first' in synth_body['replies'][0]['output']
    synth_out = compare.locator('#cmpSynthOut')
    expect(synth_out).to_contain_text('Combined fixture answer.')
    expect(synth_out).to_contain_text('Based on:')
    expect(synth_out).not_to_contain_text('Comparison first model')
    print('PASS: ensemble synthesis combines the streamed replies with attribution', flush=True)

    # --- SG-0714: independent review --------------------------------------
    review_route = '**/api/compare/review'
    page.route(review_route, lambda route: route.fulfill(json={
        'verdict': 'issues',
        'critique': 'Verdict: issues\nFixture critique: the second step is missing.',
        'reviewer_model': 'mock::second',
    }))
    with page.expect_request(review_route) as review_request:
        compare.get_by_role('button', name=re.compile(r'Ask another model to review Model [AB]')).first.click()
    review_body = review_request.value.post_data_json
    assert review_body['reviewer_model'] in ('mock::first', 'mock::second')
    assert 'Fixture reply from mock::first' in review_body['response']
    first_card = grid.locator('.cmp-card').first
    expect(first_card.locator('[data-review-block]')).to_contain_text('Verdict: issues')
    expect(first_card.locator('[data-review-block]')).to_contain_text('Fixture critique: the second step is missing.')
    print('PASS: a second model reviews a reply and its verdict is shown', flush=True)

    # --- SG-0712: the vote reveals identities ------------------------------
    vote_route = '**/api/arena/vote'
    page.route(vote_route, lambda route: route.fulfill(json={'id': 'arena-fixture'}))
    with page.expect_request(vote_route) as vote_request:
        compare.get_by_role('button', name='Pick winner').first.click()
    vote_body = vote_request.value.post_data_json
    assert vote_body['winner_model'] in ('mock::first', 'mock::second')
    assert vote_body['loser_model'] in ('mock::first', 'mock::second')
    assert vote_body['winner_model'] != vote_body['loser_model']
    expect(compare.locator('#cmpStatus')).to_contain_text('Identities revealed:')
    expect(grid).to_contain_text('Comparison first model')
    expect(grid).to_contain_text('Comparison second model')
    expect(synth_out).to_contain_text('Comparison first model')
    expect(synth_out).to_contain_text('Comparison second model')
    page.unroute(compare_stream_route)
    page.unroute(synth_route)
    page.unroute(review_route)
    page.unroute(vote_route)
    page.unroute(compare_models_route)
    print('PASS: the Arena vote reveals the blind identities everywhere', flush=True)


def verify_hosted_media_replies(page):
    composer_image = page.locator('#messageInput')
    generated_reply = page.locator('#messages [data-test-id="msg-assistant"]')
    result_button = generated_reply.get_by_role('button', name='Open OpenRouter pixel.png in tab')
    attachment_view = page.locator('.chat-attachment-view')
    stream_route = '**/api/chat/stream'
    media_path = re.compile(r'/api/chats/[a-f0-9]{12}/messages/[a-f0-9]{12}/attachments/[a-f0-9]{12}$')

    def is_saved_attachment(response):
        return response.request.method == 'GET' and media_path.search(response.url)

    page.wait_for_function("""() => performance.getEntriesByType('resource').some(entry =>
        new URL(entry.name).pathname === '/js/features/setup/setup.js')""")
    # P51-FIX: Format lives in the More menu, which sending closes.
    _open_composer_more(page)
    reply_format = page.locator('#chatView').get_by_role('combobox', name='Next reply format')
    expect(reply_format).to_be_hidden()
    page.evaluate('''async () => {
        const {getSelectedModel} = await import('/js/core/state.js');
        const {selectModel} = await import('/js/features/models/models.js');
        const original = getSelectedModel();
        const image = {...original, id:'openrouter::fixture/image-chat', name:'Image reply fixture',
            provider:'openrouter', capabilities:{chat_image_output:true}};
        const audio = {...original, id:'openai::openai/gpt-audio-1.5', name:'Audio reply fixture',
            provider:'openai', capabilities:{chat_audio_input:true, chat_audio_output:true}};
        window.selectMediaReplyFixture = (kind) => selectModel({image, audio}[kind] ?? original, {silent:true});
        selectMediaReplyFixture('image');
    }''')
    expect(reply_format).to_be_enabled()
    expect(reply_format.locator('option[value="audio"]')).to_have_attribute('disabled', '')
    # FIX34 seam: selecting the model can close More; a user
    # reopens it and focuses Format before arrowing.
    _open_composer_more(page)
    reply_format.select_option('image')
    expect(reply_format).to_have_value('image')
    expect(page.locator('#chatProviderNotice')).to_contain_text('Media charges may apply')
    page.evaluate('selectMediaReplyFixture()')
    expect(reply_format).to_be_hidden()
    page.evaluate("selectMediaReplyFixture('image')")
    expect(reply_format).to_have_value('')
    composer_image.fill('Create the hosted image reply fixture')
    reply_format.select_option('image')
    expect(reply_format).to_have_value('image')
    with page.expect_request(stream_route) as hosted_image:
        page.locator('#sendBtn').click()
    assert hosted_image.value.post_data_json['reply_media'] == 'image'
    assert hosted_image.value.post_data_json['allow_tools'] is False
    assert hosted_image.value.post_data_json['model'] == 'openrouter::fixture/image-chat'
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    _open_composer_more(page)  # P51-FIX: sending closed the menu
    expect(reply_format).to_have_value('')
    expect(result_button).to_be_visible()
    expect(generated_reply).to_contain_text('OpenRouter pixel.png')
    generated_reply.get_by_role('button', name='More message actions').press('Enter')
    generated_reply.get_by_role('button', name="Inspect this message's evidence").press('Enter')
    inspector = page.locator('#inspectorBody')
    expect(inspector).to_contain_text('Reply format')
    expect(inspector).to_contain_text('Provider-reported cost')
    expect(inspector).to_contain_text('$0.0024')
    _close_inspector(page)
    with page.expect_response(is_saved_attachment) as image_read:
        result_button.press('Enter')
    assert image_read.value.ok
    expect(attachment_view.get_by_role('img', name='OpenRouter pixel.png')).to_be_visible()
    page.get_by_role('tab', name='Image attachment, shown beside current tab', exact=True).press('Delete')
    page.locator('#newChatBtn').click()
    print('PASS: OpenRouter image replies require a capability and explicit per-reply choice', flush=True)
    page.evaluate("selectMediaReplyFixture('audio')")
    _open_composer_more(page)  # P51-FIX: menu may be closed
    expect(reply_format).to_be_enabled()
    expect(reply_format.locator('option[value="image"]')).to_have_attribute('disabled', '')
    composer_image.fill('Create the hosted audio reply fixture')
    reply_format.select_option('audio')
    expect(reply_format).to_have_value('audio')
    page.locator('#fileInput').set_input_files({
        'name': 'original recording.wav', 'mimeType': 'audio/wav',
        'buffer': base64.b64decode(GENERATED_WAV),
    })
    expect(page.locator('#fileChips')).to_contain_text('original recording.wav')
    prompts = []
    # REF-9 (D-REF-20): the WAV confirm is the styled overlay now.
    # SG-0429 note (2026-12-05): the old `page.once` + immediate assert
    # raced the confirm dialog — on a fast run the assert ran before
    # the dialog opened. Wait for the overlay explicitly instead.
    overlay = page.locator('[data-test-id="confirm-overlay"]')
    page.locator('#sendBtn').click()
    expect(overlay).to_be_visible()
    prompts.append(overlay.inner_text())
    overlay.get_by_role('button', name='Cancel').click()
    expect(composer_image).to_have_value('Create the hosted audio reply fixture')
    expect(page.locator('#fileChips')).to_contain_text('original recording.wav')
    _open_composer_more(page)  # P51-FIX: menu may be closed
    expect(reply_format).to_have_value('audio')
    assert prompts and 'Send the original WAV recording to OpenAI' in prompts[-1]
    with page.expect_request(stream_route) as hosted_audio:
        page.locator('#sendBtn').click()
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Send').click()
    audio_payload = hosted_audio.value.post_data_json
    assert hosted_audio.value.headers['content-type'] == 'application/vnd.sangam.chat-audio+json'
    assert audio_payload['reply_media'] == 'audio' and audio_payload['allow_tools'] is False
    assert audio_payload['audio_input'] == GENERATED_WAV and not audio_payload.get('media_ids')
    assert GENERATED_WAV not in json.dumps(audio_payload['messages'])
    expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
    _open_composer_more(page)  # P51-FIX: sending closed the menu
    expect(reply_format).to_have_value('')
    expect(generated_reply).to_contain_text('This is the spoken fixture.')
    inline_load = generated_reply.get_by_role('button', name='Load audio', exact=True)
    def rejected_audio(route):
        return route.fulfill(status=503, json={'detail': 'Fixture audio read failure'})

    page.route(media_path, rejected_audio)
    inline_load.press('Enter')
    expect(generated_reply.locator('[data-audio-status]')).to_have_text('Could not load the audio player. Try again.')
    expect(inline_load).to_be_focused()
    page.unroute(media_path, rejected_audio)
    with page.expect_response(is_saved_attachment) as inline_read:
        inline_load.press('Enter')
    assert inline_read.value.ok
    inline_player = generated_reply.locator('audio[aria-label="Hosted clip.wav"]')
    expect(inline_player).to_be_focused()
    page.wait_for_function("() => document.querySelector('#messages .generated-chat-audio audio')?.duration > 0")
    saved_viewport = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 700})
    player_box = inline_player.bounding_box()
    assert player_box and player_box['x'] >= 0 and player_box['x'] + player_box['width'] <= 320
    page.set_viewport_size(saved_viewport)
    with page.expect_response(is_saved_attachment) as audio_read:
        generated_reply.get_by_role('button', name='Open Hosted clip.wav in tab').press('Enter')
    assert audio_read.value.ok
    audio_tab = page.get_by_role('tab', name='Audio attachment, shown beside current tab', exact=True)
    expect(audio_tab).to_have_attribute('aria-selected', 'true')
    expect(page.get_by_role(
        'tabpanel', name='Audio attachment, shown beside current tab')).to_be_focused()
    # Beside-panel default: the chat (and its inline player) stays
    # mounted next to the panel instead of being replaced.
    expect(inline_player).to_have_count(1)
    expect(attachment_view.locator('audio')).to_have_attribute('src', re.compile('^blob:'))
    page.wait_for_function("() => document.querySelector('.chat-attachment-view audio')?.duration > 0")
    with page.expect_download() as audio_download:
        attachment_view.get_by_role('link', name='Download audio').press('Enter')
    assert audio_download.value.suggested_filename == 'Hosted clip.wav'
    assert audio_download.value.path().read_bytes() == base64.b64decode(GENERATED_WAV)
    audio_tab.press('Delete')
    page.evaluate('selectMediaReplyFixture()')
    page.locator('#newChatBtn').click()
    print('PASS: OpenAI audio replies retry and play beside the transcript and download the original WAV', flush=True)
    print('PASS: Original WAV is sent only after confirming an eligible Audio reply', flush=True)


def verify_openrouter_image_studio(app_page):
    page = app_page.context.new_page()
    page.set_viewport_size({'width': 320, 'height': 700})
    shell = urllib.parse.urljoin(app_page.url, '/__image_studio_fixture__')
    key_value = 'studio-tab-fixture-key'
    model_id = 'fixture/studio-image:free'
    image_id = 'abcabcabcabc'
    prompt_text = 'Hosted fixture blue trees'
    generated = []
    catalog_keys = []
    errors = []
    fail_catalog = False
    page.on('pageerror', lambda error: errors.append(str(error)))

    def image_status(route):
        key = route.request.headers.get('x-openrouter-api-key')
        catalog_keys.append(key)
        if key and fail_catalog:
            return route.fulfill(status=502, json={'detail': 'Could not refresh image models.'})
        models = [{'id': model_id, 'name': 'Studio fixture'}] if key else []
        return route.fulfill(json={'enabled': True, 'engine': None, 'styles': [], 'openrouter_image_models': models})

    def hold_generation(route):
        generated.append(route)

    page.route(shell, lambda route: route.fulfill(content_type='text/html', body=(
        '<link rel="stylesheet" href="/css/style.css"><link rel="stylesheet" href="/css/surfaces.css"><div id="toastContainer"></div><main id="imageTest"></main>'
    )))
    page.route('**/api/image/status', image_status)
    page.route('**/api/image/generate', hold_generation)
    page.route(f'**/api/media/{image_id}', lambda route: route.fulfill(
        content_type='image/png', body=base64.b64decode(GENERATED_PNG),
    ))
    try:
        page.goto(shell)
        mount = '''async (username) => {
            const { initSettingsAccount } = await import('/js/shared/settings_store.js');
            initSettingsAccount(username);
            const { renderImageTab } = await import('/js/features/image/image.js');
            await renderImageTab(document.getElementById('imageTest'));
        }'''
        page.evaluate(mount, 'image_fixture_owner')
        engine = page.get_by_label('Where the image is made')
        expect(engine).to_be_enabled()
        engine.select_option('openrouter')
        key = page.get_by_label('OpenRouter API key for this tab')
        model = page.get_by_label('OpenRouter image model')
        generate = page.get_by_role('button', name='Generate with OpenRouter')
        load = page.get_by_role('button', name='Load models')
        expect(key).to_have_attribute('type', 'password')
        expect(load).to_be_disabled()
        key.fill(key_value)
        load.press('Enter')
        expect(model).to_be_enabled()
        assert catalog_keys == [None, key_value]
        model.select_option(label=f'Studio fixture ({model_id})')
        prompt = page.get_by_role('textbox', name='Image prompt', exact=True)
        prompt.fill(prompt_text)
        refresh = page.get_by_role('button', name='Refresh models')
        fail_catalog = True
        refresh.press('Enter')
        expect(page.get_by_text('The previous model list is still shown.', exact=False)).to_be_visible()
        expect(model).to_have_value(model_id)
        fail_catalog = False
        refresh.press('Enter')
        expect(page.get_by_text('OpenRouter image models refreshed.')).to_be_visible()
        with page.expect_request('**/api/image/generate') as sent:
            generate.press('Enter')
        # P39-AUTO-AGENT: generate carries one idempotency key per
        # intent alongside the exact prompt/model fields.
        sent_json = sent.value.post_data_json
        assert sent_json.pop('idempotency_key')
        assert sent_json == {'prompt': prompt_text, 'openrouter_model': model_id}
        assert sent.value.headers['x-openrouter-api-key'] == key_value
        expect(generate).to_be_disabled()
        expect(page.locator('#imageTest')).to_have_attribute('data-workspace-pending-action', '')
        generate.evaluate('(button) => button.click()')
        prompt.fill('Keep the draft typed after sending')
        assert len(generated) == 1
        generated[0].fulfill(json={'images': [{
            'id': image_id, 'url': f'/api/media/{image_id}', 'filename': 'openrouter.png',
        }], 'sidecar': {'cost_usd': 0.0012}})
        result = page.get_by_role('img', name=prompt_text)
        expect(result).to_have_attribute('src', re.compile('^blob:'))
        expect(prompt).to_have_value('Keep the draft typed after sending')
        expect(page.locator('#imageTest')).to_have_attribute('data-workspace-draft', 'true')
        expect(generate).to_be_enabled()
        bounds = generate.bounding_box()
        assert bounds and bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= 320, bounds
        assert page.evaluate('''([key, imageId]) =>
            !Object.values(localStorage).some(value => value.includes(key)) &&
            !(localStorage.getItem('sangam-image-gallery') || '').includes(imageId)''', [key_value, image_id])
        key.fill('replacement-tab-key')
        expect(model).to_be_disabled()
        expect(generate).to_be_disabled()
        page.evaluate(mount, 'image_fixture_guest')
        expect(key).to_have_value('')
        expect(result).to_have_count(0)
        page.evaluate(mount, 'image_fixture_owner')
        expect(key).to_have_value('')
        expect(result).to_have_attribute('src', re.compile('^blob:'))
        assert not errors, errors
    finally:
        page.close()
    print('PASS: OpenRouter Image refreshes and submits the exact model, keeps newer drafts and restores images only for their account at 320 pixels', flush=True)


def verify_project_chat_sharing(page, backend_url):
    project_id, chat_id = page.evaluate('''async () => {
        const {apiPost} = await import('/js/shared/http.js');
        const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
        const project = await (await apiPost('/projects', {name:'Snapshot fixture project'})).json();
        const chat = await (await apiPost('/chats', {
            project_id:project.id, model:'mock::smoke-test', title:'Snapshot fixture conversation',
        })).json();
        await apiPost(`/chats/${chat.id}/messages`, {messages:[
            {role:'user', content:'A transcript with <em>literal markup</em>.'},
            {role:'assistant', content:'First saved reply.', citations:[{title:'Private evidence'}]},
        ]});
        await loadChatList();
        return [project.id, chat.id];
    }''')
    trigger = page.locator(f'#chatHistory [data-chat-id="{chat_id}"]').get_by_role('button', name='More actions')
    trigger.click()
    page.get_by_role('button', name='Share or export').click()
    dialog = page.get_by_role('dialog', name='Share conversation')
    review = dialog.get_by_role('button', name='Review snapshot')
    expect(dialog.get_by_text(re.compile('Anyone with the public link'))).to_be_visible()
    review.press('Enter')
    preview = dialog.get_by_role('region', name='Text that will be shared')
    expect(preview).to_be_focused()
    expect(preview).to_contain_text('<em>literal markup</em>')
    expect(preview.locator('em')).to_have_count(0)
    expect(preview).not_to_contain_text('Private evidence')
    approve = dialog.get_by_role('checkbox', name=re.compile('I have reviewed this text'))
    publish = dialog.get_by_role('button', name='Publish snapshot')
    expect(publish).to_be_disabled()
    approve.check()
    page.evaluate('''async (chatId) => {
        const {apiPost} = await import('/js/shared/http.js');
        await apiPost(`/chats/${chatId}/messages`, {messages:[{role:'user',content:'Added before publishing.'}]});
    }''', chat_id)
    publish.press('Enter')
    expect(dialog.get_by_role('status').filter(has_text='The conversation changed')).to_be_visible()
    expect(review).to_be_focused()
    review.press('Enter')
    expect(preview).to_contain_text('Added before publishing.')
    expect(approve).not_to_be_checked()
    approve.check()
    publish.press('Enter')
    link = dialog.get_by_role('textbox', name='Public link', exact=True)
    expect(link).to_be_focused()
    url = link.input_value()
    assert re.fullmatch(re.escape(backend_url) + r'/api/chats/shared#[0-9a-f]{32}\.[0-9a-f]{64}', url)
    dialog.get_by_role('button', name='Close', exact=True).press('Enter')
    expect(trigger).to_be_focused()

    with page.context.browser.new_context() as guest_context:
        guest = guest_context.new_page()
        with guest.expect_request(lambda request: request.method == 'POST') as public_read:
            guest.goto(url, wait_until='domcontentloaded')
        assert public_read.value.url == f'{backend_url}/api/chats/shared'
        assert public_read.value.post_data == url.split('#', 1)[1]
        assert 'cookie' not in public_read.value.headers
        expect(guest.get_by_role('status')).to_have_text('Conversation loaded.')
        expect(guest.locator('#transcript')).to_contain_text('<em>literal markup</em>')
        expect(guest.locator('#transcript em')).to_have_count(0)
        previous_tab, message_tab = page.evaluate('''async (chatId) => {
            const {getActiveTabId, openChatWorkspace} = await import('/js/features/tabs/tabs.js');
            return [getActiveTabId(), openChatWorkspace(undefined, chatId)];
        }''', chat_id)
        message_body = page.locator(f'[id="tabbody-{message_tab}"]')
        menu = message_body.locator('[data-test-id="msg-assistant"]').get_by_role('button', name='More message actions')
        menu.press('Enter')
        message_body.get_by_role('button', name='Share message', exact=True).press('Enter')
        message_dialog = page.get_by_role('dialog', name='Share message')
        expect(message_dialog.get_by_text(re.compile('can read the selected message text'))).to_be_visible()
        message_dialog.get_by_role('button', name='Review snapshot').press('Enter')
        selected_preview = message_dialog.get_by_role('region', name='Text that will be shared')
        expect(selected_preview).to_have_text('First saved reply.')
        expect(selected_preview).to_be_focused()
        message_dialog.get_by_role('checkbox', name=re.compile('I have reviewed this text')).check()
        message_dialog.get_by_role('button', name='Publish snapshot').press('Enter')
        selected_link = message_dialog.get_by_role('textbox', name='Public link', exact=True)
        expect(selected_link).to_be_focused()
        selected_url = selected_link.input_value()
        assert selected_url != url
        message_dialog.get_by_role('button', name='Close', exact=True).press('Enter')
        expect(menu).to_be_focused()
        page.evaluate('''async ([closeId, restoreId]) => {
            const {closeTab, switchTab} = await import('/js/features/tabs/tabs.js');
            closeTab(closeId);
            switchTab(restoreId);
        }''', [message_tab, previous_tab])
        guest_message = guest_context.new_page()
        guest_message.goto(selected_url, wait_until='domcontentloaded')
        expect(guest_message.locator('#transcript')).to_have_text('First saved reply.')

        original_tab = page.evaluate('''async () => {
            const {getActiveTabId, showToolSection} = await import('/js/features/tabs/tabs.js');
            const id = getActiveTabId();
            showToolSection('settings', 'privacy-overview');
            return id;
        }''')
        controls = page.locator('[data-chat-shares]')
        controls.get_by_text('Review public conversation links', exact=True).press('Enter')
        expect(controls).to_contain_text('Snapshot fixture project')
        expect(controls.locator('input, textarea, a[href*="#"]')).to_have_count(0)
        # D-STAB14-11: revoking confirms first (REF-9: the styled
        # overlay, not window.confirm) — accept it as a user would, or
        # the revoke never fires and no DELETE reaches the backend.
        overlay = page.locator('[data-test-id="confirm-overlay"]')
        controls.get_by_role('button', name=re.compile('Revoke link for assistant message in Snapshot fixture conversation')).press('Enter')
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Revoke link').click()
        expect(controls.get_by_role('status')).to_contain_text('1 active links shown.')
        guest_message.reload(wait_until='domcontentloaded')
        expect(guest_message.get_by_role('status')).to_contain_text('not right or has expired')
        guest.reload(wait_until='domcontentloaded')
        expect(guest.locator('#transcript')).to_contain_text('Added before publishing.')
        revoke = controls.get_by_role('button', name='Revoke link for Snapshot fixture conversation')
        revoke.press('Enter')
        expect(overlay).to_be_visible()
        overlay.get_by_role('button', name='Revoke link').click()
        expect(controls.get_by_role('status')).to_contain_text('Public link revoked.')
        expect(controls.get_by_role('status')).to_contain_text('No public links are active.')
        expect(controls.get_by_role('button', name='Refresh public links')).to_be_focused()
        guest.reload(wait_until='domcontentloaded')
        expect(guest.get_by_role('status')).to_contain_text('not right or has expired')
        expect(guest.locator('#transcript')).to_be_hidden()
        page.evaluate('''async (id) => {
            const {switchTab} = await import('/js/features/tabs/tabs.js');
            switchTab(id);
        }''', original_tab)

    page.evaluate('''async ([projectId, chatId]) => {
        const {apiDelete, apiPut} = await import('/js/shared/http.js');
        const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
        await apiDelete(`/chats/${chatId}`);
        await apiPut(`/projects/${projectId}/archive`, {archived:true});
        await loadChatList();
    }''', [project_id, chat_id])
    print('PASS: Project conversation snapshots require fresh review, publish on consent and revoke from Privacy & Data', flush=True)
    print('PASS: A selected message shares only its reviewed text and revokes independently of the conversation', flush=True)


def verify_saved_session_startup(browser, frontend_url, backend_url, token):
    context = browser.new_context(service_workers='block')
    try:
        context.add_init_script(f"""if (window === window.top) {{
            localStorage.setItem('sangam-api-base', {json.dumps(backend_url + '/api')});
            localStorage.setItem('sangam-access-token', {json.dumps(token)});
            localStorage.setItem('sangam:setup-done', '1');
        }}""")
        startup = context.new_page()
        failure = 503

        def route_startup(route):
            request = route.request
            if not request.url.startswith((frontend_url + '/', backend_url + '/')):
                route.abort()
            elif failure and request.method == 'GET' and request.url == f'{backend_url}/api/auth/status':
                route.fulfill(status=failure, json={'detail': 'Fixture session check'},
                              headers={'Access-Control-Allow-Origin': frontend_url,
                                      'Access-Control-Allow-Credentials': 'true'})
            else:
                route.continue_()

        startup.route('**/*', route_startup)
        startup.goto(frontend_url, wait_until='domcontentloaded')
        overlay = startup.get_by_role('dialog', name='Could not verify the saved session')
        retry = overlay.get_by_role('button', name='Retry connection')
        expect(retry).to_be_focused(timeout=15000)
        expect(startup.locator('#authForm')).to_be_hidden()
        assert startup.evaluate("localStorage.getItem('sangam-access-token')") == token

        failure = 0
        retry.press('Enter')
        expect(startup.locator('#authOverlay')).to_be_hidden(timeout=15000)
        expect(startup.locator('#profileName')).to_have_text('smokeuser')
        assert startup.evaluate("localStorage.getItem('sangam-access-token')") == token

        failure = 401
        startup.reload(wait_until='domcontentloaded')
        # P9-FLOW: expired session lands on the brief welcome first;
        # one Enter (Begin is focused) shows sign-in, username focused.
        expect(startup.locator('#authBegin')).to_be_visible(timeout=15000)
        expect(startup.locator('#authBegin')).to_be_focused()
        expect(startup.locator('#authUsername')).to_be_hidden()
        startup.keyboard.press('Enter')
        expect(startup.get_by_role('dialog', name='Sign in to Sangam')).to_be_visible(timeout=15000)
        expect(startup.locator('#authUsername')).to_be_focused()
        assert startup.evaluate("localStorage.getItem('sangam-access-token')") is None
    finally:
        context.close()
    print('PASS: startup outages retain the saved session, keyboard retry opens the account and an expired token shows sign-in', flush=True)


def open_fixture_design(page):
    page.evaluate('''async () => {
        const {getSettingsAccount} = await import('/js/shared/settings_store.js');
        const {openToolTab} = await import('/js/features/tabs/tabs.js');
        localStorage.setItem(`sangam:design-project:${getSettingsAccount().cacheKey}`, 'proj-browser-fixture');
        openToolTab('create.design');
    }''')
    return page.locator('[id="tabbody-tool-create"]')


def verify_design_without_preview_cookie(browser, frontend_url, backend_url, token, *, cross_host):
    if cross_host:
        frontend_url = frontend_url.replace('://127.0.0.1:', '://localhost:', 1)
    context = browser.new_context(service_workers='block')
    try:
        context.add_init_script(f"""if (window === window.top) {{
            localStorage.setItem('sangam-api-base', {json.dumps(backend_url + '/api')});
            localStorage.setItem('sangam-access-token', {json.dumps(token)});
            localStorage.setItem('sangam:setup-done', '1');
        }}""")
        viewer = context.new_page()

        def local_frontend_and_api_only(route):
            if route.request.url.startswith((frontend_url + '/', backend_url + '/')):
                route.continue_()
            else:
                route.abort()

        viewer.route('**/*', local_frontend_and_api_only)
        viewer.goto(frontend_url, wait_until='domcontentloaded')
        expect(viewer.locator('#authOverlay')).to_be_hidden(timeout=15000)
        assert not any(cookie['name'] == 'sangam_session' for cookie in context.cookies([backend_url]))
        design = open_fixture_design(viewer)
        frame = design.locator('iframe')
        expect(frame).to_have_attribute('sandbox', 'allow-scripts')
        expect(frame).to_have_attribute('srcdoc', re.compile('Private Design fixture'))
        heading = design.frame_locator('iframe').get_by_role('heading', name='Private Design fixture')
        expect(heading).to_have_css('color', 'rgb(27, 66, 99)')
        expect(heading).to_have_attribute('data-script-ready', 'true')
        expect(heading).to_have_css('background-image', re.compile(r'^url\("data:image/png;base64,'))
        assert heading.evaluate('() => window.origin') == 'null'

        if cross_host:
            with context.expect_page(timeout=15000) as opening:
                design.get_by_role('button', name='Open in new window').press('Enter')
            popup = opening.value
            expect(popup.locator('iframe')).to_have_attribute('sandbox', 'allow-scripts')
            expect(popup.frame_locator('iframe').get_by_role('heading', name='Private Design fixture')).to_have_attribute(
                'data-script-ready', 'true',
            )
            popup.close()
            oversized = '**/designs/proj-browser-fixture/index.html?preview=1&inline_assets=1'
            viewer.route(oversized, lambda route: route.fulfill(
                content_type='text/html', body=' ' * (10 * 1024 * 1024 + 1),
                headers={'Access-Control-Allow-Origin': frontend_url,
                         'Access-Control-Allow-Credentials': 'true'},
            ))
            refresh = design.get_by_role('button', name='Refresh preview')
            refresh.press('Enter')
            expect(design.locator('#dsPreviewStatus')).to_contain_text('The preview is over 10 MB')
            # P46-UI39: the shown previous preview stays usable, labelled.
            expect(design.locator('#dsPreviewStatus')).to_contain_text('still shows the previous design')
            expect(heading).to_be_visible()
            expect(design.get_by_role('button', name='Open in new window')).to_be_enabled()
            # Round S-B: download fetches the same packed form as
            # the preview, so lift the oversized fixture first;
            # the packed download stays available either way.
            viewer.unroute(oversized)
            with viewer.expect_download() as original:
                design.get_by_role('button', name='Download HTML').press('Enter')
            packed = original.value.path().read_text(encoding='utf-8')
            assert 'Private Design fixture' in packed
            assert 'href="styles/preview.css"' not in packed
            refresh.press('Enter')
            expect(design.locator('#dsPreviewStatus')).to_be_hidden()
            expect(design.get_by_role('button', name='Open in new window')).to_be_enabled()
            print('PASS: an oversized prepared preview keeps the last result, supports retry and leaves the packed download available', flush=True)
    finally:
        context.close()
    scope = 'Cross-host' if cross_host else 'Same-host'
    print(f'PASS: {scope} Design renders a sandboxed preview with bearer authentication and no session cookie', flush=True)


def _api_request(backend_url, path, token=None, method='GET', data=None):
    request = urllib.request.Request(
        backend_url + path,
        method=method,
        data=json.dumps(data).encode('utf-8') if data is not None else None,
        headers={'Content-Type': 'application/json',
                 **({'Authorization': f'Bearer {token}'} if token else {})},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def verify_design_ownership_in_browser(page, browser, frontend_url, backend_url, token, *, db_path):
    """Two-account Design ownership in the real app.

    The signed-in owner claims the legacy fixture design, a second
    account (inserted into the isolated smoke database, since the app
    is single-registration) is denied the preview, download and direct
    API reads with 404, and the owner can still open the now-owned
    design. The frontend and API run on different ports, so this also
    exercises the production-style origin pair for an owned design.
    """
    import secrets
    import sqlite3
    import uuid

    status, body = _api_request(backend_url, '/api/designs/proj-browser-fixture/claim', token, method='POST', data={})
    assert status == 200, f'Claim failed: {status} {body!r}'
    assert json.loads(body)['legacy'] is True
    snapshot = Path(db_path).parent
    sys.path.insert(0, str(snapshot / 'mainfiles'))
    try:
        from backend.auth import _hash_password
    finally:
        sys.path.remove(str(snapshot / 'mainfiles'))
    second = {'username': 'other-smoke-user', 'password': 'Other-Smoke-Password-123'}
    salt = secrets.token_hex(16)
    user_id = uuid.uuid4().hex[:12]
    with sqlite3.connect(str(db_path), timeout=30) as connection:
        connection.execute(
            'INSERT INTO users (id, username, password_salt, password_hash, created_at) VALUES (?, ?, ?, ?, ?)',
            (user_id, second['username'], salt, _hash_password(second['password'], salt),
             '2026-12-03T00:00:00+00:00'),
        )
        connection.commit()
    status, body = _api_request(backend_url, '/api/auth/login', None, method='POST', data=second)
    assert status == 200, f'Second-account login failed: {status} {body!r}'
    other_token = json.loads(body)['access_token']
    status, _body = _api_request(backend_url, '/api/designs/proj-browser-fixture/index.html', other_token)
    assert status == 404, f'Other account read expected 404, got {status}'
    status, _body = _api_request(backend_url, '/api/designs/proj-browser-fixture/claim', other_token, method='POST', data={})
    assert status == 404, f'Other account claim expected 404, got {status}'

    context = browser.new_context(service_workers='block')
    try:
        context.add_init_script(f"""if (window === window.top) {{
            localStorage.setItem('sangam-api-base', {json.dumps(backend_url + '/api')});
            localStorage.setItem('sangam-access-token', {json.dumps(other_token)});
            localStorage.setItem('sangam:setup-done', '1');
        }}""")
        viewer = context.new_page()
        viewer.route('**/*', lambda route: route.continue_() if route.request.url.startswith(
            (frontend_url + '/', backend_url + '/')) else route.abort())
        viewer.goto(frontend_url, wait_until='domcontentloaded')
        expect(viewer.locator('#authOverlay')).to_be_hidden(timeout=15000)
        design = open_fixture_design(viewer)
        expect(design.locator('#dsPreviewStatus')).to_contain_text(
            'Design not found. It may belong to another account', timeout=15000)
        expect(design.get_by_role('button', name='Download HTML')).to_be_disabled()
        expect(design.locator('iframe')).not_to_have_attribute('srcdoc', re.compile('Private Design fixture'))
        print('PASS: a second account sees the owned Design as not found (may belong to another account) in the real app', flush=True)
    finally:
        context.close()

    design = open_fixture_design(page)
    prototype_heading = design.frame_locator('iframe').get_by_role('heading', name='Private Design fixture')
    expect(prototype_heading).to_be_visible(timeout=15000)
    page.locator('[data-tab-id="tool-create"]').press('Delete')
    page.locator('#mainTab').click()
    print('PASS: the owning account still opens its claimed Design after the second account is denied', flush=True)


def verify_design_previews(page, browser, frontend_url, backend_url, db_path=None):
    with page.expect_response(lambda response: response.request.method == 'HEAD'
                              and response.url.endswith('/designs/proj-browser-fixture/index.html')) as preview_check:
        design = open_fixture_design(page)
    assert preview_check.value.status == 200
    prototype = design.frame_locator('iframe')
    prototype_heading = prototype.get_by_role('heading', name='Private Design fixture')
    expect(prototype_heading).to_be_visible()
    expect(prototype_heading).to_have_css('color', 'rgb(27, 66, 99)')
    expect(prototype_heading).to_have_css('background-image', re.compile(r'^url\("data:image/png;base64,'))
    expect(prototype_heading).to_have_attribute('data-script-ready', 'true')
    expect(prototype.get_by_role('img', name='Fixture preview image')).to_have_js_property('naturalWidth', 1)
    with page.expect_download() as design_download:
        design.get_by_role('button', name='Download HTML').press('Enter')
    assert design_download.value.suggested_filename == 'index.html'
    # Round S-B: Download packs the design's own style, script
    # and pictures into the one HTML file, so it opens from
    # disk instead of pointing at files left behind.
    downloaded = design_download.value.path().read_text(encoding='utf-8')
    assert 'Private Design fixture' in downloaded
    assert 'rgb(27,66,99)' in downloaded.replace(' ', '')
    assert "dataset.scriptReady = 'true'" in downloaded
    assert 'data:image/png;base64,' in downloaded
    assert 'href="styles/preview.css"' not in downloaded
    assert 'src="preview.js"' not in downloaded
    assert 'src="pixel.png"' not in downloaded
    page.locator('[data-tab-id="tool-create"]').press('Delete')
    page.locator('#mainTab').click()
    print('PASS: Design loads local styles, scripts and images in the signed-in sandbox and downloads one packed HTML file', flush=True)
    # Round V-C: an empty design and a partially broken design say
    # so in plain words (desktop, then the empty one at 390px),
    # with Refresh/Download reachable — never a silent blank frame.
    for broken_id, words in (('proj-browser-empty', 'This design file is empty'),
                             ('proj-browser-partial', 'Preview is showing, but')):
        page.evaluate('''async (pid) => {
            const {getSettingsAccount} = await import('/js/shared/settings_store.js');
            const {openToolTab} = await import('/js/features/tabs/tabs.js');
            localStorage.setItem(`sangam:design-project:${getSettingsAccount().cacheKey}`, pid);
            openToolTab('create.design');
        }''', broken_id)
        broken = page.locator('[id="tabbody-tool-create"]')
        expect(broken.locator('#dsPreviewStatus')).to_contain_text(words, timeout=20000)
        expect(broken.get_by_role('button', name='Refresh preview')).to_be_enabled()
        expect(broken.get_by_role('button', name='Download HTML')).to_be_enabled()
        if broken_id == 'proj-browser-empty':
            expect(broken.frame_locator('iframe').locator('body')).to_contain_text(
                'nothing to preview')
            # RW-B: phone width WITH reload — the newest draft
            # (the caller's unsent new-chat draft) must come back
            # visible, never hidden behind the remembered chat;
            # the caller asserts the draft right after this.
            # Precondition: draft recovery must be ON for that
            # proof. The full sequence's Privacy block leaves it
            # opted out for the rest of the run, and with the
            # opt-out honoured nothing is persisted across the
            # reload (composer correctly empty). Enable it for
            # this reload only, then restore the prior state so
            # the rest of the run keeps its documented setting;
            # restoring deletes the snapshot, not the words in
            # the composer.
            recovery_was_enabled = _chat_draft_recovery_enabled(page)
            _set_chat_draft_recovery(page, True)
            page.set_viewport_size({'width': 390, 'height': 844})
            page.reload()
            expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
            if not page.locator('[data-tab-id="tool-create"]').count():
                page.evaluate("async () => { const {openToolTab} = await import('/js/features/tabs/tabs.js'); openToolTab('create.design'); }")
            expect(broken.locator('#dsPreviewStatus')).to_contain_text(words, timeout=20000)
            page.set_viewport_size({'width': 1440, 'height': 900})
            _set_chat_draft_recovery(page, recovery_was_enabled)
        if page.locator('[data-tab-id="tool-create"]').count():
            page.locator('[data-tab-id="tool-create"]').press('Delete')
        page.locator('#mainTab').click()
    print('PASS: empty and partially broken Design previews fail in plain words with recovery, desktop and 390px', flush=True)
    token = page.evaluate("localStorage.getItem('sangam-access-token')")
    for cross_host in (True, False):
        verify_design_without_preview_cookie(browser, frontend_url, backend_url, token, cross_host=cross_host)
    if db_path is None:
        print('SKIP: Design ownership browser check needs the isolated database path.', flush=True)
    else:
        verify_design_ownership_in_browser(page, browser, frontend_url, backend_url, token, db_path=db_path)


def _workspace_memory_enabled(page):
    return page.evaluate("async () => (await import('/js/features/tabs/tabs.js')).getWorkspaceMemoryPreference().enabled")


def _set_workspace_memory(page, enabled):
    # FIN-6 (D-FIN-6-2): REF-4 (M-P34) moved this toggle from the "+"
    # picker to Settings › Privacy & Data; drive the same exported setter
    # the Settings checkbox calls (privacy.js), so the reload assertions
    # below still prove the behaviour end-to-end.
    assert page.evaluate("async (next) => (await import('/js/features/tabs/tabs.js')).setWorkspaceMemoryEnabled(next)", enabled) is True
    assert _workspace_memory_enabled(page) is enabled


def _chat_draft_recovery_enabled(page):
    return page.evaluate("async () => (await import('/js/features/chat/draft_recovery.js')).getDraftRecoveryPreference().enabled")


def _set_chat_draft_recovery(page, enabled):
    # FIN-6 (D-FIN-6-2): same REF-4 move as workspace memory above.
    assert page.evaluate("async (next) => (await import('/js/features/chat/draft_recovery.js')).setDraftRecoveryEnabled(next)", enabled) is True
    assert _chat_draft_recovery_enabled(page) is enabled


def _document_draft_recovery_enabled(page):
    return page.evaluate("async () => (await import('/js/features/create/document_drafts.js')).getDocumentDraftRecoveryPreference().enabled")


def _set_document_draft_recovery(page, enabled):
    # FIN-6 (D-FIN-6-2): same REF-4 move as workspace memory above.
    assert page.evaluate("async (next) => (await import('/js/features/create/document_drafts.js')).setDocumentDraftRecoveryEnabled(next)", enabled) is True
    assert _document_draft_recovery_enabled(page) is enabled

def run_browser(frontend_url, backend_url, artifacts, *, visual=False, update_visuals=False, code_only=False,  # noqa: PLR0912, PLR0911 — run_browser dispatches ~50 check suites by flags; branches are the dispatch table and returns are per-suite early exits, not nested logic
                media_only=False, share_only=False, design_only=False, perf_only=False, auto_search_only=False,
                code_completeness_only=False, file_links_only=False, continue_retry_only=False, eval_only=False, db_path=None):
    with sync_playwright() as pw:
        # FIX16-SMOKE: parallel verification workers share this VM;
        # Playwright's 5s expect default flakes on exact-text checks
        # (Files search stuck at 'Loading files…' past 5s under load,
        # passing in <5s quiet). Assertions are unchanged; a genuinely
        # stuck surface still fails, just after 15s instead of 5s.
        expect.set_options(timeout=15000)
        browser = pw.chromium.launch()
        try:
            # Service-worker fetches bypass Playwright page routes.
            context = browser.new_context(
                viewport={'width': 1440, 'height': 900}, service_workers='block',
                **({'locale': 'en-US', 'timezone_id': 'UTC', 'reduced_motion': 'reduce'} if visual else {}),
            )
            page = context.new_page()
            page_errors = []
            local_failures = []
            page.on('pageerror', lambda error: page_errors.append(str(error)))
            page.on('console', lambda m: print('CONSOLE', m.type, m.text[:400], flush=True) if m.type in ('error','warning') else None)

            def record_local_failure(request, reason):
                if request.url.startswith((frontend_url + '/', backend_url + '/')):
                    local_failures.append((urllib.parse.urlsplit(request.url).path, reason))

            page.on('requestfailed', lambda request: record_local_failure(request, request.failure))
            page.on('response', lambda response: response.status >= 400
                    and record_local_failure(response.request, response.status))

            def route_local_only(route):
                if route.request.url.startswith((frontend_url + '/', backend_url + '/')):
                    route.continue_()
                else:
                    route.abort()

            page.route('**/*', route_local_only)
            pending_models = []
            focused = visual or code_only or media_only or share_only or design_only or perf_only or auto_search_only \
                or code_completeness_only or file_links_only or continue_retry_only or eval_only
            if focused:
                context.add_init_script("if (window === window.top) localStorage.setItem('sangam:setup-done', '1');")
            else:
                page.route('**/api/models', _route_collector(pending_models))
            context.add_init_script(f"if (window === window.top) localStorage.setItem('sangam-api-base', {json.dumps(backend_url + '/api')});")
            register_smoke_account(backend_url)
            page.goto(frontend_url, wait_until='domcontentloaded', timeout=60000)
            # P9-FLOW: pure welcome first — Begin shows sign-in.
            expect(page.locator('#authBegin')).to_be_visible(timeout=30000)
            page.locator('#authBegin').click()
            page.locator('#authUsername').fill('smokeuser')
            page.locator('#authPassword').fill('Smoke-Test-Password-123')
            with nullcontext() if focused else page.expect_request('**/api/models'):
                page.locator('#authSubmit').click()
            expect(page.locator('#authOverlay')).to_have_class(re.compile('hidden'), timeout=30000)
            expect(page.locator('#messageInput')).to_be_visible()
            if visual:
                from chat_visuals import verify_chat_visuals

                verify_chat_visuals(page, artifacts / 'visual', update=update_visuals)
                assert not page_errors, page_errors
                return
            if code_only:
                verify_code_document_action(page)
                verify_chat_escalation_suggestions(page)
                assert not page_errors, page_errors
                return
            if media_only:
                verify_hosted_media_replies(page)
                verify_openrouter_image_studio(page)
                assert not page_errors, page_errors
                return
            if share_only:
                verify_project_chat_sharing(page, backend_url)
                assert not page_errors, page_errors
                return
            if design_only:
                verify_design_previews(page, browser, frontend_url, backend_url, db_path=db_path)
                assert not page_errors, page_errors
                return
            if perf_only:
                verify_perf_generation_indicator(page)
                verify_perf_ttft_mock(page)
                assert not page_errors, page_errors
                return
            if auto_search_only:
                verify_chat_auto_web_search(page)
                assert not page_errors, page_errors
                return
            if code_completeness_only:
                verify_code_completeness(page)
                assert not page_errors, page_errors
                return
            if file_links_only:
                verify_file_links(page)
                assert not page_errors, page_errors
                return
            if continue_retry_only:
                verify_continue_retry_cluster(page, backend_url, db_path=db_path)
                assert not page_errors, page_errors
                return
            if eval_only:
                verify_eval_cluster(page, backend_url, db_path=db_path)
                assert not page_errors, page_errors
                return
            verify_saved_session_startup(browser, frontend_url, backend_url,
                                         page.evaluate("localStorage.getItem('sangam-access-token')"))
            print('PASS: isolated backend startup, registration, UI login and default Chat', flush=True)
            page.locator('#messageInput').fill('Preserve this unsent draft')
            file_route = '**/api/files'
            page.route(file_route, lambda route: route.fulfill(json={'file_id': 'e1b2c3d4e5f6', 'size_bytes': 5}))
            page.locator('#fileInput').set_input_files({
                'name': 'early.txt', 'mimeType': 'text/plain', 'buffer': b'early',
            })
            expect(page.locator('#fileChips')).to_contain_text('early.txt')
            expect(page.locator('#fileChips')).not_to_contain_text('Uploading')
            page.get_by_role('button', name='Preview early.txt').click()
            attachment_preview = page.get_by_role('dialog', name='early.txt')
            expect(attachment_preview.locator('pre')).to_have_text('early')
            attachment_preview.get_by_role('button', name='Close preview').click()
            expect(attachment_preview).to_have_count(0)
            page.unroute(file_route)
            # setup.js loads early at boot now (RJ-B parallel setup),
            # so do not expect its request here — release the held
            # model catalogue and assert setup settles: the mock
            # model is ready, so no panel and setup marked done.
            for route in pending_models:
                route.continue_()
            page.unroute('**/api/models')
            page.wait_for_function(
                "() => localStorage.getItem('sangam:setup-done') === '1'",
                timeout=30000)
            expect(page.locator('#firstRunSetup')).to_have_count(0)
            expect(page.locator('#fileChips')).to_contain_text('early.txt')
            page.get_by_role('button', name='Remove early.txt').click()
            # D-SB-12: the rail is gone — Library opens from the palette;
            # the second open must still focus the singleton tab, not
            # create a second one. The aria-current assertion used to
            # read the rail item's active state; the tab's aria-selected
            # is the equivalent now.
            page.keyboard.press('Control+p')
            # The palette open is async (openPalette awaits feature flags
            # and the tabs import), so wait for the overlay to unhide
            # before typing into it.
            page.wait_for_selector('#paletteOverlay:not(.hidden)', timeout=5000)
            page.locator('#paletteInput').fill('Open Library')
            page.locator('#paletteInput').press('Enter')
            # Opening Library creates no Home tab (the old assertion
            # scoped this to the tab strip against the rail button).
            expect(page.locator('[data-tab-id="tool-home"]')).to_have_count(0)
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_attribute('aria-selected', 'true')
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'false')
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Library')
            page.locator('#paletteInput').press('Enter')
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_count(1)
            page.locator('#mainTab').click()
            expect(page.get_by_role('tab', name='Chat', exact=True)).to_have_attribute('aria-selected', 'true')
            expect(page.get_by_role('button', name='New chat', exact=True)).to_have_count(1)
            page.locator('[data-tab-id="tool-library"]').click()
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_attribute('aria-selected', 'true')
            page.locator('.tab-active .tab-close').click()
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_count(0)
            expect(page.locator('#messageInput')).to_have_value('Preserve this unsent draft')
            print('PASS: early startup draft and sidebar/tab identity, selection, close and draft retention', flush=True)
            page.locator('#tabAdd').click()
            # REF-15: REF-10 (D-REF-16-A) made Overview a TOOL_DEFS page
            # (D-SB-12: the rail entry is gone, but Overview is still a
            # page), so the '+' picker lists it — this count-0 assertion,
            # written when 'home' was no page at all, fails at base too.
            # Assert the intended design instead: Overview is offered once.
            expect(page.locator('[data-tab-page="home"]')).to_have_count(1)
            page.locator('[data-picker-all]').click()
            page.locator('[data-tab-tool="library.templates"]').click()
            expect(page.locator('#toolView')).to_contain_text('Prompt templates')
            page.locator('#mainTab').click()
            expect(page.locator('#messageInput')).to_have_value('Preserve this unsent draft')
            print('PASS: full-app Library tab and draft preservation', flush=True)
            files_chat = page.locator('#messageInput')
            file_draft = files_chat.input_value()
            files_chat.fill('/files')
            files_chat.press('Enter')
            files_tab = page.locator('[data-tab-id="tool-knowledge"]')
            expect(files_tab).to_have_attribute('aria-selected', 'true')
            files_panel = page.locator('[id="tabbody-tool-knowledge"]')
            expect(files_panel.locator('[data-knsection="files"]')).to_have_attribute('aria-selected', 'true')
            files_panel.get_by_role('searchbox', name='Search files').fill('not-present.txt')
            files_panel.get_by_role('button', name='Search files').click()
            expect(files_panel.locator('[data-file-status]')).to_have_text('No results for "not-present.txt".')
            project_id = page.evaluate('''async () => {
                const { apiPost } = await import('/js/shared/http.js');
                const result = await apiPost('/projects', { name: 'Files workspace fixture' });
                return (await result.json()).id;
            }''')
            files_panel.get_by_role('button', name='Refresh files').click()
            project_scope = files_panel.get_by_role('combobox', name='File scope')
            expect(project_scope).to_contain_text('Files workspace fixture')
            filename = files_panel.get_by_role('searchbox', name='Search files')
            filename.fill('files-workspace.txt')
            filename.press('Enter')
            files_panel.get_by_text('Upload files', exact=True).click()  # P12-CAPABILITY multi-upload
            upload_input = files_panel.get_by_label('Choose files')
            upload_input.set_input_files({
                'name': 'files-workspace.txt', 'mimeType': 'text/plain',
                'buffer': b'Files workspace fixture with <b>literal text</b>',
            })
            expect(files_tab).to_have_attribute('data-unsaved-workspace', '')
            pending_uploads = []
            page.route(file_route, _route_collector(pending_uploads))
            with page.expect_request(lambda request: request.url.endswith('/api/files') and request.method == 'POST'):
                files_panel.get_by_role('button', name='Upload the chosen files', exact=True).click()
            close_prompts = []
            # REF-9 (D-REF-20): workspace closes confirm through the
            # styled overlay, not a native dialog.
            overlay = page.locator('[data-test-id="confirm-overlay"]')
            page.locator('.tab-active .tab-close').press('Enter')
            expect(overlay).to_be_visible()
            close_prompts.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()
            assert close_prompts and 'leave submitted server requests running' in close_prompts[0]
            expect(upload_input).to_have_js_property('disabled', True)
            pending_uploads[0].continue_()
            page.unroute(file_route)
            expect(files_panel.locator('[data-upload-status]')).to_have_text('files-workspace.txt uploaded.', timeout=30000)
            expect(files_tab).not_to_have_attribute('data-unsaved-workspace', '')
            row = files_panel.get_by_role('listitem').filter(has_text='files-workspace.txt')
            row.locator('summary').press('Enter')
            expect(row.locator('pre')).to_contain_text('<b>literal text</b>')
            expect(row.locator('pre b')).to_have_count(0)
            original = row.get_by_role('button', name='Download original files-workspace.txt')
            original_route = '**/api/files/*/download'
            page.route(original_route, lambda route: route.fulfill(status=503, json={'detail': 'Download fixture unavailable'}))
            original.press('Enter')
            expect(row.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
            expect(original).to_be_focused()
            page.unroute(original_route)
            with page.expect_download() as files_original:
                original.press('Enter')
            assert files_original.value.suggested_filename == 'files-workspace.txt'
            assert files_original.value.path().read_bytes() == b'Files workspace fixture with <b>literal text</b>'
            print('PASS: Files retries an original download and receives the exact uploaded bytes', flush=True)
            row.get_by_role('combobox', name='Project for this file').select_option(project_id)
            expect(files_tab).to_have_attribute('data-unsaved-workspace', '')
            row.get_by_role('button', name='Add to project').press('Enter')
            expect(row).to_contain_text('File added to Files workspace fixture.')
            expect(files_tab).not_to_have_attribute('data-unsaved-workspace', '')
            project_scope.select_option(project_id)
            # P45-SEAM: since P45-UI38 the shown files stay (frozen,
            # dimmed) until the scoped view loads, so the summary
            # press must wait for that load — pressing during it
            # acted on the stale row and the fresh collapsed row
            # then hid "Remove from project" (30 s timeout, 2/2
            # quiet reproductions). Waiting for the scoped page
            # status also asserts the reload landed.
            expect(files_panel.locator('[data-file-status]')).to_have_text('Page 1 · 1 file')
            row.locator('summary').press('Enter')
            row.get_by_role('button', name='Remove from project').press('Enter')
            expect(files_panel.locator('[data-file-status]')).to_have_text('No results for "files-workspace.txt".')
            expect(project_scope).to_be_focused()
            project_scope.select_option('')
            expect(row).to_be_visible()
            print('PASS: Files uploaded through the API, protected pending work and linked or removed a project file', flush=True)
            row.locator('summary').press('Enter')
            delete_file = row.get_by_role('button', name='Delete files-workspace.txt', exact=True)
            delete_route = '**/api/files/*'
            deleting = []

            def hold_file_deletion(route):
                if route.request.method == 'DELETE':
                    deleting.append(route)
                else:
                    route.fallback()

            page.route(delete_route, hold_file_deletion)
            delete_file.press('Enter')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            assert not deleting
            expect(delete_file).to_be_focused()
            with page.expect_request(lambda request: request.method == 'DELETE' and '/api/files/' in request.url):
                delete_file.press('Enter')
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Delete', exact=True).click()  # G2 undoable delete
            expect(files_panel.locator('.files-workspace')).to_have_attribute('data-workspace-pending-action', '')
            files_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(files_tab).to_have_attribute('aria-selected', 'true')
            delete_file.focus()
            deleting[0].fulfill(status=503, json={'detail': 'Temporary service outage'})
            expect(files_panel.locator('[data-file-action-status]')).to_have_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
            expect(original).to_be_visible()
            expect(delete_file).to_be_focused()
            with page.expect_request(lambda request: request.method == 'DELETE' and '/api/files/' in request.url):
                delete_file.press('Enter')
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Delete', exact=True).click()  # G2 undoable delete
            expect(files_panel.locator('.files-workspace')).to_have_attribute('data-workspace-pending-action', '')
            deleting[1].fulfill(status=503, json={'detail': {
                'code': 'file_cleanup_pending', 'message': 'Search data is unavailable. Retry deleting this file.',
            }})
            retry_delete = row.get_by_role('button', name='Retry deleting files-workspace.txt', exact=True)
            expect(retry_delete).to_be_focused()
            expect(row).to_contain_text('Deletion is pending.')
            expect(row.get_by_role('button', name='Download original files-workspace.txt')).to_have_count(0)
            page.unroute(delete_route, hold_file_deletion)
            with page.expect_response(lambda response: response.request.method == 'DELETE'
                                      and '/api/files/' in response.url) as deleted:
                retry_delete.press('Enter')
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Continue deleting').click()
            if deleted.value.status != 204 and os.getenv("GITHUB_ACTIONS"):
                print(f"::error::File cleanup returned HTTP {deleted.value.status}")
            assert deleted.value.status == 204, deleted.value.status
            expect(row).to_have_count(0)
            expect(filename).to_be_focused()
            print('PASS: Files confirms deletion, protects the submitted action and retries the same owned upload', flush=True)
            page.locator('#mainTab').click()
            files_chat.fill(file_draft)
            print('PASS: Files opens from Chat and searches uploaded metadata through the real API', flush=True)
            files_chat.fill('/models')
            files_chat.press('Enter')
            models_panel = page.locator('[id="tabbody-tool-settings"]')
            expect(page.locator('#toolViewTitle')).to_contain_text('Settings')
            # D-P4-A2-2: the catalog is a section of the Settings tab now,
            # so scope to its host — the page holds other searchboxes and
            # status regions (provider keys, connectors, …).
            catalog = models_panel.locator('[data-settings-section="model-catalog"]')
            catalog.get_by_role('searchbox', name='Search models').fill('smoke-test')
            expect(catalog.get_by_role('status')).to_have_text('1 listed model')
            catalog.get_by_text('Mock (smoke test)', exact=True).click()
            expect(catalog.get_by_text('mock::smoke-test', exact=False)).to_be_visible()
            page.locator('#mainTab').click()
            files_chat.fill(file_draft)
            print('PASS: Models opens from Chat and shows catalog capabilities from the real API', flush=True)
            model_catalog_route = '**/api/models'
            provider_status_route = '**/api/providers'
            model_button = page.locator('#modelSelectorBtn')
            page.route(model_catalog_route, lambda route: route.fulfill(
                status=503, json={'detail': 'Catalog temporarily unavailable'},
            ))
            page.evaluate("window.dispatchEvent(new Event('sangam:models-changed'))")
            model_button.press('Enter')
            expect(page.get_by_role('status').filter(has_text='Showing the last loaded models')).to_be_visible()
            expect(model_button).to_contain_text('Mock (smoke test)')
            expect(files_chat).to_have_value(file_draft)
            page.unroute(model_catalog_route)
            pending_provider_status = []
            page.route(provider_status_route, _route_collector(pending_provider_status))
            model_search = page.locator('#modelSearch')
            expect(model_search).to_be_focused()
            with page.expect_response(model_catalog_route) as retry_catalog:
                page.get_by_role('button', name='Try loading models again').press('Enter')
            # FIX2-PERF: unchanged catalogue revalidates 304/0 B and the
            # snapshot is reused — 304 is a successful retry here.
            assert retry_catalog.value.status in (200, 304)
            expect(page.get_by_role('button', name='Try loading models again')).to_have_count(0)
            expect(model_button).to_contain_text('Mock (smoke test)')
            expect(model_search).to_be_focused()
            assert len(pending_provider_status) == 1
            model_option = page.get_by_role('button', name=re.compile(r'Mock \(smoke test\)'))
            model_option = model_option.and_(page.locator('.model-option'))
            model_search.fill('smoke tool')
            model_search.press('ArrowDown')
            expect(model_option).to_be_focused()
            pending_provider_status[0].fulfill(json=[{'id': 'mock', 'label': 'Mock', 'state': 'local'}])
            expect(page.locator('.model-group-label')).to_have_text('Mock · Local test model')
            expect(page.locator('#connPulse')).to_have_text('Local providers only')
            expect(model_option).to_be_focused()
            page.unroute(provider_status_route)
            page.route(provider_status_route, lambda route: route.abort('internetdisconnected'))
            page.evaluate("window.dispatchEvent(new Event('sangam:models-changed'))")
            # P47-UI40 stale-keep: loaded catalog remains, status may be out of date.
            expect(page.locator('#connPulse')).to_have_text('Provider status may be out of date')
            expect(model_option).to_be_focused()
            model_option.press('Escape')
            expect(model_button).to_be_focused()
            expect(files_chat).to_have_value(file_draft)
            page.unroute(provider_status_route)
            page.evaluate("""async () => {
                const {setProviders} = await import('/js/core/state.js');
                const {apiFetch} = await import('/js/shared/http.js');
                setProviders(await (await apiFetch('/providers')).json());
            }""")
            print('PASS: model refresh retains the prior catalog and model search preserves keyboard focus and the draft', flush=True)
            files_chat.fill('/templates')
            files_chat.press('Enter')
            prompts = page.locator('[id="tabbody-tool-library"]')
            expect(prompts.get_by_role('heading', name='Prompt templates')).to_be_visible()
            # P15-UI8: template buttons are named per template
            # ("Use template <name> in chat"); target the action hook.
            prompts.locator('[data-use-tpl]').last.click()
            # P7-11: a template with {{variables}} asks for values first.
            page.get_by_role('textbox', name='diff').fill('smoke diff')
            page.get_by_role('button', name='Use prompt').click()
            expect(files_chat).to_have_value(re.compile(r'^Write a conventional commit message'))
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
            files_chat.fill(file_draft)
            print('PASS: Prompt templates open from Chat and fill an editable composer without sending', flush=True)
            saved_document = page.evaluate('''async () => {
                const {apiPost} = await import('/js/shared/http.js');
                const response = await apiPost('/artifacts', {
                    type: 'doc', title: 'Saved project fixture', content: 'Browser document search marker',
                });
                return (await response.json()).id;
            }''')
            saved_source = page.evaluate('''async () => {
                const {apiPost} = await import('/js/shared/http.js');
                const notebook = await (await apiPost('/notebooks', {name: 'Project test notebook'})).json();
                const note = await apiPost('/notebooks/' + notebook.id + '/notes', {
                    title: 'Saved project note', content: 'Notebook search marker with <b>literal markup</b>',
                });
                const webpage = await apiPost('/notebooks/' + notebook.id + '/sources', {
                    kind: 'url', ref: 'https://example.com/project-brief',
                });
                return {note: (await note.json()).id, webpage: (await webpage.json()).id};
            }''')
            saved_note = saved_source['note']
            saved_webpage = saved_source['webpage']
            files_chat.fill('/projects')
            files_chat.press('Enter')
            projects = page.locator('[id="tabbody-tool-knowledge"]')
            project_tab = page.locator('[data-tab-id="tool-knowledge"]')

            def keep_pending_project_open():
                confirmations = []
                # REF-9 (D-REF-20): workspace closes confirm through the
                # styled overlay, not a native dialog.
                project_tab.press('Delete')
                expect(overlay).to_be_visible()
                confirmations.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert 'submitted server requests running' in confirmations[0]
                expect(page.locator('#toolViewTitle')).to_contain_text('Knowledge')

            projects.get_by_role('textbox', name='Name', exact=True).fill('Browser project')
            projects.get_by_role('textbox', name='Chat instructions').fill('Use browser project terminology.')
            projects.get_by_role('combobox', name='Default Chat model').select_option('mock::smoke-test')
            projects.get_by_role('checkbox', name='Let the model use tools in project chat').uncheck()
            projects.get_by_role('textbox', name='Project memory').fill('Editorial memory fixture')
            projects.get_by_role('checkbox', name='Use summaries from other conversations in this project').check()
            projects.get_by_role('spinbutton', name='Days before archive review').fill('15')
            projects.get_by_role('button', name='Create project').click()
            expect(projects.get_by_role('heading', name='Conversations')).to_be_visible()
            expect(projects.get_by_role('combobox', name='Open a project', exact=True)).to_contain_text('Browser project')
            expect(projects.get_by_role('spinbutton', name='Days before archive review')).to_have_value('15')
            project_picker = projects.get_by_role('combobox', name='Open a project', exact=True)
            settings_project_id = project_picker.input_value()
            page.evaluate('''async (id) => {
                const {apiPut} = await import('/js/shared/http.js');
                await apiPut('/projects/' + id, {
                    name: 'Browser project', instructions: 'Use the updated browser project terminology.',
                });
            }''', settings_project_id)
            retention_days = projects.get_by_role('spinbutton', name='Days before archive review')
            retention_days.fill('19')
            with page.expect_response(lambda response: response.url.endswith('/api/projects/' + settings_project_id)
                                      and response.request.method == 'PUT') as rejected_project:
                projects.get_by_role('button', name='Save project').click()
            assert rejected_project.value.status == 409
            expect(retention_days).to_have_value('19')
            projects.get_by_role('button', name='Load latest settings and keep edits').press('Enter')
            expect(projects.get_by_role('textbox', name='Chat instructions')).to_have_value(
                'Use the updated browser project terminology.')
            expect(retention_days).to_have_value('19')
            with page.expect_response(lambda response: response.url.endswith('/api/projects/' + settings_project_id)
                                      and response.request.method == 'PUT') as recovered_project:
                projects.get_by_role('button', name='Save project').click()
            assert recovered_project.value.json()['archive_retention_days'] == 19
            expect(project_tab).not_to_have_attribute('data-unsaved-workspace', '')
            print('PASS: Project settings reject stale saves and keep local edits when loading independent saved changes', flush=True)
            plan = projects.get_by_role('region', name='Project plan')
            plan.get_by_role('button', name='Add milestone').click()
            plan.get_by_role('textbox', name='Title').fill('Launch preparation')
            expect(project_tab).to_have_attribute('data-unsaved-workspace', '')
            plan_route = '**/api/projects/*/plan'
            plan_writes = []

            def delay_plan_write(route):
                if route.request.method == 'POST':
                    plan_writes.append(route)
                else:
                    route.continue_()

            page.route(plan_route, delay_plan_write)
            with page.expect_request(lambda request: request.method == 'POST' and request.url.endswith('/plan')):
                plan.get_by_role('button', name='Save milestone').click()
            keep_pending_project_open()
            expect(plan.get_by_role('textbox', name='Title')).to_have_value('Launch preparation')
            plan_writes[0].continue_()
            page.unroute(plan_route, delay_plan_write)
            expect(plan.get_by_role('button', name='Edit milestone Launch preparation')).to_be_visible()
            expect(plan).not_to_have_attribute('data-workspace-pending-action', '')
            expect(project_tab).not_to_have_attribute('data-unsaved-workspace', '')
            print('PASS: Canceling Projects close preserves a pending plan save and its draft', flush=True)
            plan.get_by_role('button', name='Add task').click()
            plan.get_by_role('textbox', name='Title').fill('Verify project replies')
            plan.get_by_role('combobox', name='Status').select_option('in_progress')
            plan.get_by_role('combobox', name='Milestone').select_option(label='Launch preparation')
            plan.get_by_role('textbox', name='Checkpoint').fill('Resume with the source-picker verification.')
            plan.get_by_role('button', name='Save task').click()
            expect(plan).to_contain_text('Next task: Verify project replies')
            plan.get_by_role('button', name='Resume task').click()
            expect(plan.get_by_role('textbox', name='Checkpoint')).to_have_value('Resume with the source-picker verification.')
            plan.get_by_role('combobox', name='Status').select_option('done')
            plan.get_by_role('button', name='Save task').click()
            expect(plan).to_contain_text('1 of 1 tasks done')
            expect(plan).to_contain_text('Last completed: Verify project replies')
            expect(plan.get_by_role('button', name='Resume task')).to_have_count(0)
            projects.get_by_role('searchbox', name='Find a saved document to add').fill('project fixture')
            with page.expect_response(lambda response: '/api/artifacts?' in response.url and 'q=' in response.url):
                projects.get_by_role('button', name='Find documents').click()
            projects.get_by_role('combobox', name='Add saved document').select_option(value=saved_document)
            membership_route = f'**/api/projects/{settings_project_id}/documents/{saved_document}'
            pending_membership = []
            page.route(membership_route, _route_collector(pending_membership))
            with page.expect_request(membership_route):
                projects.get_by_role('button', name='Add document', exact=True).click()
            membership_warnings = []

            project_tab.press('Delete')
            expect(overlay).to_be_visible()
            membership_warnings.append(overlay.inner_text())
            overlay.get_by_role('button', name='Close').click()
            assert 'submitted server requests running' in membership_warnings[0]
            expect(project_tab).to_have_count(0)
            with page.expect_response(membership_route) as membership_saved:
                pending_membership[0].continue_()
            assert membership_saved.value.ok, membership_saved.value.text()
            page.unroute(membership_route)
            files_chat.fill('/projects')
            files_chat.press('Enter')
            projects.get_by_role('combobox', name='Open a project', exact=True).select_option(value=settings_project_id)
            # D-STAB14-10: exactly one Remove per linked source — the
            # unified Knowledge list is the single place with the action
            # (a second copy in the per-kind list broke strict mode here).
            expect(projects.get_by_role('button', name='Remove Saved project fixture')).to_have_count(1)
            expect(projects.get_by_role('button', name='Remove Saved project fixture')).to_be_visible()
            print('PASS: Closing Projects leaves a submitted membership change running and reopening shows the saved link', flush=True)
            source_settings_button = projects.get_by_role('button', name='Source settings for Saved project fixture')
            source_settings_button.click()
            source_settings = projects.get_by_role('dialog', name='Project source settings')
            source_settings.get_by_role('combobox', name='Priority').select_option('preferred')
            source_settings.get_by_role('checkbox', name='Trusted source').check()
            source_settings.get_by_role('button', name='Save source settings').click()
            expect(source_settings).to_have_count(0)
            expect(source_settings_button).to_be_focused()
            expect(projects.get_by_text('Preferred priority · Trusted', exact=False)).to_be_visible()
            projects.get_by_role('searchbox', name='Find a notebook note to add').fill('Project test notebook')
            with page.expect_response(lambda response: '/note-options?q=' in response.url):
                projects.get_by_role('button', name='Find notes').click()
            projects.get_by_role('combobox', name='Add notebook note').select_option(value=saved_note)
            projects.get_by_role('button', name='Add note', exact=True).click()
            expect(projects.get_by_role('button', name='Remove Saved project note')).to_be_visible()
            projects.get_by_role('combobox', name='Add saved webpage').select_option(value=saved_webpage)
            projects.get_by_role('button', name='Add webpage', exact=True).click()
            expect(projects.get_by_role('button', name='Remove https://example.com/project-brief')).to_be_visible()
            with page.expect_download() as project_download:
                projects.get_by_role('button', name='Download a copy of this project').click()
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Export').click()
            snapshot = json.loads(project_download.value.path().read_text(encoding='utf-8'))
            assert snapshot['version'] == 1
            assert snapshot['project']['name'] == 'Browser project'
            assert snapshot['project']['instructions'] == 'Use the updated browser project terminology.'
            assert snapshot['project']['default_model'] == 'mock::smoke-test'
            assert snapshot['project']['allow_model_tools'] is False
            assert 'memory' not in snapshot['project']
            assert snapshot['documents'] == [{'id': saved_document, 'title': 'Saved project fixture'}]
            assert snapshot['notes'][0]['id'] == saved_note
            assert snapshot['webpages'][0]['id'] == saved_webpage
            projects.get_by_role('checkbox', name='Include saved source text').check()
            with page.expect_download() as portable_download:
                projects.get_by_role('button', name='Download a copy of this project').click()
                expect(overlay).to_be_visible()
                overlay.get_by_role('button', name='Export').click()
            portable = json.loads(portable_download.value.path().read_text(encoding='utf-8'))
            assert portable['version'] == 2
            assert portable['documents'][0]['content'] == 'Browser document search marker'
            assert portable['documents'][0]['source_priority'] == 'preferred'
            assert portable['documents'][0]['source_trusted'] is True
            assert portable['project']['memory'] == 'Editorial memory fixture'
            assert portable['plan'][1]['checkpoint'] == 'Resume with the source-picker verification.'
            projects.get_by_role('searchbox', name='Search project sources').fill('fixture-no-such-source')
            projects.get_by_role('button', name='Search project', exact=True).click()
            search_results = projects.get_by_role('region', name='Project search results')
            expect(search_results.get_by_role('status')).to_have_text('No matching project sources.')
            projects.get_by_role('searchbox', name='Search project sources').fill('document search marker')
            projects.get_by_role('button', name='Search project', exact=True).click()
            expect(search_results.get_by_role('button', name='Saved project fixture')).to_be_visible()
            projects.get_by_role('searchbox', name='Search project sources').fill('Notebook search marker')
            projects.get_by_role('button', name='Search project', exact=True).click()
            note_result = search_results.get_by_role('button', name='Saved project note')
            note_result.click()
            preview = projects.get_by_role('dialog', name='Saved project note')
            expect(preview.locator('pre')).to_contain_text('<b>literal markup</b>')
            expect(preview.locator('pre b')).to_have_count(0)
            preview.get_by_role('button', name='Close preview').click()
            expect(note_result).to_be_focused()
            projects.get_by_role('button', name='Remove Saved project note').click()
            expect(projects.get_by_role('button', name='Remove Saved project note')).to_have_count(0)
            projects.get_by_role('searchbox', name='Search project sources').fill('Webpage excerpt marker')
            projects.get_by_role('button', name='Search project', exact=True).click()
            expect(search_results.get_by_role('button', name='https://example.com/project-brief')).to_be_visible()
            projects.get_by_role('button', name='Archive project', exact=True).click()
            expect(projects.get_by_text('Project archived. Tick “Show archived projects” to bring it back.', exact=True)).to_be_visible()
            projects.get_by_role('checkbox', name='Show archived projects').check()
            projects.get_by_role('combobox', name='Open a project', exact=True).select_option(label='Browser project')
            expect(projects.get_by_role('button', name='Remove Saved project fixture')).to_be_visible()
            projects.get_by_role('button', name='Restore project', exact=True).click()
            expect(projects.get_by_text('Project restored.', exact=True)).to_be_visible()
            projects.get_by_role('checkbox', name='Show archived projects').uncheck()
            expect(projects.get_by_role('combobox', name='Open a project', exact=True)).to_contain_text('Browser project')
            projects.locator('summary', has_text='Import a saved project copy').click()
            projects.locator('form[data-project-import] input[type="file"]').set_input_files({
                'name': 'project.json', 'mimeType': 'application/json',
                'buffer': json.dumps(portable).encode('utf-8'),
            })
            import_route = '**/api/projects/import'
            import_writes = []
            page.route(import_route, _route_collector(import_writes))
            with page.expect_request(import_route):
                projects.get_by_role('button', name='Import as new project').click()
            keep_pending_project_open()
            import_writes[0].continue_()
            page.unroute(import_route)
            expect(projects.get_by_text('Imported 0 conversations and 0 messages. Restored 3 saved sources. Restored 2 plan items.', exact=True)).to_be_visible()
            expect(projects).not_to_have_attribute('data-workspace-pending-action', '')
            print('PASS: Canceling Projects close retains a pending snapshot import until it finishes', flush=True)
            expect(plan).to_contain_text('Last completed: Verify project replies')
            expect(plan.get_by_role('region', name='Milestones')).to_contain_text('1 of 1 tasks done')
            expect(projects.get_by_role('textbox', name='Project memory')).to_have_value('Editorial memory fixture')
            expect(projects.get_by_role('button', name='Remove Saved project note')).to_be_visible()
            assert projects.get_by_role('combobox', name='Open a project', exact=True).input_value() != snapshot['project']['id']
            projects.get_by_role('searchbox', name='Find an uploaded file to add').fill('project-brief')
            with page.expect_response(lambda response: '/api/files?q=project-brief' in response.url):
                projects.get_by_role('button', name='Find uploaded files').click()
            projects.get_by_role('combobox', name='Add uploaded file').select_option(
                value=snapshot['webpages'][0]['file_id'])
            projects.get_by_role('button', name='Add file', exact=True).click()
            # P27-EXTRACT-RAG: a hyphenated path segment is lossy in the
            # slug, so the stored name carries the URL digest suffix.
            expect(projects.get_by_role('button', name='Remove example.com-project-brief-4311b26c.txt')).to_be_visible()
            projects.get_by_label('Upload a file to this project').set_input_files({
                'name': 'original-project-file.txt', 'mimeType': 'text/plain', 'buffer': b'Project upload fixture',
            })
            projects.get_by_role('button', name='Upload to project').click()
            expect(projects.get_by_role('button', name='Remove original-project-file.txt')).to_be_visible(timeout=30000)
            page.locator('[data-tab-id="tool-knowledge"]').press('Shift+F10')
            page.get_by_role('menuitem', name='Show Chat beside current tab').press('Enter')
            expect(projects).to_have_attribute('data-split-pane', 'primary')
            expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
            expect(projects.get_by_role('button', name='Remove original-project-file.txt')).to_be_visible()
            page.get_by_role('button', name='Close side panel').press('Enter')
            expect(page.locator('#workspaceViews')).not_to_have_attribute('data-main-split', 'secondary')
            page.locator('#mainTab').click()
            expect(page.get_by_role('button', name='Project source', exact=True)).to_have_count(0)
            page.locator('[data-tab-id="tool-knowledge"]').click()
            projects.get_by_role('combobox', name='Open a project', exact=True).select_option(value=snapshot['project']['id'])
            expect(plan).to_contain_text('Last completed: Verify project replies')
            expect(plan.get_by_role('region', name='Milestones')).to_contain_text('1 of 1 tasks done')
            print('PASS: Project plans save milestones, tasks and a checkpoint and restore progress on reopening', flush=True)
            project_picker = projects.get_by_role('combobox', name='Open a project', exact=True)
            project_picker.select_option(value='')
            projects.get_by_role('textbox', name='Name', exact=True).fill('Project removal fixture')
            with page.expect_response(lambda response: response.url.endswith('/api/projects')
                                      and response.request.method == 'POST') as project_created:
                projects.get_by_role('button', name='Create project').click()
            removal_project = project_created.value.json()['id']
            expect(project_picker).to_have_value(removal_project)
            retained_chat = page.evaluate('''async projectId => {
                const {apiPost} = await import('/js/shared/http.js');
                const chat = await (await apiPost('/chats', {
                    title:'Retained project fixture', project_id:projectId, model:'mock::smoke-test',
                })).json();
                await apiPost('/chats/' + chat.id + '/messages', {messages:[
                    {role:'user', content:'Retain this transcript after deleting its project.'},
                ]});
                return chat.id;
            }''', removal_project)
            delete_project = projects.get_by_role('button', name='Delete project…')
            expect(delete_project).to_be_enabled()
            delete_project.press('Enter')
            deletion = projects.get_by_role('dialog', name='Delete project')
            expect(deletion).to_contain_text('1 conversation to keep')
            deletion.get_by_role('textbox', name='Type the project name').fill('Project removal fixture')
            with page.expect_response(lambda response: response.url.endswith(f'/projects/{removal_project}')
                                      and response.request.method == 'DELETE') as project_deleted:
                deletion.get_by_role('button', name='Permanently delete project').press('Enter')
            assert project_deleted.value.status == 200  # H3: undo handle in body
            assert project_deleted.value.json().get('undo_journal_id')
            expect(deletion).to_have_count(0)
            expect(project_picker).to_be_focused()
            expect(project_picker.get_by_role('option', name='Project removal fixture')).to_have_count(0)
            retained = page.evaluate('''async chatId => {
                const {apiFetch, apiGet} = await import('/js/shared/http.js');
                const path = '/chats/' + chatId;
                const chat = await (await apiGet(path)).json();
                await apiFetch(path, {method:'DELETE'});
                const {loadChatList} = await import('/js/features/sidebar/sidebar.js');
                await loadChatList();
                return chat;
            }''', retained_chat)
            assert retained['project_id'] is None and retained['messages'][0]['content'].startswith('Retain this transcript')
            project_picker.select_option(value=snapshot['project']['id'])
            expect(plan.get_by_role('region', name='Milestones')).to_contain_text('1 of 1 tasks done')
            print('PASS: Project deletion confirms the real reviewed API and retains the signed-in account’s transcript', flush=True)
            projects.get_by_role('textbox', name='Conversation title').fill('Project source smoke')
            with page.expect_response(lambda response: response.url.endswith('/api/chats') and
                                      response.request.method == 'POST') as new_project_chat:
                projects.get_by_role('button', name='Start project chat').click()
            assert new_project_chat.value.ok, new_project_chat.value.text()
            created_chat = new_project_chat.value.json()
            assert created_chat['model'] == 'mock::smoke-test'
            assert created_chat['project_id'] == snapshot['project']['id']
            assert created_chat['project_allows_model_tools'] is False
            project_chat = created_chat['id']
            expect(page.locator('#chatProviderNotice')).to_contain_text('Model tools disabled by project')
            expect(page.locator('#chatProviderNotice')).to_contain_text('Includes project memory')
            page.evaluate('''async (id) => {
                const {apiPut} = await import('/js/shared/http.js');
                await apiPut('/projects/' + id, {
                    name: 'Browser project', instructions: 'Use browser project terminology.',
                    memory: 'Editorial memory fixture updated',
                });
            }''', snapshot['project']['id'])
            files_chat.fill('Keep this draft when project settings change')
            with page.expect_response('**/api/chat/stream') as stale_project:
                page.locator('#sendBtn').click()
            assert stale_project.value.status == 409
            expect(files_chat).to_have_value('Keep this draft when project settings change')
            page.get_by_role('button', name='Load latest conversation').click()
            expect(files_chat).to_have_value('Keep this draft when project settings change')
            expect(page.get_by_role('button', name='Load latest conversation')).to_have_count(0)
            _open_composer_more(page)
            page.get_by_role('button', name='Project source', exact=True).click()
            chooser = page.get_by_role('dialog', name='Project source')
            expect(chooser).to_contain_text('up to 2,000 characters')
            expect(chooser.locator('optgroup').first).to_have_attribute('label', 'Preferred priority')
            chooser.get_by_role('combobox', name='Source', exact=True).select_option(
                label='Saved project fixture · Document · Trusted')
            chooser.get_by_role('button', name='Apply source').click()
            expect(page.get_by_role('button', name='Source: Saved project fixture')).to_be_focused()
            files_chat.fill('Use my selected project source in smoke')
            with page.expect_request('**/api/chat/stream') as with_source:
                page.locator('#sendBtn').click()
            assert with_source.value.post_data_json['project_source'] == {
                'project_id': snapshot['project']['id'], 'kind': 'documents', 'id': saved_document,
            }
            assert with_source.value.post_data_json['allow_tools'] is False
            # 30s: first RAG-backed reply can take >5s to first token
            # under load (embedding/retrieval warm-up, P7-19).
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Use my selected project source in smoke', timeout=30000)
            # P51-FIX: sending closed the More menu; reopen it.
            _open_composer_more(page)
            expect(page.get_by_role('button', name='Project source', exact=True)).to_be_visible()
            files_chat.fill('Follow up without a project source in smoke')
            with page.expect_request('**/api/chat/stream') as without_source:
                page.locator('#sendBtn').click()
            assert 'project_source' not in without_source.value.post_data_json
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Follow up without a project source in smoke', timeout=30000)
            saved_chat = page.evaluate('''async (chatId) => {
                const {apiGet} = await import('/js/shared/http.js');
                return (await apiGet('/chats/' + chatId)).json();
            }''', project_chat)
            assert [message['content'] for message in saved_chat['messages'] if message['role'] == 'user'] == [
                'Use my selected project source in smoke', 'Follow up without a project source in smoke',
            ]
            # The second reply streams into a live typing node and is
            # only swapped for its final msg-assistant node ~600 ms
            # after the stream ends (chat.js finalisation delay). The
            # text assertion above passes as soon as the streamed text
            # appears, so wait for both replies to finalise before
            # picking `.last` — otherwise the save below targets the
            # first reply's id and the artifact is titled with its text.
            expect(page.locator('#messages [data-test-id="msg-assistant"]')).to_have_count(2)
            reply = page.locator('#messages [data-test-id="msg-assistant"]').last
            reply.get_by_role('button', name='More message actions').click()
            with page.expect_response(lambda response: response.url.endswith('/document') and
                                      '/replies/' in response.url and response.request.method == 'POST') as reply_save:
                reply.get_by_role('button', name='Save reply to project').click()
            assert reply_save.value.status == 200, reply_save.value.text()
            reply_document = reply_save.value.json()['id']
            page.evaluate('''async () => {
                const {openToolTab} = await import('/js/features/tabs/tabs.js');
                openToolTab('work.artifacts');
            }''')
            # D-P4-A2-2: Artifacts is a section of the Work tab now, so
            # there is no [data-tool="work.artifacts"] panel — the section
            # renders inside the Work destination body (only the active
            # section mounts, so the Share button is unambiguous here).
            saved_artifacts = page.locator('[id="tabbody-tool-work"]')
            saved_artifacts.get_by_role('button', name=re.compile(r'Share link: .*Follow up without a project source')).click()
            share_artifact = page.get_by_role('dialog', name='Share artifact')
            expect(share_artifact).to_contain_text('for 15 minutes')
            share_artifact.get_by_role('button', name='Create link').click()
            expect(share_artifact.get_by_role('status')).to_have_text('Link created for revision 1.')
            shared_url = share_artifact.get_by_role('textbox', name='Download link').input_value()
            shared_content = page.evaluate('''async ([url, id]) => {
                const {apiGet, apiPut} = await import('/js/shared/http.js');
                const path = '/artifacts/' + id;
                const {content} = await (await apiGet(path)).json();
                await apiPut(path, {content: content + '\\n\\nLater edit.', expected_version: 1});
                const response = await fetch(url, {credentials: 'omit'});
                return {content, shared: await response.text(), status: response.status};
            }''', [shared_url, reply_document])
            assert shared_content['status'] == 200
            assert shared_content['shared'] == shared_content['content']
            share_artifact.get_by_role('button', name='Close').click()
            # P8 plain labels: the work.artifacts section tab reads
            # "Saved outputs" now (features.js/work.js), not "Artifacts".
            page.locator('[role="tab"][aria-selected="true"]').filter(has_text='Saved outputs').press('Delete')
            print('PASS: Artifact share links serve their pinned revision without an authenticated session', flush=True)
            page.locator('[data-tab-id="tool-knowledge"]').click()
            expect(projects.get_by_role('button', name=re.compile(r'Remove .*Follow up without a project source in smoke'))).to_be_visible()
            projects.get_by_role('button', name='Project source smoke', exact=True).click()
            _open_composer_more(page)
            page.get_by_role('button', name='Project source', exact=True).click()
            chooser = page.get_by_role('dialog', name='Project source')
            choice = chooser.locator('optgroup option').filter(
                has_text='Follow up without a project source in smoke')
            chooser.get_by_role('combobox', name='Source', exact=True).select_option(label=choice.text_content())
            chooser.get_by_role('button', name='Apply source').click()
            files_chat.fill('Reuse a saved project reply in smoke')
            with page.expect_request('**/api/chat/stream') as reused_source:
                page.locator('#sendBtn').click()
            assert reused_source.value.post_data_json['project_source']['id'] == reply_document
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Reuse a saved project reply in smoke', timeout=30000)
            reused_reply = page.locator('#messages [data-test-id="msg-assistant"]').filter(has_text='Reuse a saved project reply in smoke').last
            context_sources = reused_reply.locator('[data-test-id="msg-prompt-sources"]')
            context_sources.locator('summary').press('Enter')
            expect(context_sources).to_contain_text('Project document')
            reused_reply.get_by_role('button', name='More message actions').press('Enter')
            reused_reply.get_by_role('button', name="Inspect this message's evidence").press('Enter')
            inspector = page.locator('#inspectorBody')
            expect(inspector.get_by_role('heading', name='Context supplied to the model (1)')).to_be_visible()
            expect(inspector).to_contain_text('Project document')
            _close_inspector(page)
            desktop_viewport = page.viewport_size
            page.set_viewport_size({'width': 390, 'height': 800})
            _open_composer_more(page)
            page.get_by_role('button', name='Project source', exact=True).click()
            chooser = page.get_by_role('dialog', name='Project source')
            expect(chooser.get_by_role('combobox', name='Source', exact=True)).to_be_visible()
            box = chooser.bounding_box()
            assert box['x'] >= 0 and box['x'] + box['width'] <= 390
            chooser.get_by_role('button', name='Cancel').click()
            page.set_viewport_size(desktop_viewport)
            print('PASS: The project source picker fits a mobile viewport', flush=True)
            _open_composer_more(page)
            page.get_by_role('button', name='Project source', exact=True).click()
            chooser = page.get_by_role('dialog', name='Project source')
            old_choice = chooser.locator('optgroup option').filter(has_text='Follow up without a project source in smoke')
            chooser.get_by_role('combobox', name='Source', exact=True).select_option(label=old_choice.text_content())
            chooser.get_by_role('button', name='Apply source').click()
            page.evaluate('''async ([projectId, docId]) => {
                const {apiPut} = await import('/js/shared/http.js');
                await apiPut('/projects/' + projectId + '/documents/' + docId, {include:false});
            }''', [snapshot['project']['id'], reply_document])
            files_chat.fill('Keep this draft when a project source disappears')
            with page.expect_response('**/api/chat/stream') as stale_source:
                page.locator('#sendBtn').click()
            assert stale_source.value.status == 404
            expect(page.locator('#errorState')).to_contain_text('Select another source')
            expect(files_chat).to_have_value('Keep this draft when a project source disappears')
            page.get_by_role('button', name='Load latest conversation').click()
            # P51-FIX: sending closed the More menu; reopen it.
            _open_composer_more(page)
            expect(page.get_by_role('button', name='Project source', exact=True)).to_be_visible()
            context_sources.locator('summary').press('Enter')
            expect(context_sources).to_contain_text('Project document')
            print('PASS: Project document context appears in its live reply, Inspector and saved conversation', flush=True)
            print('PASS: A removed project source keeps the draft available for reselection', flush=True)
            page.locator('#newChatBtn').click()
            expect(page.get_by_role('button', name='Project source', exact=True)).to_have_count(0)
            print('PASS: Scoped Chat sends a chosen project excerpt for one message', flush=True)
            print('PASS: A saved project reply appears in Projects and can supply context to Chat', flush=True)
            print('PASS: Projects starts a scoped conversation with its default model and model-tool setting', flush=True)
            print('PASS: Project Chat discloses and uses its saved memory; source-text exports preserve it', flush=True)
            print('PASS: Project source priority and trust persist and order the Chat picker', flush=True)
            print('PASS: Changed project settings require reload and keep the unsent Chat draft', flush=True)
            files_chat.fill(file_draft)
            print('PASS: Projects links and searches sources, archives, restores, exports and imports projects', flush=True)
            expect(page.locator('#chatProviderNotice')).to_contain_text('Sends to')
            routing_route = '**/api/routing/evaluate'
            target_model = 'fixture-provider::routing-target'
            page.evaluate('''async (id) => {
                const {getModels, setModels} = await import('/js/core/state.js');
                setModels([...getModels(), {id, name:'Routing fixture', provider:'fixture-provider'}]);
            }''', target_model)
            page.route(routing_route, lambda route: route.fulfill(json={'matched': True, 'model_id': target_model}))
            files_chat.fill('Keep this draft on the selected provider')
            page.route(file_route, lambda route: route.fulfill(json={'file_id': 'b0b2c3d4e5f6', 'size_bytes': 12}))
            try:
                page.locator('#fileInput').set_input_files({
                    'name': 'routing-note.txt', 'mimeType': 'text/plain', 'buffer': b'Routing note',
                })
                expect(page.locator('#fileChips')).to_contain_text('routing-note.txt')
                expect(page.locator('#fileChips')).not_to_contain_text('Uploading')
                _open_composer_more(page)
                page.locator('#tokenCounter').press('Enter')
                delivery = page.get_by_role('dialog', name='Context and cost estimate')
                expect(delivery.get_by_role('heading', name='Where your request goes')).to_be_visible()
                expect(delivery).to_contain_text('receives your message')
                expect(delivery).to_contain_text('Excerpts from attached documents may be included.')
                delivery.get_by_role('button', name='Close estimate').press('Enter')
                confirmations = []
                # REF-9 (D-REF-20): the routing confirm is the styled
                # overlay now — Cancel keeps the draft unsent.
                page.locator('#sendBtn').click()
                expect(overlay).to_be_visible()
                confirmations.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert 'fixture-provider' in confirmations[0]
                assert 'Excerpts from attached documents may be included.' in confirmations[0]
                expect(files_chat).to_have_value('Keep this draft on the selected provider')
                expect(page.locator('#messages [data-test-id="msg-user"]')).to_have_count(0)
                page.unroute(routing_route)
                routing_checks = []
                page.route(routing_route, _route_collector(routing_checks))
                with page.expect_request(routing_route):
                    page.locator('#sendBtn').click()
                page.evaluate('''async (id) => {
                    const {getModels, getSelectedModel} = await import('/js/core/state.js');
                    const {selectModel} = await import('/js/features/models/models.js');
                    const previous = getSelectedModel();
                    window.restoreSelectedProvider = () => selectModel(previous, {silent:true});
                    selectModel(getModels().find(model => model.id === id), {silent:true});
                }''', target_model)
                routing_checks[0].fulfill(json={'matched': True, 'model_id': target_model})
                # REF-9: the old dialog safety net becomes an overlay
                # safety net — a second routing confirm would stall the
                # send, so record and Cancel it if one appears. It must
                # not appear: exactly one routing confirmation happened.
                page.wait_for_timeout(1000)
                if overlay.is_visible():
                    confirmations.append(overlay.inner_text())
                    overlay.get_by_role('button', name='Cancel').click()
                expect(page.get_by_text('Model selection changed. Review your draft and send again.')).to_be_visible()
                assert len(confirmations) == 1
                expect(files_chat).to_have_value('Keep this draft on the selected provider')
                expect(page.locator('#messages [data-test-id="msg-user"]')).to_have_count(0)
                page.evaluate('restoreSelectedProvider()')
                page.get_by_role('button', name='Remove routing-note.txt').click()
                print('PASS: Switching models during routing preserves the original draft and attachments', flush=True)
            finally:
                page.unroute(routing_route)
                page.unroute(file_route)
                page.evaluate('''async (id) => {
                    const {getModels, setModels} = await import('/js/core/state.js');
                    setModels(getModels().filter((model) => model.id !== id));
                }''', target_model)
            files_chat.fill(file_draft)
            print('PASS: Chat previews provider delivery and cross-provider consent describes included documents', flush=True)
            page.keyboard.press('Control+p')
            palette = page.locator('#paletteInput')
            # D-P4-A2-2: 'Files' is a section of the Knowledge tab now, so
            # the palette's switch entry for the open tab is 'Switch to
            # Knowledge' (the 'Open Files' action still reaches the section).
            palette.fill('Switch to Knowledge')
            palette.press('Enter')
            expect(page.locator('[data-tab-id="tool-knowledge"]')).to_have_attribute('aria-selected', 'true')
            page.locator('#mainTab').click()
            await_theme = page.evaluate('''async () => {
                const { getSetting, setSetting } = await import('/js/shared/settings_store.js');
                const theme = getSetting('theme');
                setSetting('theme', 'contrast');
                return theme;
            }''')
            expect(page.locator('html')).to_have_attribute('data-high-contrast', '')
            assert page.locator('html').evaluate("(root) => getComputedStyle(root).getPropertyValue('--text-primary').trim()") == '#fff'
            page.evaluate('''async (theme) => {
                const { setSetting } = await import('/js/shared/settings_store.js');
                setSetting('theme', theme);
            }''', await_theme)
            print('PASS: command palette switches to an open tab and high contrast applies its color tokens', flush=True)
            page.keyboard.press('Control+Shift+f')
            palette.fill('browser document search marker')
            expect(page.locator('#paletteList').get_by_role('option').first).to_contain_text('Saved project fixture')
            palette.press('Enter')
            project_document_tab = page.locator('[role="tab"][aria-selected="true"]').filter(has_text='Documents')
            expect(project_document_tab).to_be_visible()
            project_document_tab.press('Delete')
            page.locator('#mainTab').click()
            expect(files_chat).to_have_value(file_draft)
            print('PASS: global content search opens saved documents and leaves the Chat draft intact', flush=True)
            # D-SB-13: the footer Settings button is gone — Settings
            # opens from the palette ("Open Settings").
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Settings')
            page.locator('#paletteInput').press('Enter')
            page.locator('[data-cat="appearance"]').click()
            # P51B84-SETTINGS: appearance lives in Design your Sangam —
            # accent swatches + segmented buttons, no duplicate rows.
            page.get_by_role('button', name='Blue accent preset').click()
            page.get_by_role('button', name='Text Font: Serif').click()
            font_size = page.get_by_role('slider', name='Text size', exact=True)
            font_size.fill('18')
            font_size.press('Tab')
            page.get_by_role('button', name='Text Code colours: Light').click()
            page.get_by_role('button', name='Motion & comfort Reduce motion: Calm').click()
            expect(page.locator('html')).to_have_attribute('data-accent', 'blue')
            expect(page.locator('body')).to_have_css('font-size', '18px')
            expect(page.locator('body')).to_have_attribute('data-reduce-motion', '')
            expect(page.locator('#hljs-theme')).to_have_attribute('href', re.compile(r'/github\.min\.css$'))
            assert 'Georgia' in page.locator('body').evaluate('(body) => getComputedStyle(body).fontFamily')
            page.evaluate('''async () => {
                const {resetSetting} = await import('/js/shared/settings_store.js');
                for (const key of ['accentColor', 'fontFamily', 'fontSize', 'codeTheme', 'reduceMotion']) resetSetting(key);
            }''')
            settings = page.locator('#tabbody-tool-settings')
            settings_search = settings.get_by_role('searchbox', name='Search settings')
            connector_url = '**/api/connectors'
            page.route(connector_url, lambda route: route.fulfill(json={'connectors': [
                {'name': 'fixture-calendar', 'label': 'Example Calendar', 'configured': False, 'connected': False},
            ]}))
            settings_search.fill('font zzznope')  # P7-11b: Georgia now legitimately matches the custom-font field
            expect(settings.get_by_text('No settings match', exact=False)).to_be_visible()
            settings_search.fill('font serif')
            expect(settings.get_by_role('button', name='Font family', exact=True)).to_be_visible()
            provider_catalog_url = '**/api/settings/providers'
            pending_catalog = []
            page.route(provider_catalog_url, _route_collector(pending_catalog))
            try:
                settings_search.fill('Gemini credential')
                direct_key = settings.get_by_role('button', name='Gemini API key', exact=True)
                with page.expect_request(provider_catalog_url):
                    direct_key.press('Enter')
                expect(settings.get_by_role('region', name='Provider API keys', exact=True)).to_be_focused()
                settings_search.fill('gateway server address')
                settings.get_by_role('button', name='Smart gateway server address', exact=True).press('Enter')
                endpoint = settings.get_by_label('Smart gateway server address (needed)', exact=True)
                expect(endpoint).to_be_focused()
                # FIN-6 (D-FIN-6-5): continue EVERY held catalog request,
                # not just the first — one navigation can issue two (two
                # section renders 45 ms apart), and the live section can
                # be waiting on the second while the first is orphaned;
                # leaving it held strands the section on "Loading…".
                for held_catalog in pending_catalog:
                    held_catalog.continue_()
                expect(endpoint).to_be_focused()
            finally:
                page.unroute(provider_catalog_url)
            settings_search.fill('Gemini credential')
            direct_key.press('Enter')
            expect(settings.get_by_label('Gemini API key', exact=True)).to_be_focused()
            settings_search.fill('enable analytics')
            settings.get_by_role('button', name='Analytics feature', exact=True).press('Enter')
            # D-POL-16 (R-31): Features rows are switch checkboxes now, not
            # On/Off buttons — same control, role checkbox + aria-checked.
            analytics_control = settings.get_by_role('checkbox', name='Analytics', exact=True)
            expect(analytics_control).to_be_focused()
            # Native checkbox: the off state is the checked property,
            # not an aria-checked attribute (the old button used aria-pressed).
            expect(analytics_control).not_to_be_checked()
            settings_search.fill('example calendar')
            settings.get_by_role('button', name='Example Calendar', exact=True).press('Enter')
            calendar = settings.get_by_role('group', name='Example Calendar', exact=True)
            expect(calendar).to_be_focused()
            expect(calendar).to_contain_text('Needs client credentials')
            page.unroute(connector_url)
            settings_search.fill('focus preset')
            settings.get_by_role('button', name='Focus preset', exact=True).press('Enter')
            expect(settings.get_by_role('button', name='Apply Focus preset')).to_be_focused()
            expect(settings.get_by_text('Last applied', exact=True)).to_have_count(0)
            settings_search.fill('studio preset')
            settings.get_by_role('button', name='Studio preset', exact=True).press('Enter')
            apply_studio = settings.get_by_role('button', name='Apply Studio preset')
            expect(apply_studio).to_be_focused()
            studio_voice = '**/api/features/voice'
            preset_requests = []
            preset_warnings = []
            page.route(studio_voice, _route_collector(preset_requests))
            try:
                with page.expect_request(studio_voice):
                    apply_studio.press('Enter')
                expect(apply_studio).to_be_disabled()

                # REF-9 (D-REF-20): workspace closes confirm through
                # the styled overlay — Cancel keeps the tab open.
                page.locator('.tab-active .tab-close').press('Enter')
                expect(overlay).to_be_visible()
                preset_warnings.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert preset_warnings and 'leave submitted server requests running' in preset_warnings[0].lower(), preset_warnings
                preset_requests[0].fulfill(status=503, json={'detail': 'Fixture voice unavailable'})
                expect(settings.locator('[data-preset-status]')).to_have_text(
                    'Could not apply Studio. Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
                expect(apply_studio).to_be_enabled()
                expect(settings.get_by_text('Last applied', exact=True)).to_have_count(0)
            finally:
                page.unroute(studio_voice)
            print('PASS: Settings protects a submitted preset and exposes its failure without changing the selection', flush=True)
            print('PASS: Settings search focuses actual custom controls and ignores a late section response', flush=True)
            settings_search.fill('Models for this computer')
            settings.get_by_role('button', name='Models for this computer', exact=True).press('Enter')
            fit = settings.get_by_role('region', name='Models for this computer', exact=True)
            expect(fit.locator('[data-fit-hardware]')).to_contain_text('Hardware:', timeout=15000)
            fit.get_by_role('combobox', name='Use case').select_option('code')
            with page.expect_request('**/api/models/recommend') as recommendation:
                fit.get_by_role('button', name='Recommend models').press('Enter')
            assert recommendation.value.post_data_json == {'use_case': 'code', 'max_context': 8192}
            expect(fit.locator('.fit-row').first).to_be_visible(timeout=15000)
            print('PASS: Model Fit reads real hardware and ranks local models through Settings', flush=True)
            settings_search.fill('Writing cleanup')
            settings.get_by_role('button', name='Writing cleanup', exact=True).press('Enter')
            cleanup = settings.get_by_role('region', name='Writing cleanup', exact=True)
            writing_draft = cleanup.get_by_role('textbox', name='Text to preview')
            writing_draft.fill('Delve into the rich tapestry of this crucial landscape.')
            cleanup.get_by_role('combobox', name='Preview mode').select_option('detect')
            cleanup.get_by_role('button', name='Preview cleanup').press('Enter')
            expect(cleanup.locator('[data-qp-out]')).to_contain_text('delve-into')
            cleanup.get_by_role('combobox', name='Preview mode').select_option('edit')
            cleanup.get_by_role('button', name='Preview cleanup').press('Enter')
            expect(cleanup.locator('[data-qp-out]')).to_contain_text('Suggested changes')
            writing_draft.fill('')
            print('PASS: Settings writing preview detects patterns and shows edits through the local API', flush=True)
            settings_search.fill('Gemini credential')
            provider_result = settings.get_by_role('button', name='Gemini API key', exact=True)
            expect(provider_result).to_be_visible()
            with page.expect_request('**/api/settings/providers'):
                provider_result.press('Enter')
            provider_section = settings.get_by_role('region', name='Provider API keys', exact=True)
            expect(provider_section).to_be_focused()
            expect(provider_section.get_by_role('heading', name='Provider API keys')).to_be_in_viewport()
            expect(settings.locator('[data-cat="models"]')).to_have_attribute('aria-current', 'page')
            settings_tab = page.locator('[data-tab-id="tool-settings"]')
            gemini_key = provider_section.get_by_label('Gemini API key', exact=True)
            groq_key = provider_section.get_by_label('Groq API key', exact=True)
            gemini_key.fill('synthetic-initial-gemini-draft')
            groq_key.fill('synthetic-unsaved-groq-draft')
            expect(settings_tab).to_have_attribute('data-unsaved-workspace', '')
            settings_search.fill('LAN device QR')
            settings.get_by_role('button', name='Devices & LAN access', exact=True).press('Enter')
            expect(settings.get_by_role('region', name='Devices & LAN access', exact=True)).to_be_focused()
            settings_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(settings_tab).to_be_visible()
            settings_search.fill('Gemini credential')
            settings.get_by_role('button', name='Gemini API key', exact=True).press('Enter')
            expect(gemini_key).to_have_value('synthetic-initial-gemini-draft')
            expect(groq_key).to_have_value('synthetic-unsaved-groq-draft')
            pending_provider_key = []
            provider_key_url = '**/api/settings/providers/gemini/key'
            page.route(provider_key_url, _route_collector(pending_provider_key))
            with page.expect_request(provider_key_url):
                provider_section.locator('[data-provider="gemini"].provider-status-row').get_by_role('button', name='Save the Gemini key').click()
            expect(provider_section.locator('[data-workspace-pending-action]')).to_have_count(1)
            provider_warnings = []

            settings_tab.press('Delete')
            expect(overlay).to_be_visible()
            provider_warnings.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()
            assert 'submitted server requests running' in provider_warnings[0]
            gemini_key.fill('synthetic-newer-gemini-draft')
            pending_provider_key[0].fulfill(json={'ok': True})
            page.unroute(provider_key_url)
            expect(gemini_key).to_have_value('synthetic-newer-gemini-draft')
            expect(groq_key).to_have_value('synthetic-unsaved-groq-draft')
            expect(provider_section.locator('[data-provider="gemini"].provider-status-row').get_by_role('button', name='Save the Gemini key')).to_be_enabled()
            expect(provider_section.locator('[data-workspace-pending-action]')).to_have_count(0)
            assert not page.evaluate('''() => [localStorage, sessionStorage].some(store =>
                Object.values(store).some(value => value.includes('synthetic-newer-gemini-draft')))''')
            gemini_key.clear()
            groq_key.clear()
            expect(settings_tab).not_to_have_attribute('data-unsaved-workspace', '')
            print('PASS: Settings keeps provider drafts through search, canceled close and a delayed save', flush=True)
            settings_search.fill('no matching setting fixture')
            expect(settings.locator('#spSearchStatus')).to_contain_text('0 matches')
            settings_search.press('Escape')
            expect(settings_search).to_have_value('')
            expect(settings_search).to_be_focused()
            settings.locator('[data-cat="general"]').press('Enter')
            expect(settings.locator('[data-cat="general"]')).to_be_focused()
            print('PASS: Settings search reaches typed controls and custom sections and keeps keyboard focus', flush=True)
            settings_search.fill('Connection check')
            settings.get_by_role('button', name='Connection check', exact=True).press('Enter')
            review_diagnostics = settings.get_by_role('button', name='Review diagnostics')
            expect(review_diagnostics).to_be_enabled(timeout=15000)
            review_diagnostics.press('Enter')
            diagnostic = page.get_by_role('dialog', name='Diagnostics preview')
            report = json.loads(diagnostic.locator('pre').text_content())
            assert report['app'] == 'Sangam' and report['checks']
            assert all(set(check) == {'name', 'status'} for check in report['checks'])
            page.keyboard.press('Escape')
            expect(review_diagnostics).to_be_focused()
            print('PASS: Settings opens a redacted diagnostics preview from live connection checks', flush=True)
            settings.get_by_role('button', name='Privacy & Data').click()
            privacy = settings.get_by_role('region', name='Data overview')
            expect(privacy.locator('[data-privacy-memories]')).to_contain_text('saved memories on this installation')
            expect(privacy.locator('[data-privacy-current]')).to_contain_text('active projects')
            expect(privacy.locator('[data-privacy-archived]')).to_contain_text('archived projects')
            expect(privacy.get_by_role('checkbox', name='Recover Chat drafts on reload')).to_be_enabled()
            # FIN-6 (D-FIN-6-2): REF-4 (M-P34) moved the workspace-memory
            # and draft-recovery toggles here from the "+" picker — prove
            # the three checkboxes actually drive the setters (the smoke
            # flow elsewhere drives the setters directly). Each toggle is
            # switched on and back off, so the rest of the run starts from
            # Chat recovery on by default, the others off on a fresh login;\n            # this block leaves all three off for the rest of the run.
            storage_note = privacy.locator('[data-privacy-storage]')
            memory_setting = privacy.get_by_role('checkbox', name='Remember open workspaces')
            expect(memory_setting).to_be_enabled()
            expect(memory_setting).not_to_be_checked()
            memory_setting.check()
            expect(memory_setting).to_be_checked()
            assert _workspace_memory_enabled(page) is True
            expect(storage_note).to_have_text('Workspace memory preference updated.')
            memory_setting.uncheck()
            expect(memory_setting).not_to_be_checked()
            assert _workspace_memory_enabled(page) is False
            chat_recovery_setting = privacy.get_by_role('checkbox', name='Recover Chat drafts on reload')
            expect(chat_recovery_setting).to_be_checked()
            assert _chat_draft_recovery_enabled(page) is True
            chat_recovery_setting.uncheck()
            expect(chat_recovery_setting).not_to_be_checked()
            assert _chat_draft_recovery_enabled(page) is False
            expect(storage_note).to_have_text('Draft recovery preference updated.')
            chat_recovery_setting.check()
            expect(chat_recovery_setting).to_be_checked()
            assert _chat_draft_recovery_enabled(page) is True
            chat_recovery_setting.uncheck()
            expect(chat_recovery_setting).not_to_be_checked()
            assert _chat_draft_recovery_enabled(page) is False
            document_recovery_setting = privacy.get_by_role('checkbox', name='Recover Documents drafts on reload')
            expect(document_recovery_setting).to_be_checked()  # RAF-D default-on
            assert _document_draft_recovery_enabled(page) is True
            document_recovery_setting.uncheck()
            expect(document_recovery_setting).not_to_be_checked()
            assert _document_draft_recovery_enabled(page) is False
            expect(storage_note).to_have_text('Draft recovery preference updated.')
            document_recovery_setting.check()
            expect(document_recovery_setting).to_be_checked()
            assert _document_draft_recovery_enabled(page) is True
            # D-P4-A3-2 (F-P2-07): the new-chat memory default lives in
            # Knowledge & Memory now, not Privacy & Data.
            settings.get_by_role('button', name='Knowledge & Memory').click()
            new_chat_memory_default = settings.get_by_role('checkbox', name='Use saved memory in new chats')
            expect(new_chat_memory_default).to_be_checked()
            with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                      and response.request.method == 'PUT') as updated_default:
                new_chat_memory_default.press('Space')
            assert updated_default.value.ok
            assert page.evaluate('''async () => {
                const {apiPost, apiDelete} = await import('/js/shared/http.js');
                const chat = await (await apiPost('/chats', {model: 'mock::smoke-test'})).json();
                try { return chat.use_saved_memory === false; }
                finally { await apiDelete(`/chats/${chat.id}`); }
            }''')
            with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                      and response.request.method == 'PUT') as restored_default:
                new_chat_memory_default.press('Space')
            assert restored_default.value.ok
            settings.get_by_role('button', name='Privacy & Data').click()
            privacy.get_by_text('Review archived conversations', exact=True).click()
            expect(privacy.get_by_text('No archived conversations are due for review.')).to_be_visible()
            privacy.get_by_role('button', name='Manage services').press('Enter')
            expect(settings.get_by_role('region', name='Connected services')).to_be_focused()
            print('PASS: Privacy & Data reads real summaries and opens service controls by keyboard', flush=True)
            page.evaluate("""async () => {
                const {apiPost} = await import('/js/shared/http.js');
                const res = await apiPost('/features/analytics', {enabled: true});
                // OPT-10 (D-OPT8-4 follow-up): the OPT-8 shared getFeatures()
                // cache is only seeded by the UI toggle path (sections.js) —
                // a direct API enable leaves the cached map stale (analytics
                // off), so the Usage section keeps its off-state text until
                // a reload. Seed it from the toggle response, exactly as the
                // UI toggle does, so the section re-renders enabled below.
                const { updateFeaturesCache } = await import('/js/shared/features.js');
                updateFeaturesCache((await res.json()).features);
            }""")
            try:
                usage = page.evaluate('''async () => {
                    const {apiFetch, apiPut, apiPost} = await import('/js/shared/http.js');
                    const {settings} = await (await apiFetch('/user/settings')).json();
                    const send = async (content) => (await apiPost('/chat/stream', {
                        model: 'mock::smoke-test', messages: [{role: 'user', content}],
                    })).text();
                    const summary = async () => (await (await apiFetch('/analytics/summary')).json()).summary;
                    try {
                        await apiPut('/user/settings', {settings: {...settings, analyticsOptIn: false}});
                        if (!(await send('Analytics opt-out fixture')).includes('Smoke test reply')) return null;
                        const optedOut = await summary();
                        await apiPut('/user/settings', {settings: {...settings, analyticsOptIn: true}});
                        if (!(await send('Analytics opt-in fixture')).includes('Smoke test reply')) return null;
                        await apiPost('/analytics/chat-stream', {
                            missing_events: 2, render_updates: 4, slow_render_updates: 1,
                            frame_samples: 3, delayed_frames: 1,
                        });
                        return {optedOut, optedIn: await summary()};
                    } finally {
                        await apiPut('/user/settings', {settings});
                    }
                }''')
                assert usage['optedOut']['messages'] == 0
                assert usage['optedIn']['messages'] == 1
                assert usage['optedIn']['duration_samples'] == 1
                assert usage['optedIn']['first_text_samples'] == 1
                assert 0 <= usage['optedIn']['average_first_text_ms'] <= usage['optedIn']['average_duration_ms']
                assert usage['optedIn']['tokens'] is None
                settings_search.fill('usage date range')
                settings.get_by_role('button', name='Usage date range').press('Enter')
                usage_panel = settings.get_by_role('region', name='Usage', exact=True)
                usage_range = usage_panel.get_by_role('combobox', name='Usage date range')
                expect(usage_range).to_be_focused()
                # P3-26 added a second table whose caption starts with
                # the same words ("Chat usage by provider and model"),
                # so the name must match exactly — otherwise both
                # tables' "mock" rowheaders match and the assertion
                # below never resolves to one visible node.
                providers = usage_panel.get_by_role(
                    'table', name='Chat usage by provider', exact=True)
                expect(providers.get_by_role('rowheader', name='mock')).to_be_visible()
                expect(providers.get_by_role('cell', name='Unavailable')).to_have_count(2)
                expect(providers.get_by_role('cell', name=re.compile(r'\d+ ms'))).to_have_count(2)
                gaps = usage_panel.locator('dt').filter(has_text='Missing events observed')
                slow_updates = usage_panel.locator('dt').filter(has_text='Updates taking at least 16 ms')
                delayed_frames = usage_panel.locator('dt').filter(has_text='Next-frame waits taking at least 33 ms')
                expect(gaps.locator('..').locator('dd')).to_have_text('2')
                expect(slow_updates.locator('..').locator('dd')).to_have_text('1')
                expect(delayed_frames.locator('..').locator('dd')).to_have_text('1')
                usage_range.select_option('7')
                expect(usage_panel.get_by_text('events in 7 days')).to_be_visible()
                print('PASS: Usage shows opted-in provider timing, stream gaps and slow reply updates', flush=True)
            finally:
                page.evaluate("""async () => {
                    const {apiPost} = await import('/js/shared/http.js');
                    const res = await apiPost('/features/analytics', {enabled: false});
                    // OPT-10: seed the OPT-8 shared features cache from the
                    // toggle response (as the UI toggle does) — a bare API
                    // disable leaves the cache stale and later
                    // initAnalytics() calls read the old value.
                    const { updateFeaturesCache } = await import('/js/shared/features.js');
                    updateFeaturesCache((await res.json()).features);
                }""")
            settings_search.fill('Add routing rule')
            routes_result = settings.get_by_role('button', name='Add routing rule', exact=True)
            routes_result.press('Enter')
            routes_section = settings.get_by_role('region', name='Automatic model choice')
            models_url = '**/api/models'
            page.route(models_url, lambda route: route.fulfill(status=503, json={'detail': 'Fixture unavailable'}))
            try:
                routes_section.locator('#routeAdd').click()
                rule_form = routes_section.locator('[data-route-form]')
                keywords = rule_form.get_by_role('textbox', name='Keywords')
                expect(keywords).to_be_focused()
                keywords.fill('routing-workspace-fixture, , extra-keyword')
                expect(rule_form.get_by_role('status')).to_have_text('Could not load models.')
                expect(rule_form.get_by_role('button', name='Save')).to_be_disabled()
                settings_search.fill('font serif')
                expect(settings.get_by_role('button', name='Font family', exact=True)).to_be_visible()
                expect(settings_tab).to_have_attribute('data-unsaved-workspace', '')
                settings_search.fill('Add routing rule')
                routes_result.press('Enter')
                expect(keywords).to_have_value('routing-workspace-fixture, , extra-keyword')
            finally:
                page.unroute(models_url)
            rule_form.get_by_role('button', name='Reload models').click()
            rule_model = rule_form.get_by_role('combobox', name='Model')
            rule_model.select_option('mock::smoke-test')
            # A server-side blob write since load (provider key save)
            # makes the first PUT conflict (409); the store merges and
            # retries, so wait for the successful save.
            with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                      and response.request.method == 'PUT' and response.ok
                                      and 'routing-workspace-fixture' in (response.request.post_data or '')) as route_saved:
                rule_form.get_by_role('button', name='Save').click()
            assert route_saved.value.ok, (route_saved.value.status, route_saved.value.text())
            expect(routes_section.locator('#routeAdd')).to_be_focused()
            expect(settings_tab).not_to_have_attribute('data-unsaved-workspace', '')
            expect(routes_section.locator('#routeList')).to_contain_text('routing-workspace-fixture, extra-keyword')
            assert page.evaluate('''async () => {
                const {apiPost} = await import('/js/shared/http.js');
                const rule = await (await apiPost('/routing/evaluate', {message:'Try extra-keyword here'})).json();
                return rule.matched && rule.model_id === 'mock::smoke-test';
            }''')
            page.route(models_url, lambda route: route.fulfill(json=[
                {'id': 'mock::smoke-test', 'name': 'Smoke model'},
                {'id': 'mock::alternate-route', 'name': 'Routing fixture alternative'},
            ]))
            try:
                routes_section.locator('#routeAdd').click()
                rule_form.get_by_role('textbox', name='Keywords').fill('routing-workspace-fixture, alternative')
                rule_form.get_by_role('combobox', name='Model').select_option('mock::alternate-route')
                rule_form.get_by_role('button', name='Save').click()
            finally:
                page.unroute(models_url)
            route_rows = routes_section.locator('#routeList').get_by_role('listitem')
            route_rows.nth(1).get_by_role('button', name='Move rule earlier').press('Enter')
            expect(route_rows.first.get_by_role('button', name='Edit rule')).to_be_focused()
            expect(settings.locator('#spSaveStatus')).to_have_text('Settings saved.')

            def route_for(message):
                return page.evaluate('''async (message) => {
                    const {apiPost} = await import('/js/shared/http.js');
                    return (await (await apiPost('/routing/evaluate', {message})).json()).model_id;
                }''', message)

            assert route_for('routing-workspace-fixture') == 'mock::alternate-route'
            route_rows.first.get_by_role('button', name='Edit rule').press('Enter')
            expect(rule_form.get_by_role('option', name='alternate route (Mock, not connected now) (saved, unavailable)')).to_have_count(1)
            rule_form.get_by_role('textbox', name='Keywords').fill('alternative')
            rule_form.get_by_role('button', name='Save').press('Enter')
            expect(settings.locator('#spSaveStatus')).to_have_text('Settings saved.')
            assert route_for('routing-workspace-fixture') == 'mock::smoke-test'
            assert route_for('alternative') == 'mock::alternate-route'
            for _ in range(2):
                routes_section.locator('#routeList').get_by_role('button', name='Delete rule').first.click()
                # RZ-C: rule delete asks first, like combo/alias.
                rule_overlay = page.locator('[data-test-id="confirm-overlay"]')
                expect(rule_overlay).to_contain_text('Delete routing rule')
                rule_overlay.get_by_role('button', name='Delete rule', exact=True).click()
            print('PASS: Keyboard routing priority and edits reach the authenticated evaluator with the saved model', flush=True)
            routes_section.locator('#comboAdd').click()
            combo = routes_section.locator('[data-combo-form]')
            combo.get_by_role('textbox', name='Combo name').fill('Routing fixture combo')
            combo.get_by_role('combobox', name='Model step 1').select_option('mock::smoke-test')
            combo.get_by_role('button', name='Add step').click()
            expect(combo.get_by_role('combobox', name='Model step 2')).to_be_focused()
            combo.get_by_role('combobox', name='Model step 2').select_option('mock::smoke-test')
            combo.get_by_role('button', name='Save').click()
            expect(routes_section.locator('#comboList')).to_contain_text('Mock (smoke test) → Mock (smoke test)')
            routes_section.locator('#comboList').get_by_role('button', name='Delete combo').click()
            combo_overlay = page.locator('[data-test-id="confirm-overlay"]')
            expect(combo_overlay).to_contain_text('Routing fixture combo')
            combo_overlay.get_by_role('button', name='Delete combo', exact=True).click()
            expect(routes_section.locator('#comboList')).not_to_contain_text('Routing fixture combo')
            print('PASS: Routing preserves a draft through catalog failure and search, then saves real catalog models', flush=True)
            save_state = settings.locator('#spSaveStatus')
            expect(save_state).to_have_text('Settings saved.')
            settings_search.fill('font family')
            settings.get_by_role('button', name='Font family', exact=True).click()
            font_buttons = {value: settings.get_by_role(
                'button', name=f'Text Font: {label}')
                for value, label in [('default', 'Sangam'),
                                     ('system', 'System'),
                                     ('serif', 'Serif')]}
            font_before = settings.locator(
                '[data-design-key="fontFamily"][aria-pressed="true"]'
            ).get_attribute('data-design-value')
            put_url = '**/api/user/settings'
            pending_settings = []

            def hold_settings(route):
                if route.request.method == 'PUT':
                    pending_settings.append(route)
                    if len(pending_settings) == 2:
                        route.fulfill(status=422, json={'detail': 'Fixture write rejected'})
                else:
                    route.continue_()

            page.route(put_url, hold_settings)
            try:
                with page.expect_request(lambda request: request.url.endswith('/api/user/settings')
                                         and request.method == 'PUT'):
                    font_buttons['serif'].click()
                font_buttons['system'].click()
                with page.expect_response('**/api/version'):
                    page.evaluate('''async () => {
                        const {apiFetch} = await import('/js/shared/http.js');
                        await new Promise(resolve => setTimeout(resolve, 850));
                        await apiFetch('/version');
                    }''')
                assert len(pending_settings) == 1
                with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                          and response.status == 422) as latest_settings:
                    pending_settings[0].continue_()
                expect(save_state).to_contain_text('The server could not save your changes.')
                assert len(pending_settings) == 2
                assert latest_settings.value.request.post_data_json['settings']['fontFamily'] == 'system'
                expect(font_buttons['system']).to_have_attribute('aria-pressed', 'true')
            finally:
                page.unroute(put_url, hold_settings)
            retry_save = settings.get_by_role('button', name='Try saving again')
            with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                      and response.request.method == 'PUT') as retry_result:
                retry_save.press('Enter')
            assert retry_result.value.ok
            expect(save_state).to_have_text('Settings saved.')
            expect(save_state).to_be_focused()
            assert page.evaluate('''async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                const data = await (await apiFetch('/user/settings')).json();
                return data.settings.fontFamily === 'system';
            }''')
            font_buttons[font_before].click()
            expect(save_state).to_have_text('Settings saved.')
            print('PASS: Settings serializes server writes and retries the latest values after a rejection', flush=True)
            page.locator('#mainTab').click()
            print('PASS: Settings applies accent, font family and size, code palette and reduced motion', flush=True)
            # D-SB-12: the rail is gone — Knowledge opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Knowledge')
            page.locator('#paletteInput').press('Enter')
            knowledge = page.locator('#tabbody-tool-knowledge')
            # D-P4-A2-2: 'Open Knowledge' focuses the tab at its last
            # section — the graph toggle lives in the Graph section, so
            # switch to it first (a no-op when it is already active).
            knowledge.locator('[data-knsection="graph"]').click()
            graph = knowledge.locator('#knGraph')
            expect(graph).to_have_attribute('aria-busy', 'false', timeout=30000)
            expect(graph).not_to_contain_text('Could not load graph')
            expect(knowledge.locator('#knStats')).to_contain_text('memories')
            knowledge.locator('#knIncludeCode').check()
            expect(graph).to_have_attribute('aria-busy', 'false', timeout=30000)
            expect(graph).to_contain_text('smoke_symbol')
            # SG-0248: the multi-file fixture project is indexed — a
            # cross-file Python symbol and a JS symbol both appear.
            expect(graph).to_contain_text('compute')
            expect(graph).to_contain_text('formatPrice')
            # REF-6: notebooks live in the Notebooks tab.
            knowledge.locator('[data-knsection="notebooks"]').click()
            knowledge.get_by_role('textbox', name='Notebook name').fill('Smoke notebook')
            knowledge.get_by_role('button', name='Create notebook').click()
            knowledge.get_by_role('textbox', name='Note title').fill('Smoke note')
            knowledge.get_by_role('textbox', name='Note content').fill('Saved in the isolated notebook.')
            knowledge.get_by_role('button', name='Add note').click()
            expect(knowledge.locator('#nbNotes')).to_contain_text('Saved in the isolated notebook.')
            print('PASS: real notebook creation and note save through Knowledge', flush=True)
            knowledge_tab = page.locator('[data-tab-id="tool-knowledge"]')
            knowledge.get_by_text('Advanced: import from a chat', exact=True).click()
            knowledge.get_by_role('textbox', name='Chat id for note').fill(project_chat)
            expect(knowledge_tab).to_have_attribute('data-unsaved-note', '')
            notebook_import = '**/api/notebooks/*/notes/from-chat'
            pending_notebook_imports = []
            page.route(notebook_import, _route_collector(pending_notebook_imports))
            with page.expect_request(notebook_import):
                knowledge.get_by_role('button', name='Save chat message as note').click()
            import_warnings = []

            # REF-9 (D-REF-20): workspace closes confirm through the
            # styled overlay — Cancel keeps the tab open.
            knowledge_tab.press('Delete')
            expect(overlay).to_be_visible()
            import_warnings.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()
            assert 'submitted server requests running' in import_warnings[0]
            expect(knowledge.get_by_role('textbox', name='Chat id for note')).to_have_value(project_chat)
            with page.expect_response(notebook_import) as imported_note:
                pending_notebook_imports[0].continue_()
            assert imported_note.value.ok, imported_note.value.text()
            page.unroute(notebook_import)
            expect(knowledge_tab).not_to_have_attribute('data-unsaved-note', '')
            expect(knowledge).not_to_have_attribute('data-workspace-pending-action', '')
            print('PASS: Knowledge warns before closing during a real notebook chat import', flush=True)
            # REF-6: Learn lives in the Learn tab.
            knowledge.locator('[data-knsection="learn"]').click()
            study = knowledge.locator('.learn-tab')
            study_topic = study.get_by_role('textbox', name='Topic')
            study_topic.fill('Explain the isolated fixture lesson')
            expect(knowledge_tab).to_have_attribute('data-unsaved-workspace', '')
            lesson_route = '**/api/learn/lesson'
            pending_lessons = []
            page.route(lesson_route, _route_collector(pending_lessons))
            try:
                with page.expect_request(lesson_route):
                    study_topic.press('Enter')
                expect(study).to_have_attribute('data-workspace-pending-action', '')
                study_topic.fill('Keep a newer Study topic')
                warnings = []

                knowledge_tab.press('Delete')
                expect(overlay).to_be_visible()
                warnings.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert 'unsaved workspace changes' in warnings[0]
                assert 'submitted server requests running' in warnings[0]
                with page.expect_response(lesson_route) as lesson_response:
                    pending_lessons[0].continue_()
                assert lesson_response.value.ok, lesson_response.value.text()
                expect(study.locator('#learnLesson')).to_contain_text('isolated fixture lesson')
                expect(study_topic).to_have_value('Keep a newer Study topic')
                expect(study).not_to_have_attribute('data-workspace-pending-action', '')
                expect(knowledge_tab).to_have_attribute('data-unsaved-workspace', '')
                study_topic.fill('')
                expect(knowledge_tab).not_to_have_attribute('data-unsaved-workspace', '')
            finally:
                page.unroute(lesson_route)
            print('PASS: Canceling Knowledge close preserves an unfinished Study topic and lets its real lesson finish', flush=True)
            page.locator('#mainTab').click()
            expect(page.locator('#messageInput')).to_have_value('Preserve this unsent draft')
            page.locator('[data-tab-id="tool-knowledge"]').click()
            expect(knowledge.locator('#knIncludeCode')).to_be_checked()
            knowledge_search = knowledge.get_by_role('searchbox', name='Search knowledge (memories, documents, chats)')
            knowledge_search.fill('Follow up without a project source in smoke')
            knowledge_search.press('Enter')
            # G2: the result button also carries the matched snippet.
            knowledge_hit = knowledge.get_by_role('region', name='Knowledge search results').get_by_role(
                'button', name='Project source smoke',
            )
            expect(knowledge_hit).to_have_attribute('data-id', project_chat)
            knowledge_search.press('Tab')
            expect(knowledge_hit).to_be_focused()
            knowledge_hit.press('Escape')
            expect(knowledge_search).to_be_focused()
            page.locator('.tab-active .tab-close').click()
            print('PASS: real Knowledge graph loads with code inclusion and preserves workspace state', flush=True)
            print('PASS: Knowledge searches real conversation text and makes its result reachable by keyboard', flush=True)
            page.evaluate('''async () => {
                const {getModels, setModels, getProviders, setProviders} = await import('/js/core/state.js');
                const base = getModels().find(model => model.id === 'mock::smoke-test');
                setProviders([...getProviders(), {id:'fixture', label:'Fixture provider', state:'online'}]);
                setModels([...getModels(), {...base, id:'mock::capability-fixture', name:'Capability fixture', provider:'fixture',
                    context_window:4096, input_price_per_token_usd:0.00001, output_price_per_token_usd:0.00002,
                    capabilities:{reasoning:true, reasoning_efforts:['high'], vision:true, tools:true, temperature_adjustable:false}}]);
            }''')
            page.locator('#modelSelectorBtn').click()
            fixture_option = page.locator('.model-option').filter(has_text='Capability fixture')
            # P39-CHATFIX: plain one-line rows; capabilities one step
            # deeper in aria-label/title, and a linked key is never
            # claimed as 'Connected'.
            assert 'can: reasoning, vision, tool calling' in (
                fixture_option.get_attribute('aria-label') or '').lower()
            expect(fixture_option).not_to_contain_text('Reasoning · Vision')
            expect(page.locator('.model-group-label').filter(has_text='Fixture provider')).to_contain_text('Key linked')
            # OPT-10: OPT-7 (D-OPT7-4) labels the mock 'Local test model'
            # instead of 'Status unavailable' — it is a built-in local test
            # provider, never a live one, even when /providers omits it.
            expect(page.locator('.model-group-label').filter(has_text='Mock')).to_contain_text('Local test model')
            fixture_option.click()
            expect(page.locator('#tokenCounter')).to_contain_text('context')
            expect(page.locator('#tokenCounter')).to_contain_text('est. input')
            tune_button = page.locator('#tuneBtn')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            tune_button.press('Enter')
            tune_effort = page.locator('#tuneEffort')
            expect(tune_effort).to_have_value('none')
            expect(tune_effort).to_be_focused()
            tune_effort.press('Escape')
            expect(tune_button).to_be_focused()
            tools_button = page.locator('#toolsBtn')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            tools_button.press('Enter')
            search_toggle = page.locator('#toolsPopover').get_by_role('checkbox', name='Web search', exact=True)
            expect(search_toggle).to_be_focused()
            search_toggle.press('Escape')
            expect(tools_button).to_be_focused()
            mode_button = page.locator('#modeBtn')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            mode_button.press('Enter')
            expect(page.locator('#modePopover [data-mode="chat"]')).to_be_focused()
            page.locator('#modePopover [data-mode="think"]').click()
            expect(mode_button).to_be_focused()
            expect(page.locator('#modeBtn')).to_contain_text('Think')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#tuneBtn').click()
            expect(page.locator('#tuneEffort')).to_be_visible()
            expect(page.locator('#tuneEffort')).to_have_value('high')
            expect(page.locator('#tuneEffort option')).to_have_text(['Auto', 'High'])
            expect(page.locator('#tunePopover').get_by_text('Provider default', exact=True)).to_be_visible()
            expect(page.locator('#tuneTemp')).to_be_hidden()
            cap = page.locator('#tuneTokens')
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const reference = getSelectedModel();
                window.restoreCapabilityFixture = () => selectModel(reference, {silent:true});
                selectModel({...reference, provider:'openrouter', capabilities:{reasoning:true}}, {silent:true});
            }''')
            expect(page.locator('#tunePopover').get_by_text('Temperature support is unavailable in the catalog.')).to_be_visible()
            expect(page.locator('#tunePopover').get_by_text('Reply limit support is unavailable in the catalog.')).to_be_visible()
            expect(cap).to_be_hidden()
            expect(tune_effort).to_be_hidden()
            page.evaluate('restoreCapabilityFixture()')
            expect(cap).to_be_visible()
            expect(tune_effort).to_have_value('high')
            print('PASS: Pinned Chat uses provider defaults when OpenRouter capability metadata is missing', flush=True)
            original_cap = cap.input_value()
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                selectModel({...getSelectedModel(), provider:'deepseek', context_window:1048576, capabilities:{
                    reasoning:true, reasoning_efforts:['low','high','max','off'],
                    temperature_adjustable:true, max_tokens_adjustable:true, max_output_tokens:393216,
                    auto_reply_tokens:65536, auto_reply_tokens_by_effort:{off:8192,max:131072},
                    tools:true, chat_tools_requires_reasoning_off:true, sampling_requires_reasoning_off:true,
                    sampling_parameters:['presence_penalty','frequency_penalty'], thinking_top_p_min:0.95,
                }}, {silent:true});
            }''')
            cap.select_option('auto')
            expect(page.locator('#tuneTemp')).to_be_hidden()
            expect(page.locator('#tunePopover [data-sampling="top_p"]')).to_have_attribute('min', '0.95')
            tune_effort.select_option('off')
            expect(page.locator('#tuneTemp')).to_be_visible()
            expect(page.locator('#tunePopover [data-sampling="top_p"]')).to_be_hidden()
            _open_composer_more(page)
            page.locator('#tokenCounter').press('Enter')
            deepseek_budget = page.get_by_role('dialog', name='Context and cost estimate')
            expect(deepseek_budget).to_contain_text('Auto reserves 8,192 tokens')
            deepseek_budget.get_by_role('button', name='Close estimate').click()
            tune_button.click()
            tune_effort.select_option('max')
            _open_composer_more(page)
            page.locator('#tokenCounter').press('Enter')
            expect(deepseek_budget).to_contain_text('Auto reserves 131,072 tokens')
            deepseek_budget.get_by_role('button', name='Close estimate').click()
            page.evaluate('''async () => {
                const {setMode} = await import('/js/features/composer/popovers.js');
                restoreCapabilityFixture();
                await setMode('think');
            }''')
            tune_button.click()
            cap.select_option(original_cap)
            print('PASS: Pinned Chat updates DeepSeek Tune and the context budget together', flush=True)
            cap.select_option('1024')
            budget = page.locator('#tokenCounter')
            expect(budget).to_contain_text('$0.02048 at reply cap')
            budget.press('Enter')
            budget_dialog = page.get_by_role('dialog', name='Context and cost estimate')
            expect(budget_dialog).to_contain_text('reserves room for the model’s reply')
            expect(budget_dialog).to_contain_text('listed USD rates')
            expect(budget_dialog.get_by_role('button', name='Close estimate')).to_be_focused()
            page.keyboard.press('Escape')
            expect(budget).to_be_focused()
            use_separate_budget = '''async (enabled) => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const selected = getSelectedModel();
                selectModel({...selected, capabilities:{...selected.capabilities, separate_output_budget:enabled}}, {silent:true});
            }'''
            page.evaluate(use_separate_budget, True)
            expect(budget).to_contain_text('/ 3,840 context')
            budget.press('Enter')
            expect(budget_dialog).to_contain_text('separate input and reply limits')
            budget_dialog.get_by_role('button', name='Close estimate').press('Enter')
            page.evaluate(use_separate_budget, False)
            expect(budget).to_contain_text('/ 2,816 context')
            set_auto_reply_budget = '''async (tokens) => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const model = getSelectedModel();
                selectModel({...model, capabilities:{...model.capabilities, auto_reply_tokens:tokens}}, {silent:true});
            }'''
            page.evaluate(set_auto_reply_budget, 2048)
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            if not cap.is_visible():
                page.locator('#tuneBtn').click()
            cap.select_option('auto')
            expect(budget).to_contain_text('/ 1,792 context')
            budget.press('Enter')
            expect(budget_dialog).to_contain_text('Auto reserves 2,048 tokens in the context estimate.')
            budget_dialog.get_by_role('button', name='Close estimate').press('Enter')
            page.evaluate(set_auto_reply_budget, None)
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            if not cap.is_visible():
                page.locator('#tuneBtn').click()
            cap.select_option('1024')
            budget_draft = page.locator('#messageInput')
            original_draft = budget_draft.input_value()
            budget_draft.fill('漢' * 4000)
            expect(budget).to_contain_text('~3,000 tokens')
            expect(budget).to_contain_text('Check draft length')
            budget.press('Enter')
            expect(budget_dialog).to_contain_text('This draft may exceed the input budget')
            budget_dialog.get_by_role('button', name='Close estimate').press('Enter')
            budget_draft.fill(original_draft)
            expect(budget).not_to_contain_text('Check draft length')
            desktop_viewport = page.viewport_size
            page.set_viewport_size({'width': 390, 'height': 844})
            # D-POL-2 (R-45): at mobile width the composer controls are one
            # horizontally scrollable row, so the chip need not fit the
            # visible bar — it must sit in the single row (vertically
            # inside the bar) and inside the bar's scrollable content.
            # Phone composer hides the calm token counter (it returns
            # for warning/danger); the controls row must not overflow.
            expect(page.locator('#tokenCounter')).to_be_hidden()
            assert page.locator('.composer-controls').first.evaluate(
                'row => row.scrollWidth <= row.clientWidth + 1')
            print('PASS: Chat exposes keyboard-accessible context and cost estimates and warns about a large draft', flush=True)
            page.set_viewport_size(desktop_viewport)
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#tuneBtn').click()
            cap.select_option('auto')
            expect(page.locator('#tokenCounter')).not_to_contain_text('at reply cap')
            cap.select_option(original_cap)
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const model = getSelectedModel();
                selectModel({...model, capabilities:{...model.capabilities, max_tokens_adjustable:false}});
            }''')
            expect(cap).to_be_hidden()
            expect(page.locator('#tunePopover [data-reply-limit-unavailable]')).to_be_visible()
            expect(page.locator('#tokenCounter')).not_to_contain_text('at reply cap')
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const model = getSelectedModel();
                selectModel({...model, provider:'openrouter', capabilities:{...model.capabilities,
                    sampling_parameters:['top_p', 'top_k', 'presence_penalty']}});
            }''')
            sampling = page.locator('#tunePopover')
            top_p = sampling.get_by_label('Nucleus sampling (top-p)')
            top_p.fill('0.8')
            sampling.get_by_label('Token candidates (top-k)').fill('17')
            sampling.get_by_label('Presence penalty').fill('0')
            expect(sampling.get_by_label('Frequency penalty')).to_be_hidden()
            sampling.get_by_text('Saved presets', exact=True).click()
            sampling.get_by_label('Preset name').fill('Sampling fixture')
            sampling.get_by_role('button', name='Save current').click()
            expect(sampling.locator('.tune-presets').get_by_role('status')).to_have_text('Saved Sampling fixture.')
            top_p.fill('0.3')
            sampling.get_by_role('button', name='Apply').click()
            expect(top_p).to_have_value('0.8')
            sampling.get_by_role('button', name='Remove').click()
            sampling.get_by_role('button', name='Reset to defaults').click()
            expect(top_p).to_have_value('')
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const model = getSelectedModel();
                selectModel({...model, provider:'openai', context_window:1_050_000, capabilities:{...model.capabilities,
                    temperature_adjustable:true, max_tokens_adjustable:true, max_output_tokens:16384,
                    sampling_parameters:['top_p'], sampling_requires_reasoning_off:true,
                    reasoning_off_by_default:false, reasoning_efforts:['medium','high','extra_high','max','off'] }});
            }''')
            effort = sampling.get_by_label('Thinking depth (reasoning effort)')
            expect(effort.locator('option')).to_have_text(['Auto', 'Medium', 'High', 'Extra High', 'Maximum', 'Off'])
            effort.select_option('none')
            expect(top_p).to_be_hidden()
            expect(sampling.get_by_text('Available with Thinking depth set to Off.')).to_be_visible()
            effort.select_option('off')
            top_p.fill('0.6')
            expect(sampling.get_by_role('slider', name='Creativity (temperature)')).to_be_visible()
            effort.select_option('high')
            expect(top_p).to_be_hidden()
            effort.select_option('off')
            expect(top_p).to_have_value('0.6')
            cap.select_option('16384')
            expect(cap.locator('option:checked')).to_have_text('16,384 (maximum)')
            cap.select_option('4096')
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const model = getSelectedModel();
                selectModel({...model, capabilities:{...model.capabilities, max_output_tokens:2048}});
            }''')
            expect(cap).to_have_value('auto')
            expect(cap.locator('option[value="4096"]')).to_be_disabled()
            expect(sampling.get_by_text('Model maximum: 2,048 tokens')).to_be_visible()
            page.evaluate('''async () => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {selectModel} = await import('/js/features/models/models.js');
                const model = getSelectedModel();
                selectModel({...model, context_window:4096, capabilities:{...model.capabilities, max_output_tokens:8192}});
            }''')
            expect(cap).to_have_value('auto')
            expect(sampling.get_by_text('Maximum within context: 3,839 tokens')).to_be_visible()
            cap.select_option('3839')
            expect(cap.locator('option:checked')).to_have_text('3,839 (maximum)')
            sampling.get_by_role('button', name='Reset to defaults').click()
            page.keyboard.press('Escape')  # close Tune; it overlaps the model selector
            page.locator('#modelSelectorBtn').click()
            page.locator('.model-option').filter(has_text='Mock (smoke test)').click()
            expect(page.locator('#modeBtn')).to_contain_text('Chat')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            expect(page.locator('#modePopover [data-mode="think"]')).to_be_disabled()
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').press('Escape')
            page.evaluate('''async () => {
                const {getModels, setModels, getProviders, setProviders} = await import('/js/core/state.js');
                setModels(getModels().filter(model => model.id !== 'mock::capability-fixture'));
                setProviders(getProviders().filter(provider => provider.id !== 'fixture'));
            }''')
            print('PASS: Tune follows model capabilities, reasoning-dependent sampling and the selected output ceiling', flush=True)
            stream_route = '**/api/chat/stream'
            png_base64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1sAAAAASUVORK5CYII='
            upload_image_route = '**/api/media/upload'
            composer_image = page.locator('#messageInput')
            with page.expect_response(upload_image_route) as image_upload:
                composer_image.evaluate('''(textarea, data) => {
                    const clipboard = new DataTransfer();
                    const bytes = Uint8Array.from(atob(data), char => char.charCodeAt(0));
                    clipboard.items.add(new File([bytes], 'clipboard', {type:'image/png'}));
                    textarea.dispatchEvent(new ClipboardEvent('paste', {clipboardData:clipboard, bubbles:true, cancelable:true}));
                }''', png_base64)
            assert image_upload.value.ok, image_upload.value.text()
            image_id = image_upload.value.json()['id']
            expect(page.get_by_role('button', name='Remove pasted.png')).to_be_visible()
            thumbnail = page.locator('#fileChips .file-chip-thumb')
            expect(thumbnail).to_have_attribute('src', re.compile(r'^blob:'))
            assert thumbnail.evaluate('async image => { await image.decode(); return image.naturalWidth; }') == 1
            composer_image.fill('Describe this smoke image')
            with page.expect_request(stream_route) as image_request:
                page.locator('#sendBtn').click()
            assert image_request.value.post_data_json['media_ids'] == [image_id]
            assert image_request.value.post_data_json['require_image_input'] is True
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Describe this smoke image')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.locator('#newChatBtn').click()
            page.locator('#chatHistory [data-test-id="chat-item"]').filter(
                has=page.get_by_text('Describe this smoke image', exact=True)).click()
            image_view = page.locator('#messages').get_by_role('img', name='pasted.png')
            expect(image_view).to_be_visible()
            expect(image_view).to_have_attribute('src', re.compile(r'^blob:'))
            assert image_view.evaluate('async image => { await image.decode(); return image.naturalWidth; }') == 1
            attachment_route = f'**/api/chats/*/messages/*/attachments/{image_id}'
            page.route(attachment_route, lambda route: route.fulfill(status=503, json={'detail': 'Preview temporarily unavailable'}))
            composer_image.fill('Keep this draft while reviewing the image')
            page.locator('#messages').get_by_role('button', name='Open pasted.png in tab').press('Enter')
            attachment_tab = page.get_by_role('tab', name='Image attachment, shown beside current tab', exact=True)
            # P38-ARTIFACT-PANEL: opens beside chat; focus moves into
            # the panel, the tab is selected, the draft stays put.
            expect(attachment_tab).to_have_attribute('aria-selected', 'true')
            expect(page.get_by_role(
                'tabpanel', name='Image attachment, shown beside current tab')).to_be_focused()
            attachment_view = page.locator('.chat-attachment-view')
            expect(attachment_view.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
            page.unroute(attachment_route)
            with page.expect_response(attachment_route) as image_response:
                attachment_view.get_by_role('button', name='Retry preview').press('Enter')
            assert image_response.value.ok
            preview_image = attachment_view.get_by_role('img', name='pasted.png')
            expect(preview_image).to_have_attribute('src', re.compile(r'^blob:'))
            assert preview_image.evaluate('async image => { await image.decode(); return image.naturalWidth; }') == 1
            desktop_viewport = page.viewport_size
            page.set_viewport_size({'width': 320, 'height': 720})
            assert attachment_view.evaluate('element => element.scrollWidth <= element.clientWidth')
            page.set_viewport_size(desktop_viewport)
            attachment_tab.press('Delete')
            expect(attachment_tab).to_have_count(0)
            expect(composer_image).to_have_value('Keep this draft while reviewing the image')
            composer_image.fill('')
            print('PASS: Chat opens a saved image in its own tab, retries a failed read and keeps its draft', flush=True)
            with page.expect_request(stream_route) as image_regeneration:
                page.locator('#messages [data-test-id="regenerate-btn"]').click()
            assert image_regeneration.value.post_data_json['media_ids'] == [image_id]
            assert image_regeneration.value.post_data_json['require_image_input'] is True
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            composer_image.fill('What about the saved smoke image?')
            _open_composer_more(page)
            page.locator('#tokenCounter').press('Enter')
            delivery = page.get_by_role('dialog', name='Context and cost estimate')
            expect(delivery).to_contain_text('Previously attached images for this provider may be included.')
            delivery.get_by_role('button', name='Close estimate').click()
            with page.expect_request(stream_route) as image_followup:
                page.locator('#sendBtn').click()
            assert image_followup.value.post_data_json['media_ids'] == []
            assert image_followup.value.post_data_json['messages'][0]['saved_image_message_id']
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('What about the saved smoke image?')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            rejected_image = page.evaluate('''async (id) => {
                const {apiFetch} = await import('/js/shared/http.js');
                const res = await apiFetch('/chat/stream', {method:'POST',
                    headers:{'Content-Type':'application/json'}, body:JSON.stringify({model:'mock::no-image-support',
                    messages:[{role:'user', content:'This model cannot see the image'}], media_ids:[id],
                    require_image_input:true})}, false);
                return [res.status, (await res.json()).detail];
            }''', image_id)
            assert rejected_image == [422, 'The selected model cannot receive these images.']
            page.locator('#newChatBtn').click()
            print('PASS: Chat pastes, previews, sends and reuses an authenticated image', flush=True)
            generated_prompt = 'Generate the saved attachment fixture for this browser check'
            composer_image.fill(generated_prompt)
            page.locator('#sendBtn').click()
            generated_reply = page.locator('#messages [data-test-id="msg-assistant"]')
            result_button = generated_reply.get_by_role('button', name='Open Generated pixel.png in tab')
            expect(result_button).to_be_visible()
            expect(generated_reply).to_contain_text('Generated pixel.png')
            composer_image.fill('Draft beside the generated result')
            media_path = re.compile(r'/api/chats/[a-f0-9]{12}/messages/[a-f0-9]{12}/attachments/[a-f0-9]{12}$')
            def is_saved_attachment(response):
                return response.request.method == 'GET' and media_path.search(response.url)

            with page.expect_response(is_saved_attachment) as generated_file:
                result_button.press('Enter')
            assert generated_file.value.ok
            original_png = base64.b64decode(GENERATED_PNG)
            expect(attachment_tab).to_have_attribute('aria-selected', 'true')
            expect(page.get_by_role(
                'tabpanel', name='Image attachment, shown beside current tab')).to_be_focused()
            generated_image = attachment_view.get_by_role('img', name='Generated pixel.png')
            verify_pixel = '''async image => {
                await image.decode();
                return [image.naturalWidth, Array.from(new Uint8Array(await (await fetch(image.src)).arrayBuffer()))];
            }'''
            assert generated_image.evaluate(verify_pixel) == [1, list(original_png)]
            with page.expect_download() as generated_download:
                attachment_view.get_by_role('link', name='Download image').press('Enter')
            assert generated_download.value.suggested_filename == 'Generated pixel.png'
            downloaded_png = generated_download.value.path().read_bytes()
            assert downloaded_png == original_png
            attachment_tab.press('Delete')
            expect(composer_image).to_have_value('Draft beside the generated result')
            page.locator('#newChatBtn').click()
            page.locator('#chatHistory [data-test-id="chat-item"]').filter(
                has=page.get_by_text(generated_prompt, exact=True)).click()
            expect(result_button).to_be_visible()
            with page.expect_response(is_saved_attachment) as reopened_result:
                result_button.press('Enter')
            assert reopened_result.value.ok
            assert reopened_result.value.url == generated_file.value.url
            assert generated_image.evaluate(verify_pixel) == [1, list(original_png)]
            attachment_tab.press('Delete')
            page.locator('#newChatBtn').click()
            print('PASS: Chat opens and downloads the same generated image across reloads without losing the draft', flush=True)
            verify_hosted_media_replies(page)
            image_status_route = '**/api/image/status'
            image_generate_route = '**/api/image/generate'
            page.route(image_status_route, lambda route: route.fulfill(status=404, json={'detail': 'Disabled fixture'}))
            composer_image.fill('Keep the Chat draft while opening Studio')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            expect(page.locator('#modeBtn')).to_have_attribute('aria-expanded', 'true')
            page.locator('#modePopover [data-mode="image"]').press('Enter')
            image_studio = page.locator('.image-studio')
            expect(image_studio.get_by_role('status')).to_contain_text('Image generation is disabled')
            generate_image = image_studio.get_by_role('button', name='Generate image', exact=True)
            expect(generate_image).to_be_disabled()
            page.unroute(image_status_route)
            page.route(image_status_route, lambda route: route.fulfill(json={'enabled': True, 'engine': 'fixture', 'styles': []}))
            image_studio.get_by_role('button', name='Check again').click()
            expect(generate_image).to_be_enabled()
            image_prompt = image_studio.get_by_role('textbox', name='Image prompt')
            image_prompt.fill('Studio fixture prompt')
            pending_image = []
            page.route(image_generate_route, _route_collector(pending_image))
            with page.expect_request(image_generate_route) as studio_request:
                generate_image.click()
            assert studio_request.value.post_data_json['prompt'] == 'Studio fixture prompt'
            expect(generate_image).to_be_disabled()
            image_prompt.fill('Keep this newer Studio prompt')
            pending_image.pop().fulfill(json={'images': [image_upload.value.json()]})
            expect(image_studio.get_by_role('img', name='Studio fixture prompt')).to_have_attribute('src', re.compile(r'^blob:'), timeout=30000)
            expect(image_prompt).to_have_value('Keep this newer Studio prompt')
            studio_tab = page.locator('[data-tab-id="tool-create"]')
            expect(studio_tab).to_have_attribute('data-unsaved-workspace', '')
            # REF-9 (D-REF-20): workspace closes confirm through the
            # styled overlay — Cancel keeps the draft, Close discards it.
            studio_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(image_prompt).to_have_value('Keep this newer Studio prompt')
            studio_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(composer_image).to_have_value('Keep the Chat draft while opening Studio')
            expect(page.locator('#modeBtn')).to_contain_text('Chat')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            page.locator('#modePopover [data-mode="image"]').press('Enter')
            image_studio.get_by_role('button', name='Attach to main Chat').click()
            expect(composer_image).to_have_value('Keep the Chat draft while opening Studio')
            expect(page.get_by_role('button', name='Remove pasted.png')).to_be_visible()
            with page.expect_request(stream_route) as studio_attachment:
                page.locator('#sendBtn').click()
            assert studio_attachment.value.post_data_json['media_ids'] == [image_id]
            assert studio_attachment.value.post_data_json['require_image_input'] is True
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.locator('#newChatBtn').click()
            composer_image.fill('Keep the Chat draft while opening Studio')
            page.unroute(image_status_route)
            page.unroute(image_generate_route)
            print('PASS: Image checks availability, preserves new drafts and previews saved images', flush=True)
            verify_openrouter_image_studio(page)
            voice_route = '**/api/voice/stt'
            voice_requests = []
            page.route(voice_route, lambda route: (
                voice_requests.append(route.request),
                route.fulfill(json={'text': 'The fixture transcript is ready.'}),
            ))
            composer_image.evaluate('''input => {
                const dataTransfer = new DataTransfer();
                dataTransfer.items.add(new File(['Fixture audio'], 'clip.wav', {type: 'audio/wav'}));
                input.dispatchEvent(new DragEvent('drop', {dataTransfer, cancelable: true, bubbles: true}));
            }''')
            transcribe = page.get_by_role('button', name='Transcribe clip.wav')
            expect(transcribe).to_be_visible()
            assert not voice_requests
            transcribe.click()
            preview = page.get_by_role('button', name='Edit transcript for clip.wav')
            expect(preview).to_be_visible()
            assert len(voice_requests) == 1
            preview.press('Enter')
            draft_editor = page.get_by_role('dialog', name='clip.wav')
            transcript = draft_editor.get_by_role('textbox', name='Transcript', exact=True)
            expect(transcript).to_be_focused()
            expect(transcript).to_have_value('The fixture transcript is ready.')
            transcript.fill('Discard this edit.')
            page.keyboard.press('Escape')
            expect(preview).to_be_focused()
            preview.press('Enter')
            expect(transcript).to_have_value('The fixture transcript is ready.')
            transcript.fill('The corrected fixture transcript is ready.')
            draft_editor.get_by_role('button', name='Apply edits').press('Enter')
            expect(preview).to_be_focused()
            composer_image.fill('Summarize this test audio transcript')
            with page.expect_request(stream_route) as audio_request:
                page.locator('#sendBtn').click()
            audio_message = audio_request.value.post_data_json['messages'][-1]['content']
            assert audio_message.endswith('Transcript of clip.wav\nThe corrected fixture transcript is ready.')
            assert 'Discard this edit.' not in audio_message and 'The fixture transcript is ready.' not in audio_message
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('The corrected fixture transcript is ready.')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.locator('#newChatBtn').click()
            composer_image.fill('Keep the Chat draft while opening Studio')
            page.unroute(voice_route)
            print('PASS: Chat transcribes dropped audio on demand and sends only the reviewed transcript', flush=True)
            # D-P4-A2-2: Write mode opens the Documents feature, whose home
            # under the grouped model is the Create tab's Documents section
            # (renderDocumentsView mounts there) — not the per-document
            # editor tab, which stays open as its own instance tab.
            # RAA seam: Mode lives in the main Chat composer; make
            # Chat the showing tab first (a late async tab switch
            # could otherwise leave #modeBtn in a hidden view).
            page.locator('#mainTab').click()
            for mode, destination in [('write', 'tool-create'), ('create', 'tool-create'),
                                      ('code', 'tool-work')]:
                _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
                page.locator('#modeBtn').click()
                page.locator(f'#modePopover [data-mode="{mode}"]').press('Enter')
                workspace_tab = page.locator(f'[data-tab-id="{destination}"]')
                expect(workspace_tab).to_have_attribute('aria-selected', 'true')
                workspace_tab.press('Delete')
                expect(composer_image).to_have_value('Keep the Chat draft while opening Studio')
                expect(page.locator('#modeBtn')).to_contain_text('Chat')
            print('PASS: Write, Create and Code open their workspaces and keep the Chat draft', flush=True)
            page.locator('#mainTab').click()
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            expect(page.locator('#modeBtn')).to_be_visible()
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            page.locator('#modePopover [data-mode="code"]').press('Enter')
            code_workspace = page.locator('[id="tabbody-tool-work"]')
            code_workspace.get_by_role('tab', name='Spec Wizard').click()
            code_workspace.get_by_role('textbox', name='Title').fill('Keyboard fixture')
            code_workspace.get_by_role('textbox', name='Goals').fill('Keep focus\nAnnounce changes')
            code_workspace.get_by_role('textbox', name='Tasks').fill('Label the control\nCheck focus order')
            with page.expect_response(lambda response: response.url.endswith('/api/spec/to-task')) as spec_build:
                code_workspace.get_by_role('button', name='Prepare Code Agent tasks').press('Enter')
            assert spec_build.value.ok, spec_build.value.text()
            code_workspace.get_by_role('combobox', name='Task to review').select_option(label='Check focus order')
            expect(code_workspace.locator('[data-spec-output] pre')).to_contain_text('Check focus order')
            code_workspace.get_by_role('button', name='Open in Code Agent').press('Enter')
            expect(code_workspace.get_by_role('textbox', name='Coding task')).to_have_value(re.compile(r'Check focus order'))
            page.locator('[data-tab-id="tool-work"]').press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(composer_image).to_have_value('Keep the Chat draft while opening Studio')
            print('PASS: the Code wizard sends multiline fields to the real spec API and stages a selected task', flush=True)
            verify_design_previews(page, browser, frontend_url, backend_url, db_path=db_path)
            expect(composer_image).to_have_value('Keep the Chat draft while opening Studio')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            page.locator('#modePopover [data-mode="analyze"]').press('Enter')
            expect(page.locator('#modeBtn')).to_contain_text('Analyze')
            composer_image.fill('Check analysis mode in smoke')
            with page.expect_request(stream_route) as analyze_request:
                page.locator('#sendBtn').click()
            assert analyze_request.value.post_data_json['task_mode'] == 'analyze'
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Check analysis mode in smoke')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            page.locator('#modePopover [data-mode="chat"]').press('Enter')
            page.locator('#newChatBtn').click()
            print('PASS: Analyze sends its evidence guidance through the Chat provider path', flush=True)
            # D-SB-13: the footer Settings button is gone — Settings
            # opens from the palette ("Open Settings").
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Settings')
            page.locator('#paletteInput').press('Enter')
            page.get_by_role('searchbox', name='Search settings').fill('Default composer mode')
            default_mode = page.get_by_role('combobox', name='Default composer mode')
            def settings_put(res):
                return res.url.endswith('/api/user/settings') and res.request.method == 'PUT'

            with page.expect_response(settings_put) as saved_mode:
                default_mode.select_option('analyze')
            assert saved_mode.value.ok
            assert saved_mode.value.request.post_data_json['settings']['defaultMode'] == 'analyze'
            page.locator('#mainTab').click()
            expect(page.locator('#modeBtn')).to_contain_text('Chat')
            page.locator('#newChatBtn').click()
            expect(page.locator('#modeBtn')).to_contain_text('Analyze')
            page.locator('#tabAdd').click()
            page.get_by_role('button', name='New Chat tab').click()
            new_mode_tab = page.locator('[data-tab-id="chat-workspace-1"]')
            new_mode_pane = page.locator('#tabbody-chat-workspace-1')
            # PPT slides 11-15: Mode lives inside the pane's More.
            _open_composer_more(new_mode_pane)
            expect(new_mode_pane.get_by_role('combobox', name='Task mode')).to_have_value('analyze')
            new_mode_pane.get_by_role('button', name=re.compile(r'^More message options')).click()
            with page.expect_request(stream_route) as new_mode_request:
                new_mode_pane.get_by_role('textbox', name='Message Sangam').fill('Analyze the fixture decision')
                new_mode_pane.get_by_role('button', name='Send message').click()
            assert new_mode_request.value.post_data_json['task_mode'] == 'analyze'
            expect(new_mode_pane.locator('[data-test-id="assistant-response"]')).to_contain_text('Analyze the fixture decision')
            expect(new_mode_pane.locator('[data-chat-field="stopBtn"]')).to_be_hidden(timeout=30000)
            new_mode_tab.press('Delete')
            # D-SB-13: the footer Settings button is gone — Settings
            # opens from the palette ("Open Settings").
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Settings')
            page.locator('#paletteInput').press('Enter')
            page.get_by_role('searchbox', name='Search settings').fill('Default composer mode')
            with page.expect_response(settings_put) as cleared_mode:
                default_mode.select_option('chat')
            assert cleared_mode.value.ok
            page.locator('#mainTab').click()
            page.locator('#newChatBtn').click()
            expect(page.locator('#modeBtn')).to_contain_text('Chat')
            print('PASS: the saved default composer mode applies to new pinned and additional Chat', flush=True)
            composer_image.fill('Create a bar chart for smoke data with Orchard 6, Garden -3 and Ponds 0')
            page.locator('#sendBtn').click()
            chart = page.get_by_role('table', name='Smoke data', exact=True)
            expect(chart).to_be_visible(timeout=30000)
            expect(chart.get_by_role('rowheader', name='Orchard')).to_be_visible()
            expect(chart.get_by_role('cell', name='-3', exact=True)).to_be_visible()
            expect(chart.locator('.chart-bar.negative')).to_have_count(1)
            expect(chart.locator('.chart-track').first.locator('.chart-bar')).to_have_css('position', 'absolute')
            bar_container = chart.locator('xpath=..')
            bar_select = bar_container.get_by_role('combobox', name='Highlight bar')
            bar_select.press('Home')
            bar_select.press('ArrowDown')
            expect(bar_container.get_by_role('status').filter(has_text='Orchard: 6')).to_be_visible()
            expect(bar_container.locator('.chart-bar.selected')).to_have_count(1)
            bar_filter = bar_container.get_by_role('searchbox', name='Filter chart data')
            bar_filter.fill('orch')
            expect(chart.get_by_role('rowheader')).to_have_text(['Orchard'])
            expect(bar_container.get_by_role('status').filter(has_text='1 of 3 values')).to_be_visible()
            bar_filter.clear()
            expect(chart.get_by_role('rowheader')).to_have_text(['Orchard', 'Garden', 'Ponds'])
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            chart_chat = page.evaluate('''async () => {
                const {getActiveChatId} = await import('/js/core/state.js');
                return getActiveChatId();
            }''')
            page.locator('#newChatBtn').click()
            page.locator(f'#chatHistory [data-chat-id="{chart_chat}"]').click()
            expect(chart).to_be_visible(timeout=30000)
            expect(chart.get_by_role('cell', name='0', exact=True)).to_be_visible()
            with page.expect_response(lambda response: response.request.method == 'POST'
                                      and '/messages/' in response.url and response.url.endswith('/artifacts/0')) as chart_save:
                page.get_by_role('button', name='Save chart', exact=True).click()
            assert chart_save.value.status == 200
            saved_chart_id = chart_save.value.json()['id']
            page.locator('#newChatBtn').click()
            page.locator(f'#chatHistory [data-chat-id="{chart_chat}"]').click()
            expect(page.get_by_role('button', name='Open saved chart')).to_be_visible()
            expect(page.get_by_role('button', name='Save chart', exact=True)).to_have_count(0)
            page.get_by_role('button', name='Open original revision').press('Enter')
            chart_revision = page.get_by_role('tab', name=re.compile('Document revision'))
            expect(chart_revision).to_have_attribute('aria-selected', 'true')
            expect(page.get_by_role(
                'tabpanel', name=re.compile('Document revision'))).to_be_focused()
            expect(page.locator('.create-saved-revision').get_by_role('table', name='Smoke data')).to_be_visible()
            chart_revision.press('Delete')
            page.locator('#mainTab').click()
            page.get_by_role('button', name='Open saved chart').click()
            saved_chart = page.locator(f'[data-editing-artifact="{saved_chart_id}"]')
            expect(saved_chart.get_by_role('table', name='Smoke data')).to_be_visible()
            signed = page.evaluate('''async (id) => {
                const {apiPost} = await import('/js/shared/http.js');
                return (await apiPost(`/artifacts/${id}/signed-url`, {})).json();
            }''', saved_chart_id)
            download = page.request.get(f'{backend_url}{signed["url"]}')
            assert download.ok
            assert download.headers['content-disposition'].endswith('.json"')
            assert download.json()['title'] == 'Smoke data'
            chart_tab = saved_chart.evaluate('(el) => el.closest(".tool-tab-body").id.slice("tabbody-".length)')
            page.locator(f'[data-tab-id="{chart_tab}"]').press('Delete')
            page.evaluate('''async () => {
                const {openToolTab} = await import('/js/features/tabs/tabs.js');
                openToolTab('work.artifacts');
            }''')
            artifacts_view = page.get_by_role('tabpanel', name='Saved outputs', exact=True)
            artifacts_view.get_by_role('combobox', name='Type', exact=True).select_option('chart')
            artifact_query = artifacts_view.get_by_role('searchbox', name='Search saved outputs')
            artifact_query.fill('Orchard')
            artifacts_view.get_by_role('checkbox', name='Include saved content').check()
            artifact_query.press('Enter')
            artifacts_view.get_by_role('button', name='Preview artifact Smoke data').click()
            expect(artifacts_view.get_by_role('table', name='Smoke data')).to_be_visible()
            page.locator('[data-tab-id="tool-work"]').press('Delete')
            page.locator('#mainTab').click()
            page.locator('#newChatBtn').click()
            print('PASS: a Chat chart keeps its link after reload and opens its original revision, Documents and Artifact search', flush=True)
            page.locator('#messageInput').fill('Create a line chart for smoke trend data with Mon -2, Tue 0 and Wed 6')
            page.locator('#sendBtn').click()
            trend = page.locator('#messages .response-line-chart')
            expect(trend.get_by_role('table', name='Smoke trend')).to_be_visible(timeout=30000)
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            line_select = trend.get_by_role('combobox', name='Highlight point')
            line_select.press('Home')
            line_select.press('ArrowDown')
            expect(trend.get_by_role('status').filter(has_text='Mon: -2')).to_be_visible()
            expect(trend.locator('circle.selected')).to_have_count(1)
            line_filter = trend.get_by_role('searchbox', name='Filter chart data')
            line_filter.fill('wed')
            expect(trend.get_by_role('rowheader')).to_have_text(['Wed'])
            expect(trend.get_by_role('status').filter(has_text='1 of 3 values')).to_be_visible()
            with page.expect_download() as chart_file:
                page.locator('#messages').get_by_role('button', name='Download chart data (CSV)').last.click()
            chart_download = chart_file.value
            assert chart_download.suggested_filename == 'Smoke-trend.csv'
            with chart_download.path().open(encoding='utf-8', newline='') as chart_csv:
                assert list(csv.reader(chart_csv)) == [
                    ['Category', 'Value'], ['Mon', '-2'], ['Tue', '0'], ['Wed', '6'],
                ]
            line_filter.clear()
            expect(trend.get_by_role('rowheader')).to_have_text(['Mon', 'Tue', 'Wed'])
            page.get_by_role('button', name='Save chart', exact=True).click()
            page.get_by_role('button', name='Open saved chart').click()
            saved_trend = page.locator('[data-editing-artifact] .response-line-chart').get_by_role('table', name='Smoke trend')
            expect(saved_trend).to_be_visible()
            trend_tab = saved_trend.evaluate('(el) => el.closest(".tool-tab-body").id.slice("tabbody-".length)')
            page.locator(f'[data-tab-id="{trend_tab}"]').press('Delete')
            page.locator('#mainTab').click()
            page.locator('#newChatBtn').click()
            print('PASS: an ordered line chart supports keyboard highlighting, filtering and saved Documents', flush=True)
            page.route(stream_route, lambda route: route.fulfill(status=503, json={'detail': 'First turn fixture error'}))
            page.locator('#messageInput').fill('Smoke test hello')
            page.locator('#sendBtn').click()
            expect(page.locator('#errorState')).to_be_visible()
            page.unroute(stream_route)
            with page.expect_request(stream_route) as first_retry:
                page.locator('#retryBtn').click()
            assert first_retry.value.post_data_json['regenerate'] is False
            assert first_retry.value.post_data_json['reasoning_effort'] is None
            assert first_retry.value.post_data_json['chat_id'] is None
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:', timeout=30000)
            expect(page.locator('#messages')).to_contain_text('This is a canned mock-provider response.')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            print('PASS: first-turn retry persists the prompt and streamed reply through the test-only provider', flush=True)
            response_actions = page.locator('#messages [data-test-id="regenerate-btn"]')
            expect(response_actions).to_be_visible()
            with page.expect_response(lambda response: response.url.endswith('/api/files')
                                      and response.request.method == 'POST') as regenerate_upload:
                page.locator('#fileInput').set_input_files({
                    'name': 'regenerate.txt', 'mimeType': 'text/plain', 'buffer': b'Fixture content',
                })
            assert regenerate_upload.value.ok
            attached_file_id = regenerate_upload.value.json()['file_id']
            expect(page.locator('#fileChips .file-chip-size')).to_have_text('15 B')
            page.locator('#messageInput').fill('Another smoke turn about the attached fixture document')
            with page.expect_request(stream_route):
                page.locator('#sendBtn').click()
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text(
                'Another smoke turn about the attached fixture document', timeout=30000)
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            expect(response_actions).to_have_count(2)
            expect(response_actions.first).to_be_hidden()
            expect(response_actions.last).to_be_visible()
            response_actions.first.evaluate('(button) => button.click()')
            expect(page.locator('#messages [data-test-id="msg-user"]')).to_have_count(2)
            expect(response_actions).to_have_count(2)
            expect(page.locator('#stopBtn')).to_be_hidden()
            assistant_messages = page.locator('#messages [data-test-id="msg-assistant"]')
            original_reply_id = assistant_messages.last.get_attribute('data-id')
            assert original_reply_id
            def limit_regeneration(route):
                body = route.request.post_data_json
                body['messages'][-1]['content'] = 'Simulate provider rate limit'
                route.continue_(post_data=json.dumps(body))

            page.route(stream_route, limit_regeneration)
            with page.expect_request(stream_route) as failed_attempt:
                response_actions.last.click()
            failed_chat_id = failed_attempt.value.post_data_json['chat_id']
            expect(page.locator('#errorState')).to_be_visible(timeout=30000)
            expect(page.locator('#errorState')).to_contain_text('Wait at least 17 seconds')
            expect(assistant_messages.last).to_have_attribute('data-id', original_reply_id)
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.locator('#newChatBtn').click()
            page.locator(f'#chatHistory [data-chat-id="{failed_chat_id}"]').click()
            expect(assistant_messages.last).to_have_attribute('data-id', original_reply_id)
            failed_more = assistant_messages.last.get_by_role('button', name='More message actions')
            failed_more.press('Enter')
            assistant_messages.last.get_by_role('button', name="Inspect this message's evidence").press('Enter')
            failure_section = page.locator('#inspectorMessage [data-reply-failure]')
            expect(failure_section.get_by_role('heading', name='Last failed regeneration')).to_be_visible()
            expect(failure_section).to_contain_text('Provider request limit reached')
            expect(failure_section).to_contain_text('Attempted model')
            expect(failure_section.locator('.insp-row').filter(
                has=page.get_by_text('Attempted', exact=True)).locator('dd')).to_have_text(re.compile(r'\d'))
            expect(page.locator('#inspectorMessageTitle')).to_be_focused()
            page.keyboard.press('Escape')
            expect(failed_more).to_be_focused()
            expect(page.locator('#errorState')).to_be_hidden()
            with page.expect_request(stream_route):
                response_actions.last.click()
            # This second regeneration goes through the same retrieval and
            # provider path as the first one, including cold model startup.
            expect(page.locator('#errorState')).to_be_visible(timeout=30000)
            expect(page.locator('#errorState')).to_contain_text('Wait at least 17 seconds')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.unroute(stream_route)
            with page.expect_request(lambda request: request.method == 'POST'
                                     and request.url.endswith('/api/chat/stream')) as regeneration:
                page.locator('#retryBtn').click()
            regeneration_body = regeneration.value.post_data_json
            assert regeneration_body['regenerate'] is True
            assert regeneration_body['replace_response_id'] == original_reply_id
            assert regeneration_body['file_ids'] == [attached_file_id]
            expect(assistant_messages.last).to_have_attribute(
                'data-id', re.compile(rf'^(?!{re.escape(original_reply_id)}$)[a-f0-9]{{12}}$'), timeout=30000,
            )
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            expect(page.locator('#messages [data-test-id="msg-user"]')).to_have_count(2)
            expect(response_actions).to_have_count(2)
            replacement_id = assistant_messages.last.get_attribute('data-id')
            assert replacement_id and replacement_id != original_reply_id
            persisted = page.evaluate('''async (body) => {
                const {apiFetch} = await import('/js/shared/http.js');
                const chat = await (await apiFetch('/chats/' + body.chat_id)).json();
                const stale = await apiFetch('/chat/stream', {
                    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
                }, false);
                return {messages: chat.messages.map(({id, role, file_ids}) => ({id, role, file_ids})), staleStatus: stale.status};
            }''', regeneration_body)
            assert persisted['staleStatus'] == 409, persisted
            assert [message['role'] for message in persisted['messages']] == ['user', 'assistant', 'user', 'assistant']
            assert persisted['messages'][-1]['id'] == replacement_id
            assert persisted['messages'][2]['file_ids'] == [attached_file_id]
            attached = page.locator('#messages [data-test-id="msg-user"]').last.get_by_role('button', name='Open regenerate.txt')
            attached.scroll_into_view_if_needed()
            attached.click()
            document_tab = page.get_by_role('tab', name='File attachment, shown beside current tab', exact=True)
            expect(document_tab).to_have_attribute('aria-selected', 'true')
            expect(page.get_by_role(
                'tabpanel', name='File attachment, shown beside current tab')).to_be_focused()
            expect(page.get_by_role('region', name='Extracted text preview')).to_have_text('Fixture content')
            with page.expect_download() as chat_original:
                page.get_by_role('button', name='Download original regenerate.txt').press('Enter')
            assert chat_original.value.suggested_filename == 'regenerate.txt'
            assert chat_original.value.path().read_bytes() == b'Fixture content'
            document_tab.press('Delete')
            print('PASS: Chat opens and downloads the original document from its saved message', flush=True)
            print('PASS: Inspector reloads an account’s failed regeneration without replacing the original reply', flush=True)
            print('PASS: failed regeneration keeps the saved reply and retry replaces only that reply', flush=True)
            # D-SB-12: the rail is gone — Library opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Library')
            page.locator('#paletteInput').press('Enter')
            page.locator('#chatHistory [data-test-id="chat-item"]').filter(has_text='Smoke test hello').click()
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            expect(assistant_messages).to_have_count(2)
            source_chat_id = regeneration_body['chat_id']
            prompts = page.locator('#messages [data-test-id="msg-user"]')
            first_prompt_id = prompts.first.get_attribute('data-id')
            prompts.first.get_by_role('button', name='Edit message').press('Enter')
            editor = prompts.first.get_by_role('textbox', name='Edit message')
            expect(editor).to_be_focused()
            editor.fill('Revised first smoke prompt')
            branch_route = '**/api/chats/*/branches'
            page.route(branch_route, lambda route: route.fulfill(status=503, json={'detail': 'Branch fixture error'}))
            editor.press('Enter')
            expect(editor).to_be_enabled()
            expect(editor).to_have_value('Revised first smoke prompt')
            page.unroute(branch_route)
            with page.expect_request(branch_route) as branch_request:
                editor.press('Enter')
            assert branch_request.value.post_data_json['message_id'] == first_prompt_id
            expect(assistant_messages).to_have_count(1, timeout=30000)
            expect(assistant_messages.first).to_contain_text('Revised first smoke prompt', timeout=30000)
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            branch_data = page.evaluate('''async (sourceId) => {
                const {getActiveChatId} = await import('/js/core/state.js');
                const {apiFetch} = await import('/js/shared/http.js');
                const [source, branch] = await Promise.all([sourceId, getActiveChatId()].map(async id =>
                    (await apiFetch('/chats/' + id)).json()));
                return {branchId: branch.id, branch: branch.messages, source: source.messages};
            }''', source_chat_id)
            assert branch_data['branchId'] != source_chat_id
            assert [message['role'] for message in branch_data['branch']] == ['user', 'assistant']
            assert branch_data['branch'][0]['content'] == 'Revised first smoke prompt'
            assert [message['id'] for message in branch_data['source']] == [
                message['id'] for message in persisted['messages']
            ]
            print('PASS: editing an earlier prompt generates a saved branch and preserves the source conversation', flush=True)
            _open_chat_tools(page)
            compare_button = page.get_by_role('button', name='Compare conversations')
            compare_button.press('Enter')
            compare_dialog = page.get_by_role('dialog', name='Compare conversations')
            compare_dialog.get_by_role('combobox', name='Compare with').select_option(source_chat_id)
            expect(compare_dialog.get_by_role('region', name='Current conversation')).to_contain_text('Revised first smoke prompt')
            expect(compare_dialog.get_by_role('region', name='Comparison conversation')).to_contain_text('Smoke test hello')
            expect(compare_dialog.get_by_role('status')).to_have_text('The first difference is at message 1.')
            expect(compare_dialog.locator('[data-first-difference]')).to_have_count(2)
            page.set_viewport_size({'width': 390, 'height': 844})
            columns = compare_dialog.locator('.chat-compare-grid').evaluate(
                '(grid) => getComputedStyle(grid).gridTemplateColumns.split(" ").length')
            assert columns == 1
            page.keyboard.press('Escape')
            expect(compare_dialog).to_have_count(0)
            expect(page.get_by_role('button', name='Chat tools')).to_be_focused()
            page.set_viewport_size({'width': 1440, 'height': 800})
            page.locator(f'#chatHistory [data-chat-id="{source_chat_id}"]').click()
            expect(assistant_messages).to_have_count(2)
            first_answer_id = assistant_messages.first.get_attribute('data-id')
            assistant_messages.first.get_by_role('button', name='More message actions').click()
            with page.expect_request(branch_route) as fork_request:
                assistant_messages.first.get_by_role('button', name='Branch from here').click()
            assert fork_request.value.post_data_json['message_id'] == first_answer_id
            expect(assistant_messages).to_have_count(1)
            expect(prompts).to_have_count(1)
            print('PASS: saved conversations compare side by side and a branch from an answer keeps its prefix', flush=True)
            instructions_button = page.get_by_role('button', name='Chat instructions')
            _open_chat_tools(page)
            instructions_button.press('Enter')
            instructions_dialog = page.get_by_role('dialog', name='Chat instructions')
            instructions_field = instructions_dialog.get_by_label('Instructions')
            instructions_field.fill('Prefer short examples for this conversation.')
            instructions_dialog.get_by_role('button', name='Save instructions').click()
            expect(instructions_dialog).to_have_count(0)
            expect(page.get_by_role('button', name='Chat tools')).to_be_focused()
            _open_chat_tools(page)
            instructions_button.press('Enter')
            expect(instructions_field).to_have_value('Prefer short examples for this conversation.')
            instructions_field.fill('Keep these unsaved edits')
            active_path = page.evaluate('''async () => (await import('/js/core/state.js')).getActiveChatId()''')
            assert active_path
            page.evaluate('''async (id) => {
                const { apiFetch } = await import('/js/shared/http.js');
                await apiFetch(`/chats/${id}/instructions`, {method:'PUT',
                    headers:{'Content-Type':'application/json'},
                    body: JSON.stringify({expected_instructions:'Prefer short examples for this conversation.',
                        instructions:'A newer edit from another view.'})});
            }''', active_path)
            instructions_dialog.get_by_role('button', name='Save instructions').click()
            expect(instructions_dialog.get_by_role('status')).to_contain_text('changed in another view')
            expect(instructions_field).to_have_value('Keep these unsaved edits')
            instructions_dialog.get_by_role('button', name='Load latest instructions').click()
            expect(instructions_field).to_have_value('Keep these unsaved edits')
            instructions_dialog.get_by_role('button', name='Save instructions').click()
            expect(instructions_dialog).to_have_count(0)
            print('PASS: conversation instructions persist and stale saves keep the draft', flush=True)
            _open_chat_tools(page)
            instructions_button.press('Enter')
            saved_memory = instructions_dialog.get_by_role('checkbox', name='Use saved memory in this conversation')
            archive_days = instructions_dialog.get_by_role('spinbutton', name='Days before archive review')
            expect(saved_memory).to_be_checked()
            saved_memory.uncheck()
            archive_days.fill('30')
            with page.expect_response(lambda response: response.url.endswith(f'/chats/{active_path}/instructions')
                                      and response.request.method == 'PUT') as memory_save:
                instructions_dialog.get_by_role('button', name='Save instructions').click()
            assert memory_save.value.ok
            assert memory_save.value.json()['use_saved_memory'] is False
            assert memory_save.value.json()['archive_retention_days'] == 30
            expect(page.get_by_text('Saved memory off')).to_be_visible()
            _open_chat_tools(page)
            instructions_button.press('Enter')
            expect(saved_memory).not_to_be_checked()
            expect(archive_days).to_have_value('30')
            expect(instructions_field).to_have_value('Keep these unsaved edits')
            instructions_dialog.get_by_role('button', name='Cancel').click()
            print('PASS: saved conversations can disable shared memory while retaining their instructions', flush=True)
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#toolsBtn').click()
            skip_tools = page.get_by_role('checkbox', name='Skip model tools for next reply')
            skip_tools.check()
            page.locator('#messageInput').fill('Verify model tools are skipped for this reply')
            with page.expect_request(stream_route) as no_tools_request:
                page.locator('#sendBtn').click()
            assert no_tools_request.value.post_data_json['allow_tools'] is False
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text(
                'Verify model tools are skipped for this reply', timeout=30000)
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            _open_composer_more(page)  # P51-FIX: sending closed the menu
            tools_button = page.locator('#toolsBtn')
            if tools_button.get_attribute('aria-expanded') != 'true':
                tools_button.click()
            expect(skip_tools).to_be_visible()
            expect(skip_tools).not_to_be_checked()
            page.evaluate("""document.dispatchEvent(new CustomEvent('sangam:settings-changed', {detail: {key: '*'}}))""")
            expect(skip_tools).to_be_visible()
            page.keyboard.press('Escape')
            print('PASS: the model-tool switch applies to one reply and resets', flush=True)
            history_search = page.get_by_role('searchbox', name='Search chats')
            history_search.fill('skipped for this reply')
            search_match = page.locator(f'#chatHistory [data-chat-id="{active_path}"]')
            expect(search_match).to_be_visible()
            expect(page.locator('#chatHistory [data-test-id="chat-item"]')).to_have_count(1)
            search_match.click()
            _open_chat_tools(page)
            page.get_by_role('button', name='Find in chat').press('Enter')
            find_dialog = page.get_by_role('dialog', name='Find in chat')
            find_dialog.get_by_role('searchbox').fill('skipped for this reply')
            expect(find_dialog.get_by_role('status')).to_have_text('2 matching messages.')
            find_dialog.get_by_role('button', name=re.compile(r'^You .*skipped for this reply')).click()
            expect(find_dialog).to_have_count(0)
            expect(page.locator('#messages > [data-test-id="msg-user"]').last).to_be_focused()
            history_search.fill('')
            expect(page.locator('#chatHistory [data-test-id="chat-item"]').nth(1)).to_be_visible()
            print('PASS: chat history search finds saved message text and Find in chat jumps to it', flush=True)
            # D-SB-4: the Archived pill is gone — the archived view is the
            # "Show archived" checkbox in the Filters dialog (same
            # archivedView state, same /chats?archived=true search).
            archived_item = page.locator(f'#chatHistory [data-chat-id="{active_path}"]')
            archived_item.get_by_role('button', name='More actions').click()
            page.get_by_role('button', name='Archive', exact=True).click()
            expect(archived_item).to_have_count(0)
            filters_btn = page.locator('#chatHistoryFilters')
            filters_btn.click()
            filters_dialog = page.get_by_role('dialog', name='Chat history filters')
            archived_box = filters_dialog.get_by_label('Show archived')
            expect(archived_box).not_to_be_checked()
            archived_box.check()
            filters_dialog.get_by_role('button', name='Apply filters').click()
            expect(archived_item).to_be_visible()
            # The checkbox remembers the view: reopening the dialog shows
            # it checked while the archived view is on.
            filters_btn.click()
            expect(filters_dialog.get_by_label('Show archived')).to_be_checked()
            filters_dialog.get_by_role('button', name='Cancel').click()
            archived_item.get_by_role('button', name='More actions').press('Enter')
            actions = page.get_by_role('group', name='Actions for chat')
            first_action = actions.get_by_role('button', name='Open in new Chat tab')
            expect(first_action).to_be_focused()
            for _ in range(4):
                page.keyboard.press('ArrowDown')
            restore = actions.get_by_role('button', name='Restore from archive')
            expect(restore).to_be_focused()
            with page.expect_response(lambda response: response.url.endswith('/archive')
                                      and response.request.method == 'PUT') as restored:
                page.keyboard.press('Enter')
            assert restored.value.ok, restored.value.text()
            expect(archived_item).to_have_count(0)
            # Leave the archived view the same way it was entered: uncheck
            # "Show archived" in the Filters dialog; the conversation is
            # back in the normal list.
            filters_btn.click()
            expect(filters_dialog.get_by_label('Show archived')).to_be_checked()
            filters_dialog.get_by_label('Show archived').uncheck()
            filters_dialog.get_by_role('button', name='Apply filters').click()
            expect(archived_item).to_be_visible()
            print('PASS: sidebar archives and restores a conversation through the API', flush=True)
            archived_item.get_by_role('button', name='More actions').click()
            page.get_by_role('button', name='Move to group').click()
            group_dialog = page.get_by_role('dialog', name='Conversation group')
            group_dialog.get_by_label('Group name').fill('Workspace fixture group')
            group_dialog.get_by_role('button', name='Save group').click()
            expect(group_dialog).to_have_count(0)
            expect(page.locator('#chatHistory .chat-history-label').filter(has_text='Workspace fixture group')).to_be_visible()
            expect(archived_item.get_by_role('button', name='More actions')).to_be_focused()
            print('PASS: sidebar moves a conversation into a named group and restores focus', flush=True)
            filters = page.locator('#chatHistoryFilters')
            filters.click()
            filters_dialog = page.get_by_role('dialog', name='Chat history filters')
            filters_dialog.get_by_label('Group name').fill('Workspace fixture group')
            filters_dialog.get_by_role('button', name='Apply filters').click()
            expect(page.locator('#chatHistory [data-test-id="chat-item"]')).to_have_count(1)
            expect(archived_item).to_be_visible()
            page.locator('#chatHistoryFilters').click()
            filters_dialog.get_by_role('button', name='Clear filters').click()
            expect(page.locator('#chatHistory [data-test-id="chat-item"]').nth(1)).to_be_visible()
            page.locator('#chatHistoryFilters').click()
            filters_dialog.get_by_label('Source link or ID').fill('missing-source-id')
            with page.expect_request(lambda req: 'source=missing-source-id' in req.url):
                filters_dialog.get_by_role('button', name='Apply filters').click()
            expect(page.locator('#chatHistory').get_by_text('No conversations match the filters.')).to_be_visible()
            page.locator('#chatHistoryFilters').click()
            filters_dialog.get_by_role('button', name='Clear filters').click()
            expect(page.locator('#chatHistory [data-test-id="chat-item"]').nth(1)).to_be_visible()
            print('PASS: history filters apply and clear without changing the active conversation', flush=True)
            page.locator(f'#chatHistory [data-chat-id="{active_path}"]').click()
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Smoke test reply')
            active_reply = page.locator('#messages [data-test-id="assistant-response"]').last.inner_text()
            filters.click()
            project_filter = filters_dialog.get_by_role('combobox', name='Project', exact=True)
            project_filter.select_option(snapshot['project']['id'])
            filters_dialog.get_by_label('Model name or ID').fill('mock::smoke-test')
            filters_dialog.get_by_label('Source link or ID').fill(f'project:documents:{saved_document}')
            filters_dialog.get_by_label('Updated on or after (world time, UTC)').fill('2000-01-01')
            filters_dialog.get_by_role('button', name='Apply filters').click()
            expect(page.locator(f'#chatHistory [data-chat-id="{project_chat}"]')).to_be_visible()
            expect(page.locator('#chatHistory [data-test-id="chat-item"]')).to_have_count(1)
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text(active_reply.strip().splitlines()[0])
            page.locator('#chatHistoryFilters').click()
            expect(project_filter).to_have_value(snapshot['project']['id'])
            filters_dialog.get_by_role('button', name='Clear filters').click()
            expect(page.locator('#chatHistory [data-test-id="chat-item"]').nth(1)).to_be_visible()
            print('PASS: History combines project, model, date and saved source filters through the real API', flush=True)
            await_model = 'mock::branch-alternative'
            page.evaluate('''async (id) => {
                const {getModels, setModels} = await import('/js/core/state.js');
                const model = getModels().find(item => item.id === 'mock::smoke-test');
                setModels([...getModels(), {...model, id, name:'Alternate branch fixture'}]);
            }''', await_model)
            page.locator('#messages [data-test-id="msg-assistant"]').last.get_by_role('button', name='More message actions').click()
            page.get_by_role('button', name='Branch with another model').click()
            branch_model_dialog = page.get_by_role('dialog', name='Branch with another model')
            branch_model_dialog.get_by_role('combobox').select_option(await_model)
            with page.expect_request(stream_route) as model_branch:
                branch_model_dialog.get_by_role('button', name='Create branch and reply').click()
            assert model_branch.value.post_data_json['model'] == await_model
            assert model_branch.value.post_data_json['chat_id'] != active_path
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Smoke test reply', timeout=30000)
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            expect(page.locator('#messages [data-test-id="msg-assistant"]').last.locator('[data-test-id="msg-author"]')).to_have_text('Alternate branch fixture')
            page.evaluate('''async (id) => {
                const {getModels, setModels} = await import('/js/core/state.js');
                setModels(getModels().filter(model => model.id !== id));
            }''', await_model)
            page.locator(f'#chatHistory [data-chat-id="{active_path}"]').click()
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_have_count(2)
            print('PASS: branch with another model keeps the original replies', flush=True)
            reply_more = page.locator('#messages [data-test-id="msg-assistant"]').last.get_by_role('button', name='More message actions')
            reply_more.press('Enter')
            page.get_by_role('button', name="Inspect this message's evidence").press('Enter')
            inspector = page.locator('#inspectorBody')
            expect(page.get_by_role('complementary', name='Inspector')).to_be_visible()
            expect(inspector.get_by_role('heading', name='Message', exact=True)).to_be_focused()
            expect(inspector).to_contain_text('Model tools')
            expect(inspector).to_contain_text('Skipped')
            first_text = inspector.locator('.insp-row').filter(has_text='First reply text from stream start')
            expect(first_text.locator('dt')).to_have_text('First reply text from stream start')
            expect(first_text.locator('strong')).to_have_text(re.compile(r'^[\d,]+ ms$'))
            expect(inspector.locator('.insp-row').filter(has_text='Reply time').locator('dd')).to_have_text(
                re.compile(r'^\d+\.\d s$')
            )
            page.keyboard.press('Escape')
            expect(inspector).to_be_hidden()
            expect(reply_more).to_be_focused()
            print('PASS: Inspector shows saved reply details and returns keyboard focus on Escape', flush=True)
            compare_models_route = '**/api/models'
            page.route(compare_models_route, lambda route: route.fulfill(json=[
                {'id': 'mock::first', 'name': 'Comparison first model', 'provider_label': 'Mock'},
                {'id': 'mock::second', 'name': 'Comparison second model', 'provider_label': 'Mock'},
            ]))
            page.locator('#messageInput').fill('/compare')
            page.locator('#messageInput').press('Enter')
            compare = page.locator('.compare-tab')
            expect(compare.get_by_role('combobox', name='Comparison model 2')).to_be_visible()
            second_model = compare.get_by_role('combobox', name='Comparison model 2')
            second_model.select_option('mock::first')
            expect(compare.get_by_role('button', name='Compare', exact=True)).to_be_disabled()
            second_model.select_option('mock::second')
            expect(compare.locator('[data-cmp-recipients]')).to_have_text('This prompt will be sent to Mock.')
            compare.get_by_role('textbox', name='Compare prompt').fill('Show the same prompt in both cards')
            with page.expect_request('**/api/compare/stream') as comparison_request:
                compare.get_by_role('button', name='Compare', exact=True).click()
            assert comparison_request.value.post_data_json['models'] == ['mock::first', 'mock::second']
            expect(compare.locator('[data-model="mock::first"]')).to_contain_text('Fixture reply from mock::first')
            expect(compare.locator('[data-model="mock::second"]')).to_contain_text('Fixture reply from mock::second')
            expect(compare.get_by_role('button', name='Pick winner')).to_have_count(2)
            page.unroute(compare_models_route)
            page.locator('#mainTab').click()
            print('PASS: Compare streams one prompt to two distinct, side-by-side model cards', flush=True)
            quote_prompt = page.locator('#messageInput')
            quote_prompt.fill('Keep this draft')
            page.locator('#messages [data-test-id="msg-assistant"]').last.get_by_role('button', name='More message actions').click()
            page.locator('#messages [data-test-id="msg-assistant"]').last.get_by_role('button', name='Quote in draft').click()
            expect(quote_prompt).to_have_value(re.compile(r'^Keep this draft\n\n> .*Smoke test reply', re.S))
            expect(quote_prompt).to_be_focused()
            quote_prompt.fill('')
            print('PASS: quoting a reply appends to the owning draft and returns focus', flush=True)
            last_reply = page.locator('#messages [data-test-id="msg-assistant"]').last
            last_reply.get_by_role('button', name='More message actions').click()
            last_reply.get_by_role('button', name='Edit labels').click()
            labels_dialog = page.get_by_role('dialog', name='Message labels')
            labels_dialog.get_by_role('checkbox', name='Pin message').check()
            labels_dialog.get_by_role('checkbox', name='Favorite message').check()
            labels_dialog.get_by_label('Tags').fill('reviewed, sample')
            labels_dialog.get_by_role('button', name='Save labels').click()
            expect(last_reply.locator('.message-labels')).to_have_text('PinnedFavoritereviewedsample')
            page.locator('#newChatBtn').click()
            page.locator(f'#chatHistory [data-chat-id="{active_path}"]').click()
            expect(last_reply.locator('.message-labels')).to_contain_text('reviewed')
            _open_chat_tools(page)
            page.locator('#chatFindBtn').press('Enter')
            pinned_find = page.get_by_role('dialog', name='Find in chat')
            pinned_find.get_by_role('combobox', name='Show').select_option('pinned')
            expect(pinned_find.get_by_role('listitem')).to_have_count(1)
            pinned_find.get_by_role('listitem').get_by_role('button').click()
            expect(last_reply).to_be_focused()
            print('PASS: message pins, favorites and tags survive a conversation reload', flush=True)
            message_id = last_reply.get_attribute('data-id')
            page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=frontend_url)
            share_trigger = page.locator(f'#chatHistory [data-chat-id="{active_path}"]').get_by_role('button', name='More actions')
            share_trigger.click()
            page.get_by_role('button', name='Share or export').click()
            sharing = page.get_by_role('dialog', name='Share conversation')
            expect(sharing.get_by_text(re.compile('Review it for personal'))).to_be_visible()
            sharing.get_by_role('button', name='Copy private link').click()
            expect(sharing.get_by_role('status').filter(has_text='Private link copied.')).to_be_visible()
            assert page.evaluate('navigator.clipboard.readText()') == f'{frontend_url}/#chat={active_path}'
            with page.expect_download() as chat_download:
                sharing.get_by_role('button', name='Download Markdown').click()
            assert 'Verify model tools are skipped' in chat_download.value.path().read_text(encoding='utf-8')
            with page.expect_download() as json_download:
                sharing.get_by_role('button', name='Download JSON').click()
            assert json_download.value.suggested_filename.endswith('.json')
            structured = json.loads(json_download.value.path().read_text(encoding='utf-8'))
            assert structured['format'] == 'sangam.chat' and structured['version'] == 1
            assert structured['conversation']['id'] == active_path
            assert any('Verify model tools are skipped' in item['content'] for item in structured['messages'])
            expect(sharing.get_by_role('button', name='Download JSON')).to_be_focused()
            sharing.get_by_role('button', name='Close', exact=True).click()
            expect(share_trigger).to_be_focused()
            print('PASS: Share warns about transcript privacy and exports through the authenticated API', flush=True)
            quote_prompt.fill('Keep the original draft while importing')
            quote_prompt.press('Control+p')
            import_palette = page.locator('#paletteInput')
            import_palette.fill('Import conversations')
            import_palette.press('Enter')
            import_dialog = page.get_by_role('dialog', name='Import conversation')
            import_file = import_dialog.get_by_label('Export file')
            import_button = import_dialog.get_by_role('button', name='Import conversation')
            import_file.set_input_files({'name': 'invalid.json', 'mimeType': 'application/json', 'buffer': b'{}'})
            expect(import_dialog.get_by_role('status')).to_contain_text('Choose a Sangam conversation JSON')
            expect(import_button).to_be_disabled()
            import_file.set_input_files({
                'name': json_download.value.suggested_filename, 'mimeType': 'application/json',
                'buffer': json_download.value.path().read_bytes(),
            })
            expect(import_dialog.get_by_role('status')).to_contain_text(f"{len(structured['messages'])} saved")
            with page.expect_response('**/api/chats/import') as import_response:
                import_button.press('Enter')
            assert import_response.value.status == 201
            restored_id = import_response.value.json()['id']
            assert restored_id != active_path
            restored_tab = page.locator('[data-tab-id="chat-workspace-1"]')
            restored_pane = page.locator('#tabbody-chat-workspace-1')
            expect(import_dialog).to_be_hidden()
            expect(restored_pane).to_contain_text('Verify model tools are skipped')
            expect(restored_tab).to_be_focused()
            expect(page.locator(f'#chatHistory [data-chat-id="{restored_id}"]')).to_be_visible()
            restored_tab.press('Delete')
            page.locator('#mainTab').click()
            expect(quote_prompt).to_have_value('Keep the original draft while importing')
            quote_prompt.fill('')
            print('PASS: importing an exported JSON file restores a separate Chat workspace and preserves the original draft', flush=True)
            verify_project_chat_sharing(page, backend_url)
            prompt = page.locator('#messages [data-test-id="msg-user"]').last
            prompt.get_by_role('button', name='Copy message', exact=True).click()
            prompt_more = prompt.get_by_role('button', name='More message actions')
            prompt_link = prompt.get_by_role('button', name='Copy message link')
            expect(prompt_link).to_be_hidden()
            prompt_more.press('Enter')
            expect(prompt_more).to_have_attribute('aria-expanded', 'true')
            expect(prompt_link).to_be_visible()
            prompt_link.press('Escape')
            expect(prompt_more).to_be_focused()
            expect(prompt_link).to_be_hidden()
            print('PASS: prompt actions use the keyboard-accessible More disclosure', flush=True)
            assert 'Verify model tools are skipped' in page.evaluate('navigator.clipboard.readText()')
            last_reply.get_by_role('button', name='More message actions').click()
            last_reply.get_by_role('button', name='Copy message link').click()
            expect(page.get_by_text('Message link copied', exact=True)).to_be_visible()
            message_link = page.evaluate('navigator.clipboard.readText()')
            assert message_link == f'{frontend_url}/#chat={active_path}&message={message_id}'
            linked_page = page.context.new_page()
            try:
                linked_page.route('**/*', route_local_only)
                linked_page.goto(message_link)
                linked_message = linked_page.locator(f'#messages [data-id="{message_id}"]')
                expect(linked_message).to_be_focused(timeout=30000)
                expect(linked_message).to_contain_text('Smoke test reply')
                linked_page.set_viewport_size({'width': 390, 'height': 844})
                linked_message.get_by_role('button', name='More message actions').click()
                linked_message.get_by_role('button', name="Inspect this message's evidence").click()
                linked_inspector = linked_page.locator('#inspectorPanel')
                expect(linked_inspector).to_be_visible()
                assert linked_inspector.bounding_box()['height'] <= 844 * 0.38
                linked_inspector.get_by_role('button', name='Close inspector').click()
                expect(linked_inspector).to_be_hidden()
            finally:
                linked_page.close()
            signed_out = browser.new_context(service_workers='block')
            try:
                signed_out.add_init_script(
                    f"localStorage.setItem('sangam-api-base', {json.dumps(backend_url + '/api')});")
                public_page = signed_out.new_page()
                public_page.route('**/*', route_local_only)
                public_page.goto(message_link)
                expect(public_page.locator('#authBegin')).to_be_visible(timeout=30000)
                public_page.locator('#authBegin').click()
                expect(public_page.locator('#authUsername')).to_be_visible(timeout=30000)
                expect(public_page.locator(f'#messages [data-id="{message_id}"]')).to_have_count(0)
                denied = public_page.request.get(f'{backend_url}/api/chats/{active_path}')
                assert denied.status in (401, 403)
            finally:
                signed_out.close()
            last_reply.get_by_role('button', name='More message actions').click()
            with page.expect_download() as download_event:
                last_reply.get_by_role('button', name='Download Markdown').click()
            download = download_event.value
            assert download.suggested_filename == f'sangam-message-{message_id}.md'
            assert 'Smoke test reply' in download.path().read_text(encoding='utf-8')
            print('PASS: private message links focus the saved reply and Markdown downloads its text', flush=True)
            last_reply.get_by_role('button', name='More message actions').click()
            document_route = f'/api/chats/{active_path}/messages/{message_id}/document'
            with page.expect_response(lambda response: response.url.endswith(document_route)
                                      and response.request.method == 'POST') as saved_doc:
                last_reply.get_by_role('button', name='Save as document').click()
            assert saved_doc.value.status == 200
            document_id = saved_doc.value.json()['id']
            doc_tab = page.locator('[data-tab-id^="feat-create.documents"][aria-selected="true"]')
            expect(doc_tab).to_be_visible()
            saved_doc_tab_id = doc_tab.get_attribute('data-tab-id')
            expect(page.locator('.tool-tab-body:not(.hidden) #ceContent')).to_have_value(re.compile('Smoke test reply'))
            page.locator('#mainTab').click()
            assert last_reply.get_attribute('data-id') == message_id
            assert document_id.startswith('art-')
            doc_tab = page.locator(f'[data-tab-id="{saved_doc_tab_id}"]')
            # Tight tabs hide the inactive close (it would cover the
            # label); activate first, then its close is shown.
            doc_tab.click()
            doc_tab.get_by_role('button', name=re.compile('Close Documents')).click()
            page.locator('#newChatBtn').click()
            page.locator(f'#chatHistory [data-chat-id="{active_path}"]').click()
            last_reply.get_by_role('button', name='More message actions').click()
            with page.expect_response(lambda response: response.url.endswith(document_route)
                                      and response.request.method == 'POST') as reopened_doc:
                last_reply.get_by_role('button', name='Save as document').press('Enter')
            assert reopened_doc.value.json() == saved_doc.value.json()
            reopened_tab = page.locator('[data-tab-id^="feat-create.documents"][aria-selected="true"]')
            expect(reopened_tab).to_be_focused()
            reopened_tab.press('Delete')
            page.locator('#mainTab').click()
            print('PASS: a saved reply reopens the same Documents artifact after reloading the conversation', flush=True)
            history_item = page.locator(f'#chatHistory [data-chat-id="{active_path}"]')
            history_item.get_by_role('button', name='More actions').click()
            page.get_by_role('button', name='Open in new Chat tab').press('Enter')
            saving_tab = page.locator('[data-tab-id="chat-workspace-1"]')
            saving_pane = page.locator('#tabbody-chat-workspace-1')
            saving_reply = saving_pane.locator(f'.msg[data-id="{message_id}"]')
            document_pattern = f'**{document_route}'
            held_requests = []

            def hold_document_request(route):
                if route.request.method == 'POST':
                    held_requests.append(route)
                else:
                    route.continue_()

            # REF-9 (D-REF-20): the close confirm is the styled
            # overlay now — its text is appended to close_messages
            # directly below, not via a dialog handler.
            close_messages = []

            page.route(document_pattern, hold_document_request)
            try:
                saving_reply.get_by_role('button', name='More message actions').click()
                with page.expect_request(lambda request: request.url.endswith(document_route)
                                         and request.method == 'POST'):
                    saving_reply.get_by_role('button', name='Save as document').press('Enter')
                expect(saving_pane).to_have_attribute('data-workspace-pending-action', '')
                # REF-9 (D-REF-20): workspace closes confirm through
                # the styled overlay — Cancel keeps the tab, Close closes it.
                saving_tab.press('Delete')
                expect(overlay).to_be_visible()
                close_messages.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                expect(saving_tab).to_be_visible()
                saving_tab.press('Delete')
                expect(overlay).to_be_visible()
                close_messages.append(overlay.inner_text())
                overlay.get_by_role('button', name='Close').click()
                expect(saving_tab).to_have_count(0)
                # REF-9: the overlay text carries the title too, so
                # assert containment on both close attempts, not equality.
                assert len(close_messages) == 2 and all(
                    'Leave submitted server requests running and close this workspace?' in m
                    for m in close_messages)
                assert len(held_requests) == 1
                with page.expect_response(lambda response: response.url.endswith(document_route)
                                          and response.request.method == 'POST') as completed_save:
                    held_requests.pop().continue_()
                assert completed_save.value.json() == saved_doc.value.json()
                expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
                expect(page.locator('[data-tab-id^="feat-create.documents"][aria-selected="true"]')).to_have_count(0)
            finally:
                for route in held_requests:
                    route.continue_()
                page.unroute(document_pattern, hold_document_request)
            print('PASS: Chat close warns about a submitted document save and leaves the save running without taking focus', flush=True)
            turns_before_failure = page.locator('#messages [data-test-id="msg-user"]').count()
            failed_turn = page.locator('#chatFailedTurnBtn')
            page.locator('#messageInput').fill('Simulate provider rate limit')
            page.locator('#sendBtn').click()
            expect(page.locator('#errorState')).to_be_visible()
            expect(page.locator('#stopBtn')).to_be_hidden()
            failed_turn.press('Enter')
            failed_inspector = page.get_by_role('complementary', name='Inspector')
            expect(failed_inspector.get_by_role('heading', name='Failed follow-up')).to_be_focused()
            expect(failed_inspector).to_contain_text('Provider request limit reached')
            page.keyboard.press('Escape')
            expect(failed_turn).to_be_focused()
            failed_prompt = page.locator('#messages [data-test-id="msg-user"]').last
            failed_prompt.get_by_role('button', name='Edit message').click()
            editor = failed_prompt.get_by_role('textbox', name='Edit message')
            editor.fill('Corrected follow-up')
            with page.expect_request(stream_route) as edited_retry:
                editor.press('Enter')
            edited_request = edited_retry.value.post_data_json
            assert edited_request['chat_id'] == active_path
            assert edited_request['regenerate'] is False
            assert re.fullmatch('[a-f0-9]{12}', edited_request['retry_attempt_id'])
            assert edited_request['messages'][-1]['content'] == 'Corrected follow-up'
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Corrected follow-up')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.locator('#newChatBtn').click()
            page.locator(f'#chatHistory [data-chat-id="{active_path}"]').click()
            expect(page.locator('#messages [data-test-id="msg-user"]')).to_have_count(turns_before_failure + 1)
            expect(page.locator('#messages [data-test-id="msg-user"]').last).to_contain_text('Corrected follow-up')
            expect(page.locator('#messages')).not_to_contain_text('Simulate provider rate limit')
            expect(failed_turn).to_be_hidden()
            print('PASS: editing an unsaved failed follow-up resends once in the same conversation', flush=True)
            # A lingering "Closed …" toast sits over the tab picker and
            # hover-pauses; let it clear before clicking through it.
            expect(page.locator('#toastContainer [data-test-id="toast"]')).to_have_count(0, timeout=15000)
            for _ in range(2):
                page.locator('#tabAdd').click()
                page.get_by_role('button', name='New Chat tab').click()
            alpha = page.locator('#tabbody-chat-workspace-1')
            beta = page.locator('#tabbody-chat-workspace-2')
            alpha_tab = page.locator('[data-tab-id="chat-workspace-1"]')
            beta_tab = page.locator('[data-tab-id="chat-workspace-2"]')
            beta_tab.press('Shift+F10')
            page.get_by_role('menuitem', name='Show Chat (2) beside current tab').press('Enter')
            expect(alpha).to_have_attribute('data-split-pane', 'secondary')
            expect(beta).to_have_attribute('data-split-pane', 'primary')
            alpha_prompt = alpha.get_by_role('textbox', name='Message Sangam')
            beta_prompt = beta.get_by_role('textbox', name='Message Sangam')
            expect(alpha.get_by_role('button', name=re.compile('^Model:'))).to_be_enabled()
            expect(beta.get_by_role('button', name=re.compile('^Model:'))).to_be_enabled()
            alpha_prompt.fill('Interrupt this smoke reply in Alpha')
            beta_prompt.fill('Parallel Beta smoke prompt')
            # PPT slides 11-15: Mode lives inside the pane's More.
            _open_composer_more(beta)
            beta.locator('[data-chat-field="chatWorkspaceMode"]').select_option('analyze')
            beta.get_by_role('button', name=re.compile(r'^More message options')).click()
            expect(alpha.locator('[data-chat-field="chatWorkspaceMode"]')).to_have_value('chat')
            beta_prompt.press('Control+m')
            expect(beta.get_by_role('button', name=re.compile('^Model:'))).to_be_focused()
            beta_prompt.press('Control+p')
            page.locator('#paletteInput').fill('Switch model')
            page.locator('#paletteInput').press('Enter')
            beta_picker = beta.get_by_role('dialog', name='Choose a model')
            expect(beta_picker.get_by_role('searchbox', name='Search models')).to_be_focused()
            beta_picker.get_by_role('searchbox', name='Search models').press('Escape')
            expect(beta.get_by_role('button', name=re.compile('^Model:'))).to_be_focused()
            beta_prompt.press('Alt+w')
            _open_composer_more(alpha)
            _open_composer_more(beta)
            expect(beta.get_by_role('checkbox', name='Search web for next reply')).to_be_checked()
            expect(alpha.get_by_role('checkbox', name='Search web for next reply')).not_to_be_checked()
            beta_prompt.press('Alt+w')
            beta_prompt.fill('Parallel Beta smoke prompt /search')
            expect(beta.get_by_role('listbox', name='Slash commands')).to_contain_text('Search the web')
            beta_prompt.press('Enter')
            expect(beta_prompt).to_have_value('Parallel Beta smoke prompt ')
            expect(beta.get_by_role('checkbox', name='Search web for next reply')).to_be_checked()
            expect(alpha.get_by_role('checkbox', name='Search web for next reply')).not_to_be_checked()
            expect(alpha.get_by_role('listbox', name='Slash commands')).to_be_hidden()
            beta_prompt.fill('Parallel Beta smoke prompt')
            beta_tune = beta.locator('[data-chat-field="chatWorkspaceTune"]')
            beta_tune.get_by_role('button', name='Tune').click()
            expect(beta_tune.get_by_role('group', name='Generation tuning')).to_be_visible()
            limit = beta_tune.get_by_label('Longest reply (max tokens)')
            expect(limit).to_have_accessible_description(re.compile('shorter cap leaves more room'))
            limit.fill('1024')
            beta_tune.get_by_label('Output style').select_option('concise')
            beta_tune.locator('[data-tune="temperature"]').evaluate('''(slider) => {
                slider.value = '0.4';
                slider.dispatchEvent(new Event('input', {bubbles:true}));
            }''')
            expect(beta_tune.get_by_label('Thinking depth (reasoning effort)')).to_be_hidden()
            expect(beta_tune.get_by_label('Nucleus sampling (top-p)')).to_be_hidden()
            beta_tune.get_by_text('Saved presets', exact=True).click()
            beta_tune.get_by_label('Preset name').fill('Pane settings')
            beta_tune.get_by_role('button', name='Save current').click()
            # FIN-6 (D-FIN-6-1): scope to the presets panel — the Tune
            # panel also carries the REF-4 divergence status, so the
            # unscoped role lookup is ambiguous when values diverge.
            expect(beta_tune.locator('.tune-presets').get_by_role('status')).to_have_text('Saved Pane settings.')
            limit.fill('2048')
            beta_tune.get_by_role('button', name='Apply').click()
            expect(limit).to_have_value('1024')
            alpha_tune = alpha.locator('[data-chat-field="chatWorkspaceTune"]')
            _open_composer_more(alpha)  # beta clicks closed alpha's More
            alpha_tune.get_by_role('button', name='Tune').click()
            expect(alpha_tune.get_by_label('Longest reply (max tokens)')).to_have_value('')
            alpha_tune.get_by_text('Saved presets', exact=True).click()
            alpha_tune.get_by_label('Saved preset').select_option(label='Pane settings')
            alpha_tune.get_by_role('button', name='Remove').click()
            expect(alpha_tune.locator('.tune-presets').get_by_role('status')).to_have_text('Preset removed.')
            alpha_tune.get_by_role('button', name='Reset to defaults').click()
            expect(alpha_tune.get_by_role('checkbox', name='Use provider temperature')).not_to_be_checked()
            expect(alpha_tune.get_by_role('slider', name='Creativity (temperature)')).to_be_enabled()
            expect(alpha_tune.get_by_role('slider', name='Creativity (temperature)')).to_have_value('0.7')
            alpha_tune.get_by_role('button', name='Tune').press('Escape')
            expect(alpha_tab).to_have_attribute('data-unsaved-workspace', '')
            expect(beta_tab).to_have_attribute('data-unsaved-workspace', '')
            with page.expect_request(stream_route) as alpha_request:
                alpha.get_by_role('button', name='Send message').click()
            # FIN-6 (D-FIN-6-4): Reset to defaults restores the Settings
            # default temperature (0.7, REF-4 M-P33) — not provider
            # automatic (None), which is what the old reset did.
            assert alpha_request.value.post_data_json['temperature'] == 0.7
            assert alpha_request.value.post_data_json['max_tokens'] is None
            assert 'task_mode' not in alpha_request.value.post_data_json
            expect(alpha.locator('[data-test-id="assistant-response"]')).to_contain_text('Smoke test reply')
            with page.expect_request(stream_route) as parallel_request:
                beta.get_by_role('button', name='Send message').click()
            assert parallel_request.value.post_data_json['web_search'] is True
            assert parallel_request.value.post_data_json['max_tokens'] == 1024
            assert parallel_request.value.post_data_json['temperature'] == 0.4
            assert parallel_request.value.post_data_json['output_style'] == 'concise'
            assert parallel_request.value.post_data_json['reasoning_effort'] is None
            assert parallel_request.value.post_data_json['task_mode'] == 'analyze'
            _open_composer_more(beta)  # P51-FIX: sending closed the menu
            expect(beta.get_by_role('checkbox', name='Search web for next reply')).not_to_be_checked()
            alpha.get_by_role('button', name='Stop generating').click()
            expect(alpha.get_by_role('button', name='Continue reply')).to_be_visible()
            expect(beta.locator('[data-test-id="assistant-response"]')).to_contain_text('Parallel Beta smoke prompt')
            expect(beta.get_by_role('button', name='Stop generating')).to_be_hidden(timeout=30000)
            alpha_prompt.fill('Keep this Alpha draft')
            with page.expect_request(stream_route) as parallel_regeneration:
                beta_prompt.press('Control+Shift+r')
            parallel_body = parallel_regeneration.value.post_data_json
            assert parallel_body['messages'][-1]['content'] == 'Parallel Beta smoke prompt'
            assert parallel_body['replace_response_id']
            expect(beta.get_by_role('button', name='Stop generating')).to_be_hidden(timeout=30000)
            expect(alpha_prompt).to_have_value('Keep this Alpha draft')
            alpha_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(alpha_prompt).to_have_value('Keep this Alpha draft')
            alpha_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(alpha).to_have_count(0)
            expect(beta.locator('[data-test-id="assistant-response"]')).to_contain_text('Parallel Beta smoke prompt')
            saved_beta = page.locator('#chatHistory [data-test-id="chat-item"]').filter(
                has=page.get_by_text('Parallel Beta smoke prompt', exact=True))
            saved_beta.click()
            expect(beta_tab).to_have_attribute('aria-selected', 'true')
            # FIN-6 (D-FIN-6-2): the "+" picker toggles moved to Settings ›
            # Privacy & Data in REF-4 (M-P34); drive the same exported
            # setters the Settings checkboxes call. Memory was off (the old
            # picker item read "Remember open workspaces: Off").
            assert _workspace_memory_enabled(page) is False
            _set_workspace_memory(page, True)
            _set_chat_draft_recovery(page, True)
            page.locator('#tabAdd').click()
            page.get_by_role('button', name='New Chat tab').click()
            unavailable_model = 'mock::unavailable-after-reload'
            page.evaluate('''async id => {
                const {getModels, setModels, getProviders, setProviders} = await import('/js/core/state.js');
                setProviders([...getProviders(), {id:'fixture', label:'Fixture provider', state:'online'}]);
                setModels([...getModels(), {id, name:'Temporary Alpha model', provider:'fixture',
                    capabilities:{reasoning:true, reasoning_efforts:[], vision:true}}]);
            }''', unavailable_model)
            alpha_picker = alpha.get_by_role('button', name=re.compile('^Model:'))
            alpha_picker.press('Enter')
            alpha_catalog = alpha.get_by_role('dialog', name='Choose a model')
            alpha_search = alpha_catalog.get_by_role('searchbox', name='Search models')
            expect(alpha_search).to_be_focused()
            alpha_search.fill('fixture temporary vision')
            alpha_choice = alpha_catalog.get_by_role('button', name=re.compile('Temporary Alpha model'))
            assert 'can: reasoning, vision' in (
                alpha_choice.get_attribute('aria-label') or '').lower()
            expect(alpha_choice.get_by_role('img', name='Key linked')).to_be_visible()
            alpha_search.press('Enter')
            expect(alpha_catalog).to_have_count(0)
            expect(alpha_picker).to_have_attribute('data-model-id', unavailable_model)
            expect(alpha_picker).to_be_focused()
            expect(beta.locator('[data-chat-field="chatWorkspaceModel"]')).to_have_attribute(
                'data-model-id', 'mock::smoke-test')
            # PPT slides 11-15: Tune lives inside the pane's More.
            _open_composer_more(alpha)
            alpha.get_by_role('button', name='Tune').click()
            expect(alpha.get_by_role('combobox', name='Thinking depth (reasoning effort)')).to_be_hidden()
            alpha.get_by_role('button', name='Tune').press('Escape')
            alpha_prompt.fill('Recover blank Alpha draft')
            beta_tab.click()
            beta_prompt.fill('Recover saved Beta draft')
            reload_dialogs = []

            def accept_reload(dialog):
                reload_dialogs.append(dialog.type)
                dialog.accept()

            page.on('dialog', accept_reload)
            page.reload()
            expect(beta_tab).to_have_attribute('aria-selected', 'true', timeout=30000)
            page.remove_listener('dialog', accept_reload)
            assert reload_dialogs == []
            expect(beta.locator('[data-test-id="assistant-response"]')).to_contain_text('Parallel Beta smoke prompt', timeout=30000)
            expect(beta_prompt).to_have_value('Recover saved Beta draft')
            expect(beta.get_by_role('button', name=re.compile('^Model:'))).to_have_attribute(
                'data-model-id', 'mock::smoke-test')
            expect(beta.locator('[data-chat-field="chatWorkspaceMode"]')).to_have_value('analyze')
            beta_tab.press('Shift+F10')
            page.get_by_role('menuitem', name='Duplicate Chat tab').press('Enter')
            copy_tab = page.locator('[data-tab-id="chat-workspace-3"]')
            copy_pane = page.locator('#tabbody-chat-workspace-3')
            expect(copy_tab).to_be_focused()
            expect(copy_pane.locator('[data-test-id="assistant-response"]')).to_contain_text('Parallel Beta smoke prompt')
            expect(copy_pane.get_by_role('button', name=re.compile('^Model:'))).to_have_attribute(
                'data-model-id', 'mock::smoke-test')
            expect(copy_pane.locator('[data-chat-field="chatWorkspaceMode"]')).to_have_value('analyze')
            expect(copy_pane.get_by_role('textbox', name='Message Sangam')).to_have_value('')
            copy_pane.get_by_role('textbox', name='Message Sangam').fill('A prompt saved from another view')
            with page.expect_request(stream_route) as copy_request:
                copy_pane.get_by_role('button', name='Send message').click()
            assert copy_request.value.post_data_json['chat_id'] == parallel_body['chat_id']
            assert copy_request.value.post_data_json['temperature'] == 0.4
            assert copy_request.value.post_data_json['max_tokens'] == 1024
            assert copy_request.value.post_data_json['output_style'] == 'concise'
            expect(copy_pane.get_by_role('button', name='Stop generating')).to_be_hidden(timeout=30000)
            updated_revision = page.evaluate('''async (chatId) => {
                const {apiFetch} = await import('/js/shared/http.js');
                return (await (await apiFetch('/chats/' + chatId)).json()).history_revision;
            }''', parallel_body['chat_id'])
            assert updated_revision
            copy_tab.press('Delete')
            beta_tab.click()
            beta.get_by_role('button', name='Send message').click()
            load_latest = beta.get_by_role('button', name='Load latest conversation')
            expect(load_latest).to_be_visible()
            expect(beta_prompt).to_have_value('Recover saved Beta draft')
            load_latest.click()
            expect(beta.locator('[data-test-id="assistant-response"]').last).to_contain_text('A prompt saved from another view')
            expect(beta_prompt).to_have_value('Recover saved Beta draft')
            with page.expect_request(stream_route) as refreshed_request:
                beta.get_by_role('button', name='Send message').click()
            assert refreshed_request.value.post_data_json['expected_history_revision'] == updated_revision
            assert refreshed_request.value.post_data_json['max_tokens'] == 1024
            assert refreshed_request.value.post_data_json['temperature'] == 0.4
            assert refreshed_request.value.post_data_json['output_style'] == 'concise'
            assert refreshed_request.value.post_data_json['task_mode'] == 'analyze'
            expect(beta.locator('[data-test-id="assistant-response"]').last).to_contain_text('Recover saved Beta draft', timeout=30000)
            expect(beta.get_by_role('button', name='Stop generating')).to_be_hidden(timeout=30000)
            beta_prompt.fill('Discard this Beta draft')
            print('PASS: two tabs can open one conversation and reload changed history without losing the draft', flush=True)
            expect(alpha).to_have_count(0)
            expect(alpha_tab).to_have_attribute('data-unsaved-workspace', '')
            dismissed_close = []

            # REF-9 (D-REF-20): workspace closes confirm through the
            # styled overlay — Cancel keeps the tab. The overlay text
            # carries the title too, so assert containment, not equality.
            alpha_tab.focus()
            expect(alpha_tab).to_be_focused()
            alpha_tab.press('Delete')
            expect(overlay).to_be_visible()
            dismissed_close.append(overlay.inner_text())
            overlay.get_by_role('button', name='Cancel').click()
            assert len(dismissed_close) == 1 and 'Discard unsaved workspace changes and close this workspace?' in dismissed_close[0]
            expect(alpha_tab).to_have_count(1)
            alpha_tab.click()
            expect(alpha_prompt).to_have_value('Recover blank Alpha draft')
            alpha_model = alpha.get_by_role('button', name=re.compile('^Model: Unavailable: '))
            expect(alpha_model).to_have_attribute('data-model-id', unavailable_model)
            alpha_model.press('Enter')
            expect(alpha_catalog.get_by_role('searchbox', name='Search models')).to_be_visible()
            alpha_catalog.get_by_role('searchbox', name='Search models').press('Escape')
            expect(alpha_model).to_be_focused()
            # Q1-CALM: send stays clickable with an unavailable model —
            # clicking explains plainly and keeps the draft (asserted next).
            expect(alpha.get_by_role('button', name='Send message')).to_be_enabled()
            expect(alpha_prompt).to_have_value('Recover blank Alpha draft')
            accepted_close = []

            alpha_tab.focus()
            expect(alpha_tab).to_be_focused()
            alpha_tab.press('Delete')
            expect(overlay).to_be_visible()
            accepted_close.append(overlay.inner_text())
            overlay.get_by_role('button', name='Close').click()
            assert len(accepted_close) == 1 and 'Discard unsaved workspace changes and close this workspace?' in accepted_close[0]
            expect(alpha_tab).to_have_count(0)
            # FIN-6 (D-FIN-6-2): same REF-4 move as block A — both toggles
            # go back off (memory was on, chat recovery was on).
            _set_chat_draft_recovery(page, False)
            _set_workspace_memory(page, False)
            page.locator('#tabAdd').click()
            page.get_by_role('button', name='New Chat tab').click()
            expect(alpha_prompt).to_have_value('')
            alpha_tab.press('Delete')
            beta_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(beta).to_have_count(0)
            print('PASS: independent Chat streams, saved and blank draft recovery, and discard on close', flush=True)
            print('PASS: Additional Chat searches model capabilities and keeps unavailable saved selections isolated', flush=True)
            # D-SB-12: the rail is gone — Library opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Library')
            page.locator('#paletteInput').press('Enter')
            page.keyboard.press('Control+k')
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
            expect(page.locator('#messages')).to_be_empty()
            print('PASS: the New Chat shortcut opens the pinned Chat tab from another workspace', flush=True)
            composer = page.locator('#messageInput')
            for prompt, advice in (
                ('Simulate provider rate limit', 'Wait at least 17 seconds before retrying.'),
                ('Simulate provider quota limit', 'it may be out of credits. Check your API account balance and limits, or pick another model.'),
            ):
                composer.fill(prompt)
                page.locator('#sendBtn').click()
                provider_error = page.locator('#errorState')
                expect(provider_error).to_contain_text(advice)
                expect(provider_error).not_to_contain_text('fixture-private-account-identifier')
                expect(provider_error.locator('.error-detail')).to_have_text('')
                expect(page.locator('#stopBtn')).to_be_hidden()
                page.keyboard.press('Control+k')
                expect(page.locator('#messages')).to_be_empty()
                expect(failed_turn).to_be_visible()
                failed_turn.press('Enter')
                expect(failed_inspector.get_by_role('heading', name='Failed first turn')).to_be_focused()
                expect(failed_inspector).not_to_contain_text('fixture-private-account-identifier')
                expect(failed_inspector).to_contain_text(
                    'Provider request limit reached' if 'rate limit' in prompt else 'Provider usage or billing limit reached')
                page.keyboard.press('Escape')
                expect(failed_turn).to_be_focused()
            print('PASS: Chat can inspect a durable failed first turn without saving its prompt', flush=True)
            print('PASS: Provider throttling and quota show distinct recovery steps without upstream details', flush=True)
            composer.fill('Interrupt this smoke reply')
            page.locator('#sendBtn').click()
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Smoke test reply')
            composer.fill('An unsent draft during continuation')
            # SG-0429: Stop must abort the in-flight stream request
            # itself (the server-side fixture stalls this stream for
            # 30s after the first chunk), not merely hide the button.
            with page.expect_event('requestfailed') as aborted:
                page.locator('#stopBtn').click()
            assert aborted.value.url.endswith('/api/chat/stream'), aborted.value.url
            continue_reply = page.get_by_role('button', name='Continue reply')
            expect(continue_reply).to_be_visible()
            assert page.evaluate('''async () => (await import('/js/core/state.js')).getActiveChatId()''') is None
            stream_route = '**/api/chat/stream'
            page.route(stream_route, lambda route: route.fulfill(status=503, json={'detail': 'Test interruption'}))
            continue_reply.click()
            expect(page.locator('#errorState')).to_be_visible()
            expect(continue_reply).to_be_visible()
            expect(composer).to_have_value('An unsent draft during continuation')
            page.unroute(stream_route)
            with page.expect_request(lambda request: request.method == 'POST'
                                     and request.url.endswith('/api/chat/stream')) as continuation:
                page.locator('#retryBtn').click()
            request = continuation.value.post_data_json
            assert request['chat_id'] is None and request['resume_prefix'].startswith('Smoke test reply')
            assert request['messages'] == [{'role': 'user', 'content': 'Interrupt this smoke reply'}]
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            expect(continue_reply).to_have_count(0)
            expect(composer).to_have_value('An unsent draft during continuation')
            persisted = page.evaluate('''async () => {
                const {getActiveChatId} = await import('/js/core/state.js');
                const {apiFetch} = await import('/js/shared/http.js');
                const chat = await (await apiFetch(`/chats/${getActiveChatId()}`)).json();
                const chats = await (await apiFetch('/chats')).json();
                return {messages: chat.messages, matching: chats.filter(({title}) => title === chat.title).length};
            }''')
            assert persisted['matching'] == 1
            messages = persisted['messages']
            assert [message['role'] for message in messages] == ['user', 'assistant']
            assert messages[1]['content'].startswith('Smoke test reply')
            assert 'Continue the previous response' in messages[1]['content']
            oversized = page.evaluate('''async (model) => {
                const {apiFetch} = await import('/js/shared/http.js');
                const response = await apiFetch('/chat/stream', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({model, messages: [{role: 'user', content: 'Oversized continuation'}],
                                          resume_prefix: 'partial text '.repeat(7000)}),
                });
                const stream = await response.text();
                const chats = await (await apiFetch('/chats')).json();
                return {stream, orphan: chats.some(({title}) => title === 'Oversized continuation')};
            }''', request['model'])
            assert 'too long for that model' in oversized['stream']
            assert not oversized['orphan']
            composer.fill('')
            page.locator('#newChatBtn').click()
            expect(page.locator('#welcomeScreen')).to_be_visible()
            print('PASS: stopped first reply continues and persists one turn while retaining the draft', flush=True)
            broken_frames = [
                {'type': 'message_start', 'sequence': 0},
                {'type': 'text_start', 'sequence': 1},
                {'type': 'text_delta', 'sequence': 2, 'content': 'Fixture reply prefix'},
                {'type': 'text_delta', 'sequence': 4, 'content': 'Unreliable later fragment'},
                {'type': 'text_end', 'sequence': 5},
                {'type': 'message_end', 'sequence': 6},
            ]
            broken_stream = ''.join(f'event: response_event\ndata: {json.dumps(frame)}\n\n' for frame in broken_frames)
            analytics_flag = """async (enabled) => {
                const {apiPost} = await import('/js/shared/http.js');
                const {initAnalytics} = await import('/js/features/analytics/analytics.js');
                const res = await apiPost('/features/analytics', {enabled});
                // OPT-10: seed the OPT-8 shared features cache from the
                // toggle response (as the UI toggle does) before asking
                // initAnalytics(), which reads the cached map.
                const { updateFeaturesCache } = await import('/js/shared/features.js');
                updateFeaturesCache((await res.json()).features);
                return initAnalytics();
            }"""
            assert page.evaluate(analytics_flag, True)
            analytics_preference = """async (enabled) => {
                const {setSetting} = await import('/js/shared/settings_store.js');
                setSetting('analyticsOptIn', enabled);
            }"""
            with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                      and response.request.method == 'PUT') as stream_opt_in:
                page.evaluate(analytics_preference, True)
            assert stream_opt_in.value.ok
            page.wait_for_function('''async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                const {settings} = await (await apiFetch('/user/settings')).json();
                return settings.analyticsOptIn === true;
            }''')
            page.route(stream_route, lambda route: route.fulfill(content_type='text/event-stream', body=broken_stream))
            composer.fill('Check an interrupted reply prefix')
            with page.expect_response('**/api/analytics/chat-stream') as health_report:
                page.locator('#sendBtn').click()
            assert health_report.value.status == 204
            measurement = health_report.value.request.post_data_json
            assert measurement['missing_events'] == 1
            assert 0 <= measurement['slow_render_updates'] <= measurement['render_updates']
            assert measurement['render_updates'] > 0
            assert 0 <= measurement['delayed_frames'] <= measurement['frame_samples'] <= measurement['render_updates']
            assert set(measurement) == {
                'missing_events', 'render_updates', 'slow_render_updates', 'frame_samples', 'delayed_frames',
            }
            assert page.evaluate("""async () => {
                const {apiFetch} = await import('/js/shared/http.js');
                const stats = await (await apiFetch('/analytics/stats')).json();
                return stats.stream_health.missing_events === 3
                    && stats.stream_health.streams_with_gaps === 2;
            }""")
            with page.expect_response(lambda response: response.url.endswith('/api/user/settings')
                                      and response.request.method == 'PUT') as stream_opt_out:
                page.evaluate(analytics_preference, False)
            assert stream_opt_out.value.ok
            assert not page.evaluate(analytics_flag, False)
            print('PASS: Chat reports observed sequence gaps and visible update counts for opted-in accounts', flush=True)
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_have_text('Fixture reply prefix')
            expect(page.locator('#messages')).to_contain_text('Response interrupted')
            expect(continue_reply).to_be_visible()
            page.locator('#messages [data-test-id="msg-assistant"]').get_by_role('button', name='More message actions').press('Enter')
            page.get_by_role('button', name="Inspect this message's evidence").press('Enter')
            expect(inspector.locator('.insp-row').filter(has_text='Status').locator('dd')).to_have_text('Response interrupted')
            page.unroute(stream_route)
            with page.expect_request(stream_route) as prefix_continuation:
                continue_reply.click()
            assert prefix_continuation.value.post_data_json['resume_prefix'] == 'Fixture reply prefix'
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            expect(continue_reply).to_have_count(0)
            expect(inspector.get_by_role('heading', name='Message', exact=True)).to_have_count(0)
            expect(inspector).not_to_contain_text('Fixture reply prefix')
            _close_inspector(page)
            print('PASS: Inspector drops interrupted reply details after a completed continuation', flush=True)
            page.locator('#newChatBtn').click()
            expect(page.locator('#welcomeScreen')).to_be_visible()

            saved_prompt = 'Find this saved reply after a streamed event went missing'
            saved_wire = page.evaluate('''async (prompt) => {
                const {getSelectedModel} = await import('/js/core/state.js');
                const {apiPost} = await import('/js/shared/http.js');
                const reply = await apiPost('/chat/stream', {
                    model: getSelectedModel().id, messages: [{role: 'user', content: prompt}],
                });
                return reply.text();
            }''', saved_prompt)
            frames = saved_wire.split('\n\n')
            remaining = [frame for frame in frames if not (
                frame.startswith('event: response_event\n')
                and json.loads(frame.split('data: ', 1)[1])['type'] == 'text_end'
            )]
            assert len(remaining) < len(frames)
            assert 'event: chat_history_revision' in saved_wire
            receipt_without_end = '\n\n'.join(frame for frame in remaining if frame.strip() != 'data: [DONE]')
            page.route(stream_route, lambda route: route.fulfill(
                content_type='text/event-stream', body=receipt_without_end,
            ))
            composer.fill(saved_prompt)
            page.locator('#sendBtn').click()
            load_saved = page.get_by_role('button', name='Load latest conversation')
            expect(load_saved).to_be_visible(timeout=30000)
            page.unroute(stream_route)
            expect(continue_reply).to_have_count(0)
            load_saved.click()
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Smoke test reply')
            page.locator('#newChatBtn').click()
            print('PASS: missing streamed events preserve an unsaved prefix or reload the complete saved reply', flush=True)
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open overview')
            page.locator('#paletteInput').press('Enter')
            expect(page.locator('#toolView')).to_contain_text('Pick up where you left off')
            expect(page.locator('[data-tab-id="tool-home"]')).to_contain_text('Overview')
            page.locator('.tab-active .tab-close').click()
            print('PASS: overview remains accessible through the command palette without Home navigation', flush=True)
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Agent teams')
            page.locator('#paletteInput').press('Enter')
            teams = page.locator('[id="tabbody-tool-work"]')
            expect(teams.locator('[data-agentsub="teams"]')).to_have_attribute('aria-selected', 'true')
            expect(teams.get_by_role('combobox', name='Team')).to_be_enabled()
            team_tab = page.locator('[data-tab-id="tool-work"]')
            team_task = teams.get_by_role('textbox', name='Team task')
            team_task.fill('Keep this team task')
            expect(team_tab).to_have_attribute('data-unsaved-workspace', '')
            # REF-9 (D-REF-20): the workspace-close confirm is the
            # styled overlay — Cancel keeps the team task.
            page.locator('.tab-active .tab-close').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(team_task).to_have_value('Keep this team task')
            team_run_route = '**/api/teams/run/stream'
            pending_team_runs = []
            page.route(team_run_route, _route_collector(pending_team_runs))
            team_run = teams.get_by_role('button', name='Run team')
            with page.expect_request(team_run_route):
                team_run.click()
            team_task.fill('A newer team task')
            completed_team_stream = 'data: {"type":"team_done"}\n\n'
            for _ in range(100):
                if len(pending_team_runs) >= 1:
                    break
                page.wait_for_timeout(50)
            pending_team_runs[0].fulfill(content_type='text/event-stream', body=completed_team_stream)
            expect(team_run).to_be_visible()
            expect(team_tab).to_have_attribute('data-unsaved-workspace', '')
            with page.expect_request(team_run_route):
                team_run.click()
            for _ in range(100):
                if len(pending_team_runs) >= 2:
                    break
                page.wait_for_timeout(50)
            pending_team_runs[1].fulfill(content_type='text/event-stream', body=completed_team_stream)
            expect(team_tab).not_to_have_attribute('data-unsaved-workspace', '')
            page.unroute(team_run_route)
            team_choice = teams.get_by_role('combobox', name='Team')
            team_choice.select_option('research')
            team_task.fill('Exercise specialist retry in smoke')
            team_run.click()
            researcher = teams.locator('[data-agent="researcher"]')
            expect(researcher.get_by_role('status')).to_have_text('failed')
            expect(researcher).to_contain_text('Partial specialist observation')
            expect(team_run).to_be_visible()
            retry_agent_route = '**/api/teams/retry-agent'
            retry_requests = []
            page.route(retry_agent_route, _route_collector(retry_requests))
            try:
                with page.expect_request(retry_agent_route) as specialist_request:
                    researcher.get_by_role('button', name='Retry').click()
                assert specialist_request.value.post_data_json['task'] == 'Exercise specialist retry in smoke'
                expect(teams.locator('#teamsResults')).to_have_attribute('data-workspace-pending-action', '')
                team_warnings = []

                # REF-9 (D-REF-20): workspace closes confirm through
                # the styled overlay — Cancel keeps the tab open.
                team_tab.press('Delete')
                expect(overlay).to_be_visible()
                team_warnings.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert 'submitted server requests running' in team_warnings[0]
                with page.expect_response(retry_agent_route) as specialist_response:
                    retry_requests[0].continue_()
                assert specialist_response.value.ok, specialist_response.value.text()
                expect(researcher).to_contain_text('Recovered specialist output')
                expect(researcher).not_to_contain_text('Partial specialist observation')
                expect(teams.locator('#teamsResults')).not_to_have_attribute('data-workspace-pending-action', '')
            finally:
                page.unroute(retry_agent_route)
            print('PASS: Teams keeps partial specialist output and replaces it when the real retry succeeds', flush=True)
            page.route(models_url, lambda route: route.fulfill(json=[
                {'id': 'mock::first', 'name': 'First fixture model', 'provider_label': 'Mock'},
                {'id': 'mock::second', 'name': 'Second fixture model', 'provider_label': 'Mock'},
            ]))
            compare = teams.locator('.compare-tab')
            try:
                teams.locator('[data-agentsub="compare"]').press('Enter')
                expect(compare.get_by_role('combobox', name='Comparison model 2')).to_have_value('mock::second')
            finally:
                page.unroute(models_url)
            compare.get_by_role('textbox', name='Compare prompt').fill('Compare fixture explanations')
            compare.get_by_role('button', name='Compare', exact=True).press('Enter')
            expect(compare.locator('#cmpStatus')).to_have_text('2 of 2 models returned a reply.')
            expect(team_tab).not_to_have_attribute('data-unsaved-workspace', '')
            vote_route = '**/api/arena/vote'
            pending_votes = []
            page.route(vote_route, _route_collector(pending_votes))
            try:
                with page.expect_request(vote_route) as first_vote:
                    compare.get_by_role('button', name='Pick winner · First fixture model over Second fixture model').press('Enter')
                expect(compare.locator('#cmpResults')).to_have_attribute('data-workspace-pending-action', '')
                vote_warnings = []

                team_tab.press('Delete')
                expect(overlay).to_be_visible()
                vote_warnings.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert 'submitted server requests running' in vote_warnings[0]
                with page.expect_response(vote_route) as recorded_vote:
                    pending_votes[0].continue_()
                assert recorded_vote.value.ok, recorded_vote.value.text()
                expect(compare.locator('#cmpStatus')).to_have_text('Vote saved for First fixture model.')
            finally:
                page.unroute(vote_route)
            replayed_id = page.evaluate('''async (vote) => {
                const {apiPost} = await import('/js/shared/http.js');
                return (await (await apiPost('/arena/vote', vote)).json()).id;
            }''', first_vote.value.post_data_json)
            assert replayed_id == recorded_vote.value.json()['id']
            expect(compare.locator('#cmpLeaderboard')).to_contain_text('1 vote total')
            print('PASS: Canceling Compare close lets the real Arena vote finish and replay preserves one vote', flush=True)
            page.locator('.tab-active .tab-close').click()
            print('PASS: Teams loads its real catalog and protects a newer task during a run', flush=True)
            page.screenshot(path=str(artifacts / 'desktop.png'), full_page=True)
            page.set_viewport_size({'width': 390, 'height': 844})
            expect(page.locator('#messageInput')).to_be_visible()
            expect(page.locator('#mobileSidebarToggle')).to_be_visible()
            expect(page.locator('#sidebar')).to_have_css('transform', 'matrix(1, 0, 0, 1, -280, 0)')
            page.locator('#mobileSidebarToggle').click()
            expect(page.locator('#mobileSidebarToggle')).to_have_attribute('aria-expanded', 'true')
            # D-SB-12: the rail is gone — Library opens from the palette
            # (which closes the mobile drawer on run, as the rail did).
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Library')
            page.locator('#paletteInput').press('Enter')
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_attribute('aria-selected', 'true')
            expect(page.locator('#mobileSidebarToggle')).to_have_attribute('aria-expanded', 'false')
            expect(page.locator('#sidebar')).to_have_css('transform', 'matrix(1, 0, 0, 1, -280, 0)')
            page.locator('#mobileSidebarToggle').click()
            # D-SB-1: the sidebar-footer "Search everything" button is
            # gone — Ctrl+Shift+F opens the palette in content-search
            # mode directly (same openPalette({searchContent: true})
            # path, palette.js). The old button closed the mobile drawer
            # first and passed the toggle as focusOnClose, so close the
            # drawer with Escape here too — otherwise the palette opens
            # over the drawer and Escape returns focus to the search field
            # (where focus actually was — D-SB-15), not the toggle.
            page.keyboard.press('Escape')
            expect(page.locator('#mobileSidebarToggle')).to_be_focused()
            expect(page.locator('#mobileSidebarToggle')).to_have_attribute('aria-expanded', 'false')
            page.keyboard.press('Control+Shift+F')
            expect(page.get_by_role('combobox', name='Search everything')).to_be_focused()
            page.locator('#paletteInput').fill('Smoke test hello')
            # G2: body-text match shows its snippet, not 'Conversation'.
            expect(page.locator('#paletteList').get_by_role('option').first).to_contain_text('Smoke test hello')
            page.get_by_role('button', name='All features', exact=True).click()
            expect(page.get_by_role('combobox', name='Search features and commands')).to_be_focused()
            page.locator('#paletteInput').fill('')
            expect(page.locator('#paletteList').get_by_role('option', name=re.compile('New chat'))).to_be_visible()
            page.locator('#paletteInput').press('Escape')
            expect(page.locator('#mobileSidebarToggle')).to_be_focused()
            page.locator('#mainTab').click()
            page.locator('#mobileSidebarToggle').click()
            # D-SB-21 (amends D-SB-15/finding 2): the collapse button's
            # mobile role — drawer close, "Close menu" — survives as the
            # dedicated #sidebarDrawerClose button, and opening the drawer
            # focuses it (the base behaviour). Focus wraps
            # Close menu <-> profile.
            expect(page.get_by_role('button', name='Close menu')).to_be_focused()
            # D-POL-11 (R-44): with the drawer open, the sidebar New chat
            # button shows too — two "New chat" buttons now (top-bar icon
            # + drawer top row), and the drawer one is visible.
            expect(page.get_by_role('button', name='New chat', exact=True)).to_have_count(2)
            expect(page.locator('#mobileNewChat')).to_be_visible()
            expect(page.locator('#newChatBtn')).to_be_visible()
            page.keyboard.press('Shift+Tab')
            expect(page.locator('#profileSection')).to_be_focused()
            page.keyboard.press('Tab')
            expect(page.get_by_role('button', name='Close menu')).to_be_focused()
            page.keyboard.press('Escape')
            expect(page.locator('#mobileSidebarToggle')).to_be_focused()
            expect(page.locator('#mobileSidebarToggle')).to_have_attribute('aria-expanded', 'false')
            expect(page.locator('#sidebar')).to_have_css('transform', 'matrix(1, 0, 0, 1, -280, 0)')
            # FIN-6 (D-FIN-6-6): the first-run wizard only exists while no
            # provider is ready (REF-3 — it disappears once a provider is
            # ready); with the smoke mock provider ready it is legitimately
            # absent, so exercise the wizard steps only when it is shown —
            # same treatment as the 200% zoom block below. The
            # mobile-navigation assertions above are the block's purpose and
            # stay unconditional.
            wizard_heading = page.get_by_role('heading', name="Let's get your first answer")
            if wizard_heading.count():
                expect(wizard_heading).to_be_in_viewport(ratio=1)
                page.get_by_role('button', name="I'll configure later").click()
                welcome_heading = page.get_by_role('heading', name='Where should we start?')
                expect(welcome_heading).to_be_focused()
                expect(welcome_heading).to_be_in_viewport(ratio=1)
            page.screenshot(path=str(artifacts / 'mobile.png'), full_page=True)
            assert not page_errors, page_errors
            print('PASS: mobile menu navigation, Escape focus, unobscured composer and zero uncaught page errors', flush=True)
            page.set_viewport_size({'width': 390, 'height': 360})
            composer = page.locator('#messageInput')
            prior_draft = composer.input_value()
            composer.fill('Short draft')
            expect(page.locator('#tokenCounter')).to_have_text('~3 tokens')
            short_height = composer.evaluate('(input) => input.clientHeight')
            composer.fill('\n'.join(['A line of a long draft.'] * 30))
            height, content_height = composer.evaluate('(input) => [input.clientHeight, input.scrollHeight]')
            assert short_height < height <= 108 < content_height
            expect(page.get_by_role('button', name='Send message')).to_be_in_viewport()
            page.set_viewport_size({'width': 1440, 'height': 800})
            draft = 'Check that a draft reflows when the viewport becomes narrow.'
            composer.fill(draft)
            single_line_height = composer.evaluate('(input) => input.clientHeight')
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_function('''(height) => {
                const input = document.getElementById('messageInput');
                return input.clientHeight > height && input.scrollHeight <= input.clientHeight + 1;
            }''', arg=single_line_height)
            expect(composer).to_have_value(draft)
            composer.fill(prior_draft)
            print('PASS: composer grows within a short viewport and reflows an existing draft after resize', flush=True)
            page.set_viewport_size({'width': 1440, 'height': 800})
            # D-SB-13: the footer Settings button is gone — Settings
            # opens from the palette ("Open Settings").
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Settings')
            page.locator('#paletteInput').press('Enter')
            settings_search = page.get_by_role('searchbox', name='Search settings')
            settings_search.fill('About Sangam')
            page.get_by_role('button').filter(has_text='About Sangam').first.click()
            expect(page.get_by_text('Sangam 1.0.0. Version 1.10.0 is available.', exact=True)).to_be_visible()
            settings_search.fill('Send message with')
            send_key = page.get_by_role('combobox', name='Send message with')
            expect(send_key).to_have_value('auto')
            with page.expect_response(lambda res: res.request.method == 'PUT'
                                      and res.url.endswith('/api/user/settings')) as saved_key:
                send_key.select_option('modifier')
            assert saved_key.value.ok
            assert saved_key.value.request.post_data_json['settings']['composerSendKey'] == 'modifier'
            page.locator('#mainTab').click()
            composer.fill('Multiline keyboard draft')
            composer.press('Enter')
            composer.press('Shift+Enter')
            expect(composer).to_have_value('Multiline keyboard draft\n\n')
            composer.press('End')
            composer.press_sequentially('Second paragraph')
            with page.expect_request(stream_route) as keyboard_request:
                composer.press('Control+Enter')
            assert keyboard_request.value.post_data_json['messages'][-1]['content'] == (
                'Multiline keyboard draft\n\nSecond paragraph')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            # D-SB-13: the footer Settings button is gone — Settings
            # opens from the palette ("Open Settings").
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Settings')
            page.locator('#paletteInput').press('Enter')
            expect(send_key).to_have_value('modifier')
            send_key.select_option('enter')
            page.locator('.tab-active .tab-close').click()
            page.locator('#newChatBtn').click()
            page.set_viewport_size({'width': 390, 'height': 844})
            composer.fill('Enter key works on narrow screens')
            composer.press('Shift+Enter')
            expect(composer).to_have_value('Enter key works on narrow screens\n')
            with page.expect_request(stream_route) as narrow_keyboard_request:
                composer.press('Enter')
            assert narrow_keyboard_request.value.post_data_json['messages'][-1]['content'] == (
                'Enter key works on narrow screens')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            page.set_viewport_size({'width': 1440, 'height': 800})
            await_reset = page.evaluate('''async () => {
                const {setSetting} = await import('/js/shared/settings_store.js');
                return setSetting('composerSendKey', 'auto');
            }''')
            assert await_reset
            page.locator('#newChatBtn').click()
            print('PASS: composer send-key preference saves and works across viewport sizes', flush=True)
            saved_limit = page.evaluate('''async () => {
                const {getMaxTokens, setMaxTokens} = await import('/js/core/state.js');
                const previous = getMaxTokens();
                setMaxTokens('16384');
                return previous;
            }''')
            tune = page.locator('#tuneBtn')
            compact_limit = page.evaluate('''new Intl.NumberFormat(undefined, {
                notation: 'compact', maximumFractionDigits: 1,
            }).format(16384)''')
            expect(tune).to_contain_text(f'Tune · {compact_limit}')
            expect(tune).to_have_attribute('title', re.compile('16,384 tokens'))
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            expect(tune).to_have_attribute('aria-expanded', 'true')
            tuning = page.get_by_role('group', name='Generation tuning')
            max_tokens = tuning.get_by_role('combobox', name='Longest reply (max tokens)')
            expect(max_tokens).to_have_value('16384')
            expect(max_tokens).to_have_accessible_description(re.compile('shorter cap leaves more room'))
            tuning.get_by_text('About these settings', exact=True).press('Enter')
            expect(tuning.get_by_text('Lower values favor more predictable wording.', exact=False)).to_be_visible()
            max_tokens.select_option('2048')
            expect(tune).to_have_attribute('title', re.compile('2,048 tokens'))
            expect(tuning.get_by_role('slider', name='Creativity (temperature)')).to_be_visible()
            max_tokens.focus()
            page.keyboard.press('Escape')
            expect(tune).to_be_focused()
            expect(tune).to_have_attribute('aria-expanded', 'false')
            page.evaluate('''async (value) => {
                const {setMaxTokens} = await import('/js/core/state.js');
                setMaxTokens(value);
            }''', saved_limit)
            print('PASS: Tune describes its settings and shows the active model token limit', flush=True)
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            page.locator('#modePopover [data-mode="agent"]').click()
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            expect(tuning.get_by_role('combobox', name='Output style')).to_be_disabled()
            expect(tuning.get_by_role('combobox', name='Thinking block')).to_be_enabled()
            # P1 capability routing (SG-0463/0466/0467): Agent Tune states
            # the fixed settings that actually run instead of the old
            # "uses its own settings" line; the smoke expectation was
            # never updated when that wording changed (2026-12-05).
            expect(tuning).to_contain_text(
                'Agent mode uses provider-default temperature and reply limit.')
            page.keyboard.press('Escape')  # close Tune; it overlaps Mode
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            page.locator('#modeBtn').click()
            page.locator('#modePopover [data-mode="chat"]').click()
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            style = tuning.get_by_role('combobox', name='Output style')
            expect(style.locator('option')).to_have_text([
                'Standard', 'Concise', 'Detailed', 'Formal', 'Educational', 'Concise replies', 'No-slop',
            ])
            style.select_option('concise')
            max_tokens.select_option('2048')
            tuning.get_by_text('Saved presets', exact=True).click()
            tuning.get_by_role('textbox', name='Preset name').fill('Quick <reply>')
            tuning.get_by_role('button', name='Save current').click()
            expect(tuning.locator('.tune-presets').get_by_role('status')).to_have_text('Saved Quick <reply>.')
            style.select_option('teacher')
            max_tokens.select_option('1024')
            tuning.get_by_role('button', name='Apply', exact=True).click()
            expect(style).to_have_value('concise')
            expect(max_tokens).to_have_value('2048')
            page.keyboard.press('Escape')  # close Tune before sending
            composer.fill('Check output style in smoke')
            with page.expect_request(lambda request: request.method == 'POST'
                                     and request.url.endswith('/api/chat/stream')) as styled:
                page.locator('#sendBtn').click()
            assert styled.value.post_data_json['output_style'] == 'concise'
            assert styled.value.post_data_json['max_tokens'] == 2048
            expect(page.locator('#messages [data-test-id="assistant-response"]')).to_contain_text('Smoke test reply')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            tuning.get_by_role('button', name='Reset to defaults').click()
            expect(tuning.get_by_role('checkbox', name='Use provider temperature')).not_to_be_checked()
            expect(tuning.get_by_role('slider', name='Creativity (temperature)')).to_be_enabled()
            expect(tuning.get_by_role('slider', name='Creativity (temperature)')).to_have_value('0.7')
            expect(max_tokens).to_have_value('auto')
            expect(style).to_have_value('concise')
            style.select_option('formal')
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            composer.fill('Check formal style in smoke')
            with page.expect_request(stream_route) as formal:
                page.locator('#sendBtn').click()
            assert formal.value.post_data_json['output_style'] == 'formal'
            expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text('Check formal style in smoke')
            expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            style.select_option('normal')
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            page.locator('#newChatBtn').click()
            print('PASS: Chat output style reaches the provider prompt and Agent tuning is unavailable', flush=True)
            tools = page.locator('#toolsBtn')
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            tools.press('Enter')
            tool_panel = page.get_by_role('group', name='Tools for this message')
            web_search = tool_panel.get_by_role('checkbox', name='Web search', exact=True)
            expect(web_search).not_to_be_checked()
            web_search.check()
            page.keyboard.press('Escape')
            expect(tools).to_be_focused()
            expect(tools).to_contain_text('Tools · Web')
            for prompt, should_search in [('Search this smoke turn', True), ('Follow up without search', False)]:
                composer.fill(prompt)
                with page.expect_request(lambda request: request.method == 'POST'
                                         and request.url.endswith('/api/chat/stream')) as sent:
                    page.locator('#sendBtn').click()
                assert sent.value.post_data_json['web_search'] is should_search
                expect(page.locator('#messages [data-test-id="assistant-response"]').last).to_contain_text(prompt)
                expect(page.locator('#stopBtn')).to_be_hidden(timeout=30000)
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            tools.press('Enter')
            expect(web_search).not_to_be_checked()
            _open_composer_more(page)  # P46-CHAT: Mode/Tools/Tune behind More
            tools.press('Enter')
            guarded_reply = page.evaluate('''async (model) => {
                const {apiFetch, apiPut} = await import('/js/shared/http.js');
                const {settings} = await (await apiFetch('/user/settings')).json();
                try {
                    await apiPut('/user/settings', {settings: {...settings, webSearchEnabled: false}});
                    const response = await apiFetch('/chat/stream', {
                        method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({model, web_search: true,
                            messages: [{role: 'user', content: 'Forbidden smoke search'}]}),
                    });
                    return await response.text();
                } finally {
                    await apiPut('/user/settings', {settings});
                }
            }''', sent.value.post_data_json['model'])
            assert 'Smoke test reply' in guarded_reply
            page.locator('#newChatBtn').click()
            print('PASS: web search applies to the next reply, resets after send and respects the server setting', flush=True)
            # D-SB-12: the rail is gone — Work opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Work')
            page.locator('#paletteInput').press('Enter')
            work = page.locator('#tabbody-tool-work')
            expect(work.locator('[data-work-panel="agents"]')).to_be_visible()
            work.locator('[data-worksection="automations"]').click()
            work.get_by_role('button', name='New automation').click()
            automation = work.locator('#autoForm:visible')
            automation_name = automation.get_by_role('textbox', name='Name')
            automation_name.fill('Draft reminder')
            automation.get_by_role('combobox', name='Action').select_option('chat')
            automation_message = automation.get_by_role('textbox', name='Message')
            automation_message.fill('A fixture message')
            expect(automation.get_by_role('checkbox', name=re.compile('Switched on'))).not_to_be_checked()
            work_tab = page.locator('[data-tab-id="tool-work"]')
            expect(work_tab).to_have_attribute('data-unsaved-workspace', '')
            # REF-9 (D-REF-20): automation discards and workspace
            # closes confirm through the styled overlay — Cancel keeps
            # the draft.
            work.get_by_role('button', name='New automation').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(automation_name).to_have_value('Draft reminder')
            work_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(automation_message).to_have_value('A fixture message')

            automations_route = '**/api/automations'
            pending_automation = []
            page.route(automations_route, lambda route: pending_automation.append(route)
                       if route.request.method == 'POST' else route.continue_())
            try:
                with page.expect_request(lambda request:
                                         request.url.endswith('/api/automations') and request.method == 'POST'):
                    automation.get_by_role('button', name='Create').click()
                automation_message.fill('A newer fixture message')
                assert automation_message.input_value() == 'A newer fixture message'
                pending_automation[0].continue_()
                expect(automation.get_by_role('heading', name='Edit automation')).to_be_visible()
                assert automation_message.input_value() == 'A newer fixture message'
                expect(work_tab).to_have_attribute('data-unsaved-workspace', '')
            finally:
                page.unroute(automations_route)
            expect(automation).to_have_attribute('aria-busy', 'false')
            refresh_automation = []
            page.route(automations_route, lambda route: refresh_automation.append(route)
                       if route.request.method == 'GET' else route.continue_())
            try:
                with page.expect_request(lambda request:
                                         request.url.endswith('/api/automations') and request.method == 'GET'):
                    automation.get_by_role('button', name='Save').click()
                expect(automation).to_have_attribute('aria-busy', 'true')
                assert automation_message.input_value() == 'A newer fixture message'
                refresh_automation[0].continue_()
            finally:
                page.unroute(automations_route)
            expect(automation).to_have_count(0)
            expect(work_tab).not_to_have_attribute('data-unsaved-workspace', '')
            automation_card = work.locator('.hub-card').filter(has_text='Draft reminder')
            automation_card.get_by_role('button', name='Edit automation Draft reminder').click()
            assert automation_message.input_value() == 'A newer fixture message'
            expect(automation.get_by_role('checkbox', name=re.compile('Switched on'))).not_to_be_checked()
            assert page.evaluate("localStorage.getItem('sangam:automation-configs')") is None
            automation.get_by_role('button', name='Cancel').click()
            run_route = '**/api/automations/*/run'
            pending_run = []
            page.route(run_route, _route_collector(pending_run))
            try:
                run_automation = automation_card.get_by_role('button', name='Run now: automation Draft reminder')
                # H4: switched off means Run now is disabled with
                # the reason, not a click that only then refuses.
                expect(run_automation).to_be_disabled()
                automation_card.locator('.auto-toggle').click()
                expect(run_automation).to_be_enabled()
                with page.expect_request(run_route):
                    run_automation.click()
                expect(run_automation).to_be_disabled()
                close_messages = []
                # REF-9: the overlay text carries the title too, so
                # assert containment, not equality.
                work_tab.press('Delete')
                expect(overlay).to_be_visible()
                close_messages.append(overlay.inner_text())
                overlay.get_by_role('button', name='Cancel').click()
                assert len(close_messages) == 1 and 'Leave submitted server requests running and close this workspace?' in close_messages[0]
                pending_run[0].fulfill(json={'ok': False, 'error': 'Fixture automation failed'})
                expect(page.get_by_text('Fixture automation failed', exact=True)).to_be_visible()
                expect(run_automation).to_be_enabled()
            finally:
                page.unroute(run_route)
            work.locator('[data-worksection="agents"]').click()
            print('PASS: Automations protects edits and saves a newer draft against the server record', flush=True)
            work.get_by_role('button', name='New agent').click()
            agent_form = work.locator('#hubForm')
            agent_form.get_by_role('textbox', name='Name', exact=True).fill('First agent draft')
            pending_agent = []
            agent_route = '**/api/agents'
            page.route(agent_route, lambda route: pending_agent.append(route) if route.request.method == 'POST' else route.continue_())
            with page.expect_request(lambda request: request.method == 'POST' and request.url.endswith('/api/agents')):
                agent_form.get_by_role('button', name='Create', exact=True).click()
            expect(agent_form.get_by_role('textbox', name='Name', exact=True)).to_be_disabled()
            work.get_by_role('button', name='New agent').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Discard changes').click()
            agent_form.get_by_role('textbox', name='Name', exact=True).fill('Newer agent draft')
            page.unroute(agent_route)
            with page.expect_request(lambda request: request.method == 'GET' and request.url.endswith('/api/agents')):
                pending_agent[0].fulfill(status=201, json={'id': 'fixture-agent'})
            expect(agent_form.get_by_role('textbox', name='Name', exact=True)).to_have_value('Newer agent draft')
            agent_form.get_by_role('button', name='Cancel').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Discard changes').click()
            expect(agent_form).to_have_count(0)
            print('PASS: an Agent save response cannot discard a newer form draft', flush=True)
            agent_run_route = '**/api/agent/run'
            pending_runs = []
            page.route(agent_run_route, _route_collector(pending_runs))
            work.locator('[data-builtin="writer"]').click()
            agent_task = work.locator('#hubTask')
            agent_task.fill('Draft a test response')
            work.locator('[data-builtin="researcher"]').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(agent_task).to_have_value('Draft a test response')
            with page.expect_request(agent_run_route):
                agent_task.press('Enter')
            agent_task.press('Enter')
            assert len(pending_runs) == 1
            pending_runs[0].fulfill(
                content_type='text/event-stream',
                body='data: {"kind":"answer","content":"Partial fixture reply"}\n\n',
            )
            expect(work.locator('#hubLog')).to_contain_text('The Agent stream ended before completion.')
            expect(page.locator('[data-tab-id="tool-work"]')).to_have_attribute('data-unsaved-workspace', '')
            with page.expect_request(agent_run_route):
                agent_task.press('Enter')
            pending_runs[1].fulfill(
                content_type='text/event-stream',
                body='data: {"kind":"answer","content":"Fixture reply"}\n\ndata: {"kind":"end"}\n\n',
            )
            expect(page.locator('[data-tab-id="tool-work"]')).not_to_have_attribute('data-unsaved-workspace', '')
            page.unroute(agent_run_route)
            print('PASS: Agent run prevents duplicate submission and retains incomplete tasks for retry', flush=True)
            work.locator('#hubRuntime summary').click()
            pending_plan = []
            plan_route = '**/api/agent/runtime/flow'
            page.route(plan_route, _route_collector(pending_plan))
            work.locator('#hubFlowTasks').fill('Older preview')
            with page.expect_request(plan_route):
                work.locator('#hubFlowPreview').click()
            work.locator('#hubFlowTasks').fill('Keep this agent plan')
            page.unroute(plan_route)
            work.locator('#hubFlowPreview').click()
            expect(work.locator('#hubFlowResult')).to_contain_text('Keep this agent plan')
            pending_plan[0].fulfill(json={'execution_order': ['t1'], 'frontier': ['t1']})
            page.evaluate('async () => { await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); }')
            expect(work.locator('#hubFlowResult')).not_to_contain_text('Older preview')
            work.locator('[data-agentsub="runs"]').click()
            expect(work.get_by_role('button', name='See all runs')).to_be_visible()
            page.evaluate('''async () => {
                const {apiPost} = await import('/js/shared/http.js');
                await apiPost('/runs', {kind: 'research', title: 'Activity fixture review', status: 'done',
                    steps: [{name: 'Reviewed source notes', status: 'done', sources: 2}]});
                const workflow = await (await apiPost('/workflows', {name: 'Activity fixture workflow', enabled: true,
                    definition: {nodes: [{id: 'hello', type: 'text', config: {template: 'Hello'}}], edges: []}})).json();
                await apiPost(`/workflows/${workflow.id}/run`, {input: {}});
            }''')
            work.locator('[data-worksection="activity"]').click()
            history = work.get_by_role('region', name='Run history', exact=True)
            run_query = work.get_by_role('searchbox', name='Search run title')
            run_query.fill('Activity fixture review')
            run_query.press('Enter')
            run_summary = history.locator('summary[aria-label="Details for Activity fixture review"]')
            run_summary.press('Enter')
            expect(history).to_contain_text('Reviewed source notes · done · 2 sources')
            # REF-9 (D-REF-17): Runs links to the Workflows tab
            # instead of mirroring its runs — the fixture workflow
            # lives in the Workflows section's list.
            work.get_by_role('button', name='See workflow runs', exact=True).click()
            expect(work.locator('#wfList')).to_contain_text('Activity fixture workflow')
            print('PASS: Runs searches and opens recorded run steps through the real API', flush=True)
            work.locator('[data-worksection="agents"]').click()
            work.locator('[data-worksection="agents"]').click()
            expect(work.locator('#hubFlowTasks')).to_have_value('Keep this agent plan')
            work.locator('[data-worksection="code"]').click()
            work.get_by_role('textbox', name='Coding task').fill('Preserve this coding draft without running it')
            work.locator('[data-codesub="spec"]').click()
            work.locator('[data-spec="title"]').fill('Keep this spec draft')
            work.locator('[data-codesub="agent"]').click()
            expect(work.get_by_role('textbox', name='Coding task')).to_have_value('Preserve this coding draft without running it')
            work.locator('[data-worksection="agents"]').click()
            expect(work.locator('[data-work-panel="agents"]')).to_be_visible()
            expect(work.get_by_role('textbox', name='Coding task')).to_be_hidden()
            work.locator('[data-worksection="code"]').click()
            expect(work.get_by_role('textbox', name='Coding task')).to_have_value('Preserve this coding draft without running it')
            work.locator('[data-codesub="spec"]').click()
            expect(work.locator('[data-spec="title"]')).to_have_value('Keep this spec draft')
            work_draft_tab = page.locator('[data-tab-id="tool-work"]')
            expect(work_draft_tab).to_have_attribute('data-unsaved-workspace', '')
            work_draft_tab.press('Shift+F10')
            # D-P4-A2-2: the split menu lists open tabs by destination
            # title — the Library tab, not a 'Prompts' tab.
            page.get_by_role('menuitem', name='Show Library beside current tab').press('Enter')
            work_beside = page.locator('[id="tabbody-tool-library"]')
            expect(work_beside).to_have_attribute('data-split-pane', 'secondary')
            # REF-9 (D-REF-20): the workspace-close confirm is the
            # styled overlay — Cancel keeps the spec draft.
            page.locator('.tab-active .tab-close').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(work.locator('[data-spec="title"]')).to_have_value('Keep this spec draft')
            page.locator('.tab-active .tab-close').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(work_beside).to_be_visible()
            expect(work_beside).not_to_have_attribute('data-split-pane', 'secondary')
            print('PASS: real Work and nested Agents/Code sections preserve plan and editor drafts', flush=True)
            # D-P4-A2-2: the mode loop no longer closes the per-document
            # tab (Write mode opens the Create tab now), so the
            # saved-document tab from the earlier 'Save as document' flow
            # may still be open — close it so the editor opened below
            # takes instance 0, as the numbering in this block (and the
            # later pin/restore flow) assumes. It holds a just-saved
            # document with no edits, so Delete closes it without a
            # confirm. RW-B seam: the design-preview reload (workspace
            # memory off) already dropped that tab, so it may be absent;
            # either way instance 0 must be free below.
            leftover_doc = page.locator('[data-tab-id="feat-create.documents"]')
            if leftover_doc.count():
                leftover_doc.click()
                leftover_doc.press('Delete')
            expect(leftover_doc).to_have_count(0)
            # D-SB-12: the rail is gone — Create opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Create')
            page.locator('#paletteInput').press('Enter')
            create = page.locator('#tabbody-tool-create')
            create.locator('#createNewBtn').click()
            create.locator('[data-newtype="doc"]').click()
            create.locator('#ceTitle').fill('Smoke document')
            create.locator('#ceContent').fill('Saved through the real artifact API.')
            create.locator('#ceSave').click()
            expect(create.locator('[data-create-panel="documents"]')).to_have_attribute('data-document-dirty', 'false')
            # FIN-6 (D-FIN-6-7): REF-9 (D-REF-17) removed the "My documents"
            # grid from the Documents view, so the saved document is no
            # longer a button here — the same staleness the --zoom-only flow
            # hit (fixed in 472f92d1 via Artifacts → "Open in Documents").
            # The hub editor stays open as the first copy (the block below
            # fills it with 'Saved from the first editor.'), so there is no
            # Back round-trip here; the save is proven by the second editor,
            # which reads the saved document fresh from the server. Open it
            # the supported way: Work › Artifacts, then "Open in Documents"
            # (openToolTab('work.artifacts') is the same call the artifact
            # search check below uses). The "+" picker step is dropped:
            # openFeatureTab reuses the feat-create.documents id, so the
            # picker would just switch to this same editor; the duplicate
            # step below already provides the second editor for the split
            # test.
            page.evaluate('''async () => {
                const {openToolTab} = await import('/js/features/tabs/tabs.js');
                openToolTab('work.artifacts');
            }''')
            page.get_by_role('button', name='Open in Documents: Smoke document').click()
            second_editor = page.locator('[id="tabbody-feat-create.documents"]')
            expect(second_editor.locator('#ceContent')).to_have_value('Saved through the real artifact API.')
            second_editor.locator('#ceContent').fill('Keep this conflicting draft.')
            source_tab = page.locator('[data-tab-id="feat-create.documents"]')
            expect(source_tab).to_have_attribute('aria-label', 'Documents, unsaved document changes')
            source_tab.press('Shift+F10')
            page.keyboard.press('ArrowDown')
            expect(page.get_by_role('menuitem', name='Duplicate Documents tab')).to_be_focused()
            page.keyboard.press('Enter')
            copy_tab = page.locator('[data-tab-id="feat-create.documents--1"]')
            copy_editor = page.locator('[id="tabbody-feat-create.documents--1"]')
            expect(copy_tab).to_have_attribute('aria-selected', 'true')
            expect(copy_tab).to_be_focused()
            expect(copy_tab).to_have_css('outline-offset', '-2px')
            expect(copy_tab).not_to_have_attribute('data-unsaved-document', '')
            expect(source_tab).to_have_attribute('data-unsaved-document', '')
            expect(copy_editor.locator('#ceContent')).to_have_value('Saved through the real artifact API.')
            copy_tab.press('Shift+F10')
            page.get_by_role('menuitem', name='Show Documents beside current tab').press('Enter')
            expect(copy_editor).to_have_attribute('data-split-pane', 'primary')
            expect(second_editor).to_have_attribute('data-split-pane', 'secondary')
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            assert copy_editor.bounding_box()['x'] < second_editor.bounding_box()['x']
            split_close = page.get_by_role('button', name='Close side panel')
            split_close.press('Enter')
            expect(second_editor).to_be_hidden()
            expect(copy_tab).to_be_focused()
            drop_tab_into_pane(page, source_tab, 'secondary')
            expect(second_editor).to_have_attribute('data-split-pane', 'secondary')
            drop_tab_into_pane(page, source_tab, 'primary')
            expect(second_editor).to_have_attribute('data-split-pane', 'primary')
            expect(copy_editor).to_have_attribute('data-split-pane', 'secondary')
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            page.set_viewport_size({'width': 1024, 'height': 800})
            # P38-ARTIFACT-PANEL: at sheet width the secondary pane
            # overlays and Close split stays available to dismiss it.
            expect(split_close).to_be_visible()
            # Sheet overlays the primary pane; both drafts stay mounted.
            expect(copy_editor).to_be_visible()
            expect(second_editor).to_be_visible()
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            page.set_viewport_size({'width': 1440, 'height': 800})
            print('PASS: two Documents editors sit beside each other and collapse without dropping drafts', flush=True)
            page.locator('#tabAdd').click()
            page.locator('[data-picker-all]').click()
            page.locator('[data-tab-tool="library.templates"]').click()
            expect(page.locator('[data-tab-id="tool-library"]:visible')).to_be_visible()
            prompts = page.locator('[id="tabbody-tool-library"]')
            source_tab.click()
            source_tab.press('Shift+F10')
            # D-P4-A2-2: the split menu lists the Library tab by its
            # destination title (see the Work split above).
            page.get_by_role('menuitem', name='Show Library beside current tab').press('Enter')
            expect(prompts.locator('[data-use-tpl]').first).to_be_visible()
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            expect(prompts).to_have_attribute('data-split-pane', 'secondary')
            source_tab.press('Shift+F10')
            page.get_by_role('menuitem', name='Swap panes').click()
            page.wait_for_function("document.querySelector('[data-tab-id=tool-library]')?.getAttribute('aria-selected') === 'true'")
            expect(second_editor).to_have_attribute('data-split-pane', 'secondary')
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            expect(source_tab).to_have_attribute('aria-selected', 'true')
            source_tab.click()
            expect(second_editor).to_have_attribute('data-split-pane', 'primary')
            expect(prompts).to_have_attribute('data-split-pane', 'secondary')
            split_close.press('Enter')
            expect(prompts).to_be_hidden()
            print('PASS: a Documents draft stays intact beside Prompts during keyboard pane swaps', flush=True)
            # D-SB-12: the rail is gone — Knowledge opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Knowledge')
            page.locator('#paletteInput').press('Enter')
            knowledge_tab = page.locator('[data-tab-id="tool-knowledge"]')
            # REF-6: notebook rows live in the Notebooks tab.
            knowledge.locator('[data-knsection="notebooks"]').click()
            knowledge.locator('[data-nb-open]').first.click()
            knowledge.get_by_role('textbox', name='Note title').fill('Unsaved split notebook note')
            expect(knowledge_tab).to_have_attribute('data-unsaved-note', '')
            source_tab.click()
            source_tab.press('Shift+F10')
            page.get_by_role('menuitem', name='Show Knowledge beside current tab').press('Enter')
            expect(knowledge).to_have_attribute('data-split-pane', 'secondary')
            knowledge_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(knowledge.get_by_role('textbox', name='Note title')).to_have_value('Unsaved split notebook note')
            knowledge_tab.press('Delete')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Close').click()
            expect(knowledge_tab).to_have_count(0)
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            print('PASS: closing Knowledge beside Documents protects the unsaved notebook note', flush=True)
            page.locator('[data-tab-id="tool-create"]').click()
            create.locator('#ceContent').fill('Saved from the first editor.')
            create.locator('#ceSave').click()
            expect(create.locator('[data-create-panel="documents"]')).to_have_attribute('data-document-dirty', 'false')
            page.locator('[data-tab-id="feat-create.documents"]').click()
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            second_editor.locator('#ceSave').click()
            expect(second_editor.get_by_role('alert')).to_contain_text('Your draft is still here')
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            # REF-9 (D-REF-20): loading the latest version
            # confirms through the styled overlay — Cancel keeps the
            # draft, "Discard draft" loads the saved version.
            second_editor.get_by_role('button', name='Load latest version').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(second_editor.locator('#ceContent')).to_have_value('Keep this conflicting draft.')
            second_editor.get_by_role('button', name='Load latest version').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Discard draft').click()
            expect(second_editor.locator('#ceContent')).to_have_value('Saved from the first editor.')
            expect(source_tab).not_to_have_attribute('data-unsaved-document', '')
            second_editor.get_by_role('button', name='History').click()
            second_editor.locator('[data-ver="2"]').click()
            expect(second_editor.locator('#ceContent')).to_have_value('Saved through the real artifact API.')
            expect(second_editor.locator('#ceContent')).to_have_attribute('readonly', '')
            second_editor.get_by_role('button', name='Open revision in tab').press('Enter')
            revision_tab = page.get_by_role('tab', name=re.compile('Document revision'))
            expect(revision_tab).to_be_focused()
            snapshot = page.locator('.create-saved-revision')
            expect(snapshot.get_by_role('textbox')).to_have_value('Saved through the real artifact API.')
            expect(snapshot.get_by_role('textbox')).to_have_attribute('readonly', '')
            expect(snapshot).to_contain_text('Version 2 · Read-only')
            comparison = snapshot.locator('.revision-diff')
            comparison.get_by_text('Compare revisions', exact=True).press('Enter')
            target_version = comparison.get_by_role('combobox', name='Compare with')
            target_version.select_option(label='Version 3')
            show_changes = comparison.get_by_role('button', name='Show changes')
            page.route('**/api/artifacts/*/diff?*', lambda route: route.fulfill(
                status=503, json={'detail': 'Comparison temporarily unavailable'}))
            show_changes.press('Enter')
            expect(comparison.get_by_role('status')).to_contain_text('Sangam is not ready for that yet. Try again in a moment.')  # FIX3: 5xx detail plain
            expect(show_changes).to_be_focused()
            page.unroute('**/api/artifacts/*/diff?*')
            show_changes.press('Enter')
            expect(comparison.get_by_role('status')).to_have_text('Version 2 to version 3.')
            changes = comparison.get_by_role('region', name='Source changes')
            expect(changes).to_contain_text('-Saved through the real artifact API.')
            expect(changes).to_contain_text('+Saved from the first editor.')
            page.keyboard.press('Tab')
            expect(changes).to_be_focused()
            viewport = page.viewport_size
            page.set_viewport_size({'width': 320, 'height': 720})
            assert comparison.evaluate('element => element.scrollWidth <= element.clientWidth')
            page.set_viewport_size(viewport)
            print('PASS: Documents compares exact saved source revisions with keyboard retry and mobile layout', flush=True)
            snapshot.get_by_role('button', name='Open document editor').press('Enter')
            expect(revision_tab).to_have_attribute('aria-selected', 'false')
            expect(second_editor.locator('#ceContent')).to_have_value('Saved from the first editor.')
            expect(second_editor.locator('#ceContent')).not_to_have_attribute('readonly', '')
            revision_tab.press('Delete')
            expect(revision_tab).to_have_count(0)
            page.locator('[data-tab-id="feat-create.documents"]').click()
            print('PASS: a historical revision opens read-only in its own tab and returns to the document editor', flush=True)
            page.locator('.tab-active .tab-close').click()
            page.locator('[data-tab-id="tool-create"]').click()
            page.locator('.tab-active .tab-close').click()
            print('PASS: real document copies open independently and stale saves keep their draft', flush=True)
            rollback = page.evaluate('''async () => {
                const {apiPost, apiPut} = await import('/js/shared/http.js');
                const {openArtifactWorkspace} = await import('/js/features/tabs/tabs.js');
                const {id} = await (await apiPost('/artifacts', {
                    title: 'Rollback fixture', type: 'doc', content: 'Original rollback source',
                })).json();
                await apiPut('/artifacts/' + id, {content: 'Second rollback source', expected_version: 1});
                return {id, tab: openArtifactWorkspace(id)};
            }''')
            rollback_editor = page.locator(f'[id="tabbody-{rollback["tab"]}"]')
            rollback_source = rollback_editor.get_by_role('textbox', name='Document source')
            expect(rollback_source).to_have_value('Second rollback source')
            rollback_source.fill('Draft before restoration')

            def choose_previous_source():
                history_button = rollback_editor.get_by_role('button', name='History', exact=True)
                history_button.press('ArrowDown')
                expect(history_button).to_have_attribute('aria-expanded', 'true')
                expect(rollback_editor.locator('[data-ver="2"]')).to_be_focused()
                page.keyboard.press('End')
                expect(rollback_editor.locator('[data-ver="1"]')).to_be_focused()
                page.keyboard.press('Enter')
                expect(rollback_source).to_have_value('Original rollback source')
                expect(rollback_source).to_be_focused()

            choose_previous_source()
            # REF-9 (D-REF-20): replacing unsaved source confirms
            # through the styled overlay — Cancel keeps the draft.
            rollback_editor.get_by_role('button', name='Restore source as draft').press('Enter')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Cancel').click()
            expect(rollback_source).to_have_attribute('readonly', '')
            rollback_editor.get_by_role('button', name='Back to current').click()
            expect(rollback_source).to_have_value('Draft before restoration')
            choose_previous_source()
            rollback_editor.get_by_role('button', name='Restore source as draft').press('Enter')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Replace').click()
            expect(rollback_source).to_be_focused()
            rollback_editor.get_by_role('button', name='Undo restore').press('Enter')
            expect(rollback_source).to_have_value('Draft before restoration')
            expect(rollback_source).to_be_focused()
            choose_previous_source()
            rollback_editor.get_by_role('button', name='Restore source as draft').press('Enter')
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Replace').click()
            with page.expect_response(lambda response: response.request.method == 'PUT'
                                      and response.url.endswith('/' + rollback['id'])) as saved_rollback:
                rollback_editor.get_by_role('button', name='Save this document', exact=True).press('Enter')
            assert saved_rollback.value.ok and saved_rollback.value.json()['version'] == 3
            expect(rollback_source).to_have_value('Original rollback source')
            expect(rollback_editor.get_by_role('button', name='Undo restore')).to_have_count(0)
            rollback_editor.get_by_role('button', name='History').press('Enter')
            rollback_editor.locator('[data-ver="2"]').press('Enter')
            expect(rollback_source).to_have_value('Second rollback source')
            page.locator('.tab-active .tab-close').click()
            print('PASS: Documents can cancel, undo and save a source restore as a new version', flush=True)
            # FIN-6 (D-FIN-6-2): same REF-4 move as block A — memory
            # went off in block B; documents recovery is default-on
            # since RAF-D and block A left it enabled.
            assert _workspace_memory_enabled(page) is False
            _set_workspace_memory(page, True)
            assert _document_draft_recovery_enabled(page) is True
            copy_tab.click()
            # FIN-6 (D-FIN-6-7): the copy editor holds the document id on its
            # root; read it before Back so the reopen below can target this
            # tab.
            copy_artifact_id = copy_editor.get_attribute('data-editing-artifact')
            copy_editor.locator('#ceBack').click()
            # FIN-6 (D-FIN-6-7): REF-9 (D-REF-17) removed the "My documents"
            # grid, so the saved document is no longer a button here.
            # Re-open it IN this tab by re-mounting the Documents view for
            # the artifact — the same exported renderer the tab system uses,
            # reading the latest saved version from the server. The
            # Artifacts → "Open in Documents" route cannot target this tab:
            # openArtifactWorkspace reuses the first existing tab for the
            # artifact (the second editor above).
            page.evaluate('''async (artifactId) => {
                const {renderDocumentsView} = await import('/js/features/create/hub.js');
                await renderDocumentsView(document.getElementById('tabbody-feat-create.documents--1'), {artifactId});
            }''', copy_artifact_id)
            expect(copy_editor.locator('#ceContent')).to_have_value('Saved from the first editor.')
            copy_editor.locator('#ceTitle').fill('Recovered document title')
            copy_editor.locator('#ceContent').fill('Recover this unsaved document text.')
            # D-SB-12: the rail is gone — Work opens from the palette.
            page.keyboard.press('Control+p')
            page.locator('#paletteInput').fill('Open Work')
            page.locator('#paletteInput').press('Enter')
            work_tab = page.locator('[data-tab-id="tool-work"]')
            order_selector = '#toolTabList [role="tab"]'
            prior_order = page.locator(order_selector).evaluate_all('(tabs) => tabs.map(tab => tab.dataset.tabId)')
            # D-P4-A2-2: re-focus the tab immediately before the move. The
            # palette's 'Open Work' action is async (showTool focuses
            # #toolViewTitle when it lands), so a focus() taken before the
            # order read can be stale by keypress time; focusing here mirrors
            # a user tabbing to the strip tab and then moving it.
            work_tab.focus()
            page.keyboard.press('Control+Shift+ArrowLeft')
            expect(work_tab).to_be_focused()
            expect(page.locator('#tabOrderStatus')).to_contain_text('Work moved')
            new_order = page.locator(order_selector).evaluate_all('(tabs) => tabs.map(tab => tab.dataset.tabId)')
            # D-P4-A2-2: the strip composition depends on which destination
            # tabs the earlier flows opened (here Library sits left of Work),
            # so the move swaps Work with its actual left neighbour rather
            # than assuming Work is second-to-last.
            work_index = prior_order.index('tool-work')
            expected_order = (prior_order[:work_index - 1] + [prior_order[work_index], prior_order[work_index - 1]]
                              + prior_order[work_index + 1:])
            assert new_order == expected_order
            work_tab.click(button='right')
            page.get_by_role('menuitem', name='Pin tab').click()
            expect(work_tab.locator('.tab-close')).to_have_count(0)  # pinned: no close cross (P23-UI-COMPACT)
            page.locator('[data-tab-id="tool-library"]').click()
            page.reload()
            expect(page.locator('[data-tab-id="tool-library"]')).to_have_attribute('aria-selected', 'true', timeout=30000)
            expect(page.locator('#toolView')).to_contain_text('Library')
            assert page.locator(order_selector).evaluate_all('(tabs) => tabs.map(tab => tab.dataset.tabId)') == new_order
            expect(work_tab).to_have_attribute('aria-label', 'Work, pinned')
            expect(copy_tab).to_have_count(1)
            copy_tab.click()
            expect(copy_editor.locator('#ceTitle')).to_have_value('Recovered document title')
            expect(copy_editor.locator('#ceContent')).to_have_value('Recover this unsaved document text.')
            expect(copy_editor.locator('#ceSave')).to_be_enabled()
            artifact_id = copy_editor.get_attribute('data-editing-artifact')
            page.evaluate('''async (id) => {
                const {apiFetch, apiPut} = await import('/js/shared/http.js');
                const saved = await (await apiFetch(`/artifacts/${id}`)).json();
                await apiPut(`/artifacts/${id}`, {title: saved.title, expected_version: saved.version});
            }''', artifact_id)
            page.reload()
            expect(page.get_by_role('dialog', name='Sign in to Sangam')).to_be_hidden(timeout=30000)
            expect(copy_editor.get_by_role('alert')).to_contain_text('A saved version changed')
            expect(copy_editor.locator('#ceContent')).to_have_value('Recover this unsaved document text.')
            expect(copy_editor.locator('#ceSave')).to_be_disabled()
            copy_editor.get_by_role('button', name='Load latest version').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Discard draft').click()
            expect(copy_editor.locator('#ceContent')).to_have_value('Saved from the first editor.')
            expect(copy_editor.locator('#ceTitle')).to_have_value('Smoke document')
            # FIN-6 (D-FIN-6-2): same REF-4 move as block A.
            _set_document_draft_recovery(page, False)
            assert page.evaluate("Object.keys(sessionStorage).filter(key => key.startsWith('sangam:document-drafts:')).length") == 0
            print('PASS: Documents draft restores its title, text and base version and blocks a stale save', flush=True)
            _set_workspace_memory(page, False)
            page.reload()
            expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
            expect(page.locator('#toolTabList')).to_be_empty()
            assert not page_errors, page_errors
            print('PASS: authenticated reload restores workspace order, pin and selection when enabled', flush=True)
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            tuning.get_by_text('Saved presets', exact=True).click()
            preset_picker = tuning.get_by_role('combobox', name='Saved preset')
            preset_picker.select_option(label='Quick <reply>')
            tuning.get_by_role('button', name='Remove', exact=True).click()
            expect(preset_picker.get_by_role('option', name='Quick <reply>')).to_have_count(0)
            _open_composer_more(page)  # P46-CHAT: Tune behind More
            tune.press('Enter')
            print('PASS: tuning presets save, apply, survive reload and can be removed', flush=True)

            # FIN-6 (D-FIN-6-2): same REF-4 move as block A — chat recovery
            # went off in block B and nothing since has enabled it.
            assert _chat_draft_recovery_enabled(page) is False
            _set_chat_draft_recovery(page, True)
            composer.fill('Recover this blank-conversation draft')
            page.wait_for_function("() => Object.keys(localStorage).some(key => key.startsWith('sangam:chat-drafts:') "
                                   "&& (localStorage.getItem(key) || '').includes('Recover this blank-conversation draft'))")  # P4-G6: drafts live in localStorage
            saved_chat = page.locator(f'#chatHistory [data-chat-id="{source_chat_id}"]')
            saved_chat.click()
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            composer.fill('Recover this conversation draft')
            feature_requests = []
            features_route = '**/api/features'
            page.route(features_route, _route_collector(feature_requests))
            with page.expect_request(features_route):
                page.reload()
            expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
            # RW-B: the conversation draft was typed after the
            # blank-conversation one, so the newest draft wins at
            # boot and its saved chat reopens with the words
            # visible; the older blank draft still returns via
            # New chat, and the conversation draft via its chat.
            expect(composer).to_have_value('Recover this conversation draft')
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            page.locator('#newChatBtn').click()
            expect(composer).to_have_value('Recover this blank-conversation draft')
            saved_chat.click()
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            expect(composer).to_have_value('Recover this conversation draft')
            # Sidebar minimal (D-SB-12): the old setup.js expect_request
            # relied on loadRailFeatures awaiting GET /api/features in
            # startApplication, which held the fire-and-forget imports
            # (including setup.js) until this request was continued. The
            # rail is gone, so nothing in startup awaits /api/features any
            # more — the imports fire in the same burst as the first
            # features request and setup.js is already requested/cached by
            # the time we continue, so no new setup.js request ever fires.
            # What this block actually needs is proof the held request
            # completed, so the init* calls awaiting getFeatures() can
            # proceed; the response wait is that proof.
            with page.expect_response(features_route):
                feature_requests[0].continue_()
            page.unroute(features_route)
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            expect(composer).to_have_value('Recover this conversation draft')
            # FIN-6 (D-FIN-6-2): same REF-4 move as block A.
            _set_chat_draft_recovery(page, False)
            assert page.evaluate("Object.keys(localStorage).filter(key => key.startsWith('sangam:chat-drafts:') && !key.endsWith(':preference')).length") == 0
            expect(composer).to_have_value('Recover this conversation draft')
            assert not page_errors, page_errors
            print('PASS: Chat text recovers per conversation on reload and clears on disable', flush=True)
            _set_chat_draft_recovery(page, True)
            page.evaluate("window.dispatchEvent(new Event('pagehide'))")
            assert page.evaluate("Object.keys(localStorage).some(key => key.startsWith('sangam:chat-drafts:') && !key.endsWith(':preference'))")
            verify_code_document_action(page)
            verify_chat_escalation_suggestions(page)
            composer.fill('')
            page.locator('#newChatBtn').click()
            composer.fill('')
            page.locator('#profileSection').click()
            # REF-9 (D-REF-20): signing out confirms through the
            # styled overlay.
            page.locator('#logoutBtn').click()
            expect(overlay).to_be_visible()
            overlay.get_by_role('button', name='Sign out').click()
            # P9-FLOW: sign-out lands back on the welcome stage.
            expect(page.locator('#authBegin')).to_be_visible(timeout=30000)
            page.locator('#authBegin').click()
            expect(page.locator('#authUsername')).to_be_visible(timeout=30000)
            assert page.evaluate("Object.keys(localStorage).filter(key => key.startsWith('sangam:chat-drafts:') && !key.endsWith(':preference')).length") == 0
            print('PASS: successful sign-out removes recoverable Chat text from the browser', flush=True)
        except Exception:
            if page_errors:
                print(f'Browser errors: {page_errors}', flush=True)
            if local_failures:
                print(f'Local request failures: {local_failures}', flush=True)
            try:
                if page.locator('#errorState').is_visible():
                    print(f'Chat error: {page.locator("#errorState").inner_text(timeout=1000)}', flush=True)
            except Exception as diagnostic_error:
                print(f'Could not inspect Chat after failure: {diagnostic_error}', flush=True)
            raise
        finally:
            for browser_context in browser.contexts:
                for open_page in browser_context.pages:
                    open_page.unroute_all(behavior='ignoreErrors')
            browser.close()


def drop_tab_into_pane(page, tab, side):
    source_box = tab.bounding_box()
    source_x, source_y = source_box['x'] + 20, source_box['y'] + source_box['height'] / 2
    page.mouse.move(source_x, source_y)
    page.mouse.down()
    try:
        page.mouse.move(source_x + 8, source_y, steps=4)
        drop_zone = page.locator('#documentsSplitDrop')
        expect(drop_zone).to_be_visible()
        expect(drop_zone).to_have_attribute('data-drop-side', side)
        target_box = drop_zone.bounding_box()
        target_x = target_box['x'] + target_box['width'] / 2
        target_y = target_box['y'] + target_box['height'] / 2
        page.mouse.move(target_x, target_y, steps=12)
        page.mouse.move(target_x + 1, target_y)
        expect(drop_zone).to_have_attribute('data-drop-ready', '')
    finally:
        page.mouse.up()


def verify_browser_restart(frontend_url, backend_url, *, zoom_only=False):
    with (SmokeDirectory(prefix='sangam-browser-profile-') as profile,
          SmokeDirectory(prefix='sangam-zoom-extension-') as extension, sync_playwright() as pw):
        extension_dir = Path(extension)
        (extension_dir / 'manifest.json').write_text(json.dumps({
            'manifest_version': 3, 'name': 'Sangam zoom test', 'version': '1.0',
            'permissions': ['tabs'], 'background': {'service_worker': 'zoom.js'},
        }), encoding='utf-8')
        (extension_dir / 'zoom.js').write_text(
            'chrome.runtime.onInstalled.addListener(() => {});'
            'chrome.runtime.onStartup.addListener(() => {});',
            encoding='utf-8',
        )

        def open_profile():
            context = pw.chromium.launch_persistent_context(profile, channel='chromium', viewport={'width': 1440, 'height': 800}, args=[
                f'--disable-extensions-except={extension}', f'--load-extension={extension}',
            ], service_workers='block')
            context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(
                (frontend_url + '/', backend_url + '/')) else route.abort())
            context.add_init_script(f"localStorage.setItem('sangam-api-base', {json.dumps(backend_url + '/api')});")
            return context

        with open_profile() as context:
            page = context.pages[0]
            if zoom_only:
                register_smoke_account(backend_url)
            page.goto(frontend_url)
            expect(page.locator('#authBegin')).to_be_visible(timeout=30000)
            page.locator('#authBegin').click()
            page.locator('#authUsername').fill('smokeuser')
            page.locator('#authPassword').fill('Smoke-Test-Password-123')
            page.locator('#authSubmit').click()
            expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
            if zoom_only:
                page.evaluate('''async () => {
                    const {apiPost} = await import('/js/shared/http.js');
                    await apiPost('/artifacts', {title: 'Smoke document', type: 'doc', content: 'Saved from the first editor.'});
                    const chat = await (await apiPost('/chats', {title: 'Smoke test hello', model: 'mock::smoke-test'})).json();
                    await apiPost('/chats/' + chat.id + '/messages', {messages: [
                        {role: 'user', content: 'Smoke test hello'},
                        {role: 'assistant', content: 'Smoke test reply. You said: Smoke test hello'},
                    ]});
                }''')
            page.locator('#tabAdd').click()
            # REF-10: the "+" picker no longer offers workspace memory
            # (REF-4 moved it to Settings › Privacy & Data); enable it
            # through the exported setter — the same store the Settings
            # checkbox writes, so the restart below restores the tabs.
            assert page.evaluate(
                "async () => (await import('/js/features/tabs/tabs.js'))"
                ".setWorkspaceMemoryEnabled(true)")
            page.locator('[data-picker-all]').click()
            page.locator('[data-tab-tool="create.documents"]').click()
            # REF-15: REF-9 (D-REF-17) removed the "My documents" grid
            # from the Documents view — Work › Artifacts is the canonical
            # list now, so the seeded artifact is no longer a button
            # here and this click timed out (same failure at base
            # cc3bfb17). Reach it the supported way: the view's link to
            # Artifacts, then "Open in Documents" for the seeded row.
            page.get_by_role('button', name='See saved outputs', exact=True).click()
            page.get_by_role('button', name='Open in Documents: Smoke document').click()
            expect(page.locator('#ceContent')).to_have_value('Saved from the first editor.')
            # "Open in Documents" opens a NEW Documents instance for the
            # artifact (tabs.js openArtifactWorkspace). D-P4-A2-2: the picker
            # opened the Create destination tab, not a per-document tab, so
            # this editor is instance 0 ("Documents"), and its duplicate is
            # instance 1 ("Documents (2)"). Pin/duplicate/split that editor.
            documents = page.locator('[data-tab-id="feat-create.documents"]')
            documents.click(button='right')
            page.get_by_role('menuitem', name='Pin tab').click()
            expect(documents).to_have_attribute('aria-label', 'Documents, pinned')
            documents.click(button='right')
            page.get_by_role('menuitem', name='Duplicate Documents tab').click()
            documents.click()
            documents.press('Shift+F10')
            page.get_by_role('menuitem', name='Show Documents (2) beside current tab').press('Enter')
            expect(page.locator('[data-split-pane="secondary"] #ceContent')).to_have_value('Saved from the first editor.')

        with open_profile() as context:
            page = context.pages[0]
            page.goto(frontend_url)
            expect(page.locator('#authOverlay')).to_be_hidden(timeout=30000)
            # The pinned tab restored is the editor instance, not the hub.
            documents = page.locator('[data-tab-id="feat-create.documents"]')
            expect(documents).to_have_attribute('aria-selected', 'true')
            expect(documents).to_have_attribute('aria-label', 'Documents, pinned')
            expect(page.locator('[data-split-pane="primary"] #ceContent')).to_have_value('Saved from the first editor.')
            expect(page.locator('[data-split-pane="secondary"] #ceContent')).to_have_value('Saved from the first editor.')
            print('PASS: a new Chromium process restores pinned Documents panes and their saved selections', flush=True)
            page.locator('#chatHistory [data-test-id="chat-item"]').filter(
                has=page.get_by_text('Smoke test hello', exact=True)).click()
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            pinned_chat = page.locator('#mainTab')
            pinned_chat.press('Shift+F10')
            # Show the pinned editor instance beside Chat. D-P4-A2-2: the
            # editor is instance 0 ("Documents"); the hub is the Create
            # destination tab, so no second "Documents" entry exists.
            page.get_by_role('menuitem', name='Show Documents beside current tab', exact=True).press('Enter')
            expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'primary')
            documents.click()
            expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
            page.reload(wait_until='domcontentloaded')
            expect(documents).to_have_attribute('aria-selected', 'true', timeout=30000)
            expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:', timeout=30000)
            restored_editor = page.locator('[id="tabbody-feat-create.documents"]')
            expect(restored_editor.locator('#ceContent')).to_have_value('Saved from the first editor.')
            secondary_reply = page.locator('#messages [data-test-id="msg-assistant"]').last
            secondary_reply.get_by_role('button', name='More message actions').press('Enter')
            secondary_reply.get_by_role('button', name="Inspect this message's evidence").press('Enter')
            inspector_message = page.locator('#inspectorMessage')
            expect(inspector_message.get_by_role('heading', name='Message', exact=True)).to_be_focused()
            page.locator('#toolViewSplitClose').click()
            expect(page.locator('#chatView')).to_be_hidden()
            expect(restored_editor).to_be_visible()
            expect(inspector_message.get_by_role('heading', name='Message', exact=True)).to_have_count(0)
            page.get_by_role('button', name='Close inspector').press('Enter')
            expect(documents).to_be_focused()
            print('PASS: closing a split clears Inspector details from the hidden Chat pane', flush=True)
            drop_tab_into_pane(page, pinned_chat, 'secondary')
            expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
            default_composer = page.locator('#messageInput')
            default_composer.fill('Keep the draft when dragging Chat')
            drop_tab_into_pane(page, pinned_chat, 'primary')
            expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'primary')
            expect(default_composer).to_have_value('Keep the draft when dragging Chat')
            page.set_viewport_size({'width': 1024, 'height': 800})
            # Sheet width: the editor overlays as a panel, draft intact.
            expect(restored_editor).to_be_visible()
            expect(default_composer).to_have_value('Keep the draft when dragging Chat')
            default_composer.fill('')
            page.set_viewport_size({'width': 1440, 'height': 800})
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:')
            print('PASS: default Chat restores, drags between panes and keeps the draft on collapse', flush=True)
            page.reload(wait_until='domcontentloaded')
            expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
            expect(page.locator('#messages')).to_contain_text('Smoke test reply. You said:', timeout=30000)
            page.locator('#newChatBtn').click()
            expect(page.locator('#messages')).to_be_empty()
            saved_workspace = page.evaluate('''() => {
                const key = Object.keys(localStorage).find(item => item.startsWith('sangam:workspaces:'));
                return JSON.parse(localStorage.getItem(key));
            }''')
            assert 'chatId' not in saved_workspace
            page.reload(wait_until='domcontentloaded')
            expect(page.locator('#chatHistory [data-test-id="chat-item"]').filter(
                has=page.get_by_text('Smoke test hello', exact=True))).to_be_visible(timeout=30000)
            # RY-H: boot's reopen decision lands after the chat
            # list; an immediate empty check race-passed while a
            # held draft was still reopening the left chat.
            page.wait_for_timeout(2500)
            expect(page.locator('#messages')).to_be_empty()
            print('PASS: workspace memory restores the active conversation and respects an explicit New Chat', flush=True)
            verify_workspace_browser_zoom(page)


def verify_workspace_browser_zoom(page):
    worker = next(iter(page.context.service_workers), None)
    if worker is None:
        worker = page.context.wait_for_event('serviceworker')

    def zoom(factor):
        assert worker.evaluate('''async ([url, factor]) => {
            const tabs = await chrome.tabs.query({});
            const tab = tabs.find(candidate => candidate.url === url);
            await chrome.tabs.setZoom(tab.id, factor);
            return chrome.tabs.getZoom(tab.id);
        }''', [page.url, factor]) == factor
        page.wait_for_function('(factor) => Math.abs(window.devicePixelRatio - factor) < 0.01', arg=factor)

    composer = page.locator('#messageInput')
    page.locator('#tabAdd').click()
    page.locator('[data-picker-all]').click()
    page.locator('[data-tab-tool="knowledge.projects"]').click()
    # D-P4-A2-2: the picker opens the Knowledge destination tab at its
    # Projects section — there is no strip tab named "Projects" under the
    # grouped tab model. The section tablist inside the tab body still
    # carries the "Projects" section tab; the strip tab is "Knowledge".
    knowledge_tab = page.locator('#toolTabList').get_by_role('tab', name='Knowledge')
    knowledge_tab.press('Shift+F10')
    page.get_by_role('menuitem', name='Show Chat beside current tab').press('Enter')
    expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
    expect(page.get_by_role('tabpanel', name='Chat', exact=True)).to_be_focused()
    composer.fill('Keep this draft after browser zoom')
    try:
        zoom(2)
        # Sheet width: Chat overlays as a panel, draft intact.
        expect(page.locator('#chatView')).to_be_visible()
        expect(knowledge_tab).to_have_attribute('aria-selected', 'true')
        expect(composer).to_have_value('Keep this draft after browser zoom')
        expect(page.locator('#sidebar')).to_have_attribute('inert', '')
        page.get_by_role('button', name='Open menu').press('Enter')
        expect(page.get_by_role('button', name='Close menu')).to_be_focused()
        page.keyboard.press('Shift+Tab')
        expect(page.locator('#profileSection')).to_be_focused()
        page.keyboard.press('Tab')
        expect(page.get_by_role('button', name='Close menu')).to_be_focused()
        page.keyboard.press('Escape')
        expect(page.get_by_role('button', name='Open menu')).to_be_focused()
        # RAE browserfix: one Escape, one layer — closing the
        # drawer must not also close the Chat sheet split (it did
        # at base 0a8aec77d by handler-order luck, which masked
        # the inert Projects pane below).
        expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
        expect(page.locator('#chatView')).to_be_visible()
        add_tab = page.get_by_role('button', name='Open a new tab')
        add_tab.press('ArrowDown')
        picker = page.get_by_role('dialog', name='Open a new tab')
        expect(picker.get_by_role('searchbox', name='Search all features')).to_be_focused()
        page.keyboard.press('ArrowDown')
        expect(picker.get_by_role('button', name='New Chat tab')).to_be_focused()
        picker_bounds = picker.bounding_box()
        assert picker_bounds['x'] + picker_bounds['width'] <= page.evaluate('innerWidth')
        assert picker_bounds['y'] + picker_bounds['height'] <= page.evaluate('innerHeight')
        page.keyboard.press('End')
        # P8 grouped picker: other workspaces sit behind the expander;
        # P39-UI32 "Customise this menu" follows it, so End lands there.
        expect(picker.get_by_role('button', name='Customise this menu', exact=True)).to_be_focused()
        page.keyboard.press('Escape')
        expect(add_tab).to_be_focused()
        # The picker Escape likewise leaves the split; Projects is
        # inert under the Chat sheet, so close the panel the
        # explicit way before reaching its Name field at zoom.
        expect(page.locator('#workspaceViews')).to_have_attribute('data-main-split', 'secondary')
        page.get_by_role('button', name='Close side panel').press('Enter')
        expect(page.locator('#chatView')).to_be_hidden()
        project_name = page.get_by_role('tabpanel', name='Projects').get_by_role('textbox', name='Name', exact=True)
        project_name.focus()
        expect(project_name).to_be_focused()
        expect(project_name).to_be_in_viewport()
        knowledge_tab.press('Shift+F10')
        # Sheet width keeps the beside action available.
        expect(page.get_by_role('menuitem', name='Show Chat beside current tab')).to_have_count(1)
        page.keyboard.press('Escape')
        page.locator('#mainTab').press('Enter')
        expect(page.locator('#mainTab')).to_have_attribute('aria-selected', 'true')
        expect(composer).to_be_visible()
        expect(composer).to_have_value('Keep this draft after browser zoom')
        expect(page.locator('#sendBtn')).to_be_in_viewport()
        # REF-10: the first-run wizard's skip link only exists while no
        # provider is ready (REF-3 — the wizard disappears once a provider
        # is ready); with the smoke mock provider ready it is legitimately
        # absent — proven at base, where --zoom-only failed here identically
        # (masked until now by the stale 5533 checkbox click). Check it
        # only when it is shown; the send button is always expected.
        setup_action = page.locator('#chatScroll').get_by_role('button', name="I'll configure later")
        if setup_action.count():
            setup_action.focus()
            expect(setup_action).to_be_in_viewport()
        expect(page.locator('#sendBtn')).to_be_in_viewport()
        # SG-0086 200% zoom beyond Chat/Projects: the same zoom level must
        # keep the next highest-value surfaces usable — no page-level
        # horizontal overflow, primary controls visible and not clipped
        # past the right edge. Analytics is the Settings > Usage sub-page
        # (flag-gated, so enable it first, as the analytics smoke checks do).
        page.evaluate('''async () => {
            const {apiPost} = await import('/js/shared/http.js');
            const res = await apiPost('/features/analytics', {enabled: true});
            // OPT-10: seed the OPT-8 shared features cache from the toggle
            // response (as the UI toggle does) so the flag-gated Usage
            // sub-page below renders enabled.
            const { updateFeaturesCache } = await import('/js/shared/features.js');
            updateFeaturesCache((await res.json()).features);
        }''')

        def assert_zoom_surface(label):
            measured = page.evaluate('''() => ({
                vw: innerWidth,
                docScroll: document.documentElement.scrollWidth,
                bodyScroll: document.body.scrollWidth,
            })''')
            assert measured['docScroll'] <= measured['vw'], (label, measured)
            assert measured['bodyScroll'] <= measured['vw'], (label, measured)

        def open_picker_tab(selector):
            page.locator('#tabAdd').click()
            # P8-UI-1: other workspaces sit behind "All features".
            if not page.locator(selector).is_visible():
                page.locator('[data-picker-all]').click()
            page.locator(selector).click()

        def assert_control_fits(locator, label):
            expect(locator).to_be_visible()
            box = locator.bounding_box()
            assert box and box['x'] >= 0 and box['x'] + box['width'] <= page.evaluate('innerWidth'), (label, box)

        open_picker_tab('[data-tab-tool="library.templates"]')
        expect(page.get_by_role('heading', name='Prompt templates')).to_be_visible()
        assert_control_fits(page.locator('[data-copy-tpl]').first, 'Library Copy at 200% zoom')
        assert_zoom_surface('Library at 200% zoom')
        print('PASS: 200% Chromium zoom keeps Library templates usable with no page overflow', flush=True)
        open_picker_tab('[data-tab-tool="knowledge.research"]')
        question = page.get_by_role('textbox', name='Research question')
        assert_control_fits(question, 'Research question at 200% zoom')
        assert_control_fits(page.get_by_role('button', name='Run research'), 'Research Run at 200% zoom')
        assert_zoom_surface('Research at 200% zoom')
        print('PASS: 200% Chromium zoom keeps Research usable with no page overflow', flush=True)
        open_picker_tab('[data-tab-tool="work.activity"]')
        assert_control_fits(
            page.get_by_role('button', name='Refresh runs'), 'Runs Refresh at 200% zoom')
        assert_control_fits(page.get_by_role('searchbox', name='Search run title'), 'Runs search at 200% zoom')
        assert_zoom_surface('Runs at 200% zoom')
        print('PASS: 200% Chromium zoom keeps the Runs usable with no page overflow', flush=True)
        open_picker_tab('[data-tab-page="settings"]')
        # #spResetAll, not a name match: in the real app Font Awesome loads,
        # so the reset icon's glyph joins the button's accessible name and
        # an exact "Reset all settings" name match finds nothing (the
        # fragment check, without the icon font, matches by name).
        settings_reset = page.locator('#spResetAll')
        assert_control_fits(settings_reset, 'Settings Reset all settings at 200% zoom')
        assert_zoom_surface('Settings at 200% zoom')
        print('PASS: 200% Chromium zoom keeps Settings usable with no page overflow', flush=True)
        page.evaluate('''async () => {
            const tabs = await import('/js/features/tabs/tabs.js');
            tabs.showToolSection('settings', 'usage');
        }''')
        usage_refresh = page.get_by_role('button', name='Refresh usage')
        assert_control_fits(usage_refresh, 'Analytics Refresh at 200% zoom')
        assert_control_fits(page.get_by_label('Usage date range'), 'Analytics range at 200% zoom')
        assert_zoom_surface('Analytics at 200% zoom')
        print('PASS: 200% Chromium zoom keeps Analytics (Settings > Usage) usable with no page overflow', flush=True)
        open_picker_tab('[data-tab-page="knowledge"]')
        # D-P4-A2-2: the picker focuses the existing Knowledge tab, which
        # keeps its last section (Research from the step above) — the graph
        # surface this check measures lives in the Graph section.
        page.locator('[data-knsection="graph"]').click()
        expect(page.locator('#knowledge, [data-knowledge], #knGraph, #knGraphEmpty').first).to_be_visible()
        assert_zoom_surface('Knowledge at 200% zoom')
        print('PASS: 200% Chromium zoom keeps the Knowledge page usable with no page overflow', flush=True)
    finally:
        zoom(1)
    knowledge_tab.press('Enter')
    knowledge_tab.press('Shift+F10')
    expect(page.get_by_role('menuitem', name='Show Chat beside current tab')).to_be_visible()
    try:
        zoom(2)
        expect(page.get_by_role('menu')).to_have_count(0)
        expect(knowledge_tab).to_be_focused()
    finally:
        zoom(1)
    print('PASS: 200% Chromium zoom closes split safely and keeps keyboard navigation and the Chat draft', flush=True)


def main():  # noqa: PLR0912 — smoke-script main dispatches suites by CLI flags; one branch per suite by design
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--zoom-only', action='store_true')
    mode.add_argument('--visual-only', action='store_true')
    mode.add_argument('--update-visual-baselines', action='store_true')
    mode.add_argument('--code-document-only', action='store_true')
    mode.add_argument('--hosted-media-only', action='store_true')
    mode.add_argument('--chat-share-only', action='store_true')
    mode.add_argument('--design-preview-only', action='store_true')
    mode.add_argument('--perf-only', action='store_true')
    mode.add_argument('--auto-search-only', action='store_true')
    mode.add_argument('--code-completeness-only', action='store_true')
    mode.add_argument('--file-links-only', action='store_true')
    mode.add_argument('--continue-retry-only', action='store_true')
    mode.add_argument('--eval-only', action='store_true')
    parser.add_argument('--artifact-dir', type=Path, default=ROOT / 'test-results/app-smoke')
    args = parser.parse_args()
    visual = args.visual_only or args.update_visual_baselines
    artifacts = args.artifact_dir.resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    # Source copy keeps all application-relative writes away from real user data.
    with SmokeDirectory(prefix='sangam-smoke-') as temporary:
        snapshot = Path(temporary)
        paths = subprocess.check_output(['git', 'ls-files', '-z', 'mainfiles'], cwd=ROOT).decode().split('\0')
        # Include new source modules while keeping ignored files and runtime data out.
        new_paths = subprocess.check_output(
            ['git', 'ls-files', '--others', '--exclude-standard', '-z',
             'mainfiles/frontend/js', 'mainfiles/backend'], cwd=ROOT
        ).decode().split('\0')
        paths.extend(path for path in new_paths if path.endswith(('.py', '.js')))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                destination = snapshot / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
        frontend = SmokeFrontendServer(('127.0.0.1', 0), functools.partial(
            QuietHandler, directory=str(snapshot / 'mainfiles/frontend')))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        frontend_url = f'http://127.0.0.1:{frontend.server_port}'
        frontend_alias = f'http://localhost:{frontend.server_port}'
        backend_url = f'http://127.0.0.1:{port}'
        # Exercise code inclusion against a small real project instead of
        # indexing the entire application during a browser navigation check.
        code_workspace = snapshot / 'code-workspace'
        code_workspace.mkdir()
        (code_workspace / 'example.py').write_text('def smoke_symbol():\n    return 1\n', encoding='utf-8')
        # SG-0248: the code-workspace is the multi-file fixture project
        # (Python package + JS app), so the Knowledge graph check proves
        # cross-file understanding instead of a one-symbol smoke test.
        shutil.copytree(ROOT / 'tests' / 'fixtures' / 'code_graph_project',
                        code_workspace, dirs_exist_ok=True)
        design_directory = code_workspace / 'designs' / 'proj-browser-fixture'
        design_directory.mkdir(parents=True)
        (design_directory / 'index.html').write_text(DESIGN_FIXTURE, encoding='utf-8')
        (design_directory / 'styles').mkdir()
        (design_directory / 'styles' / 'preview.css').write_text(
            'h1{color:rgb(27,66,99);background-image:url("../pixel.png")}', encoding='utf-8')
        (design_directory / 'preview.js').write_text(
            "document.querySelector('h1').dataset.scriptReady = 'true';", encoding='utf-8')
        (design_directory / 'pixel.png').write_bytes(base64.b64decode(GENERATED_PNG))
        # Round V-C: broken designs must fail plainly, never blank.
        for broken_id, broken_html in (
                ('proj-browser-empty', '   \n  '),
                ('proj-browser-partial',
                 "<!doctype html><link rel='stylesheet' href='missing.css'>"
                 "<h1>Partial fixture</h1><img src='missing.png' alt='gone'>")):
            broken_directory = code_workspace / 'designs' / broken_id
            broken_directory.mkdir(parents=True)
            (broken_directory / 'index.html').write_text(broken_html, encoding='utf-8')
        backend_cwd = snapshot / 'backend-cwd'
        backend_cwd.mkdir()
        environment = {key: value for key, value in os.environ.items() if key.upper() in {
            'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'HOME'}}
        environment.update(TEST_MODE='1', SANGAM_MOCK_PROVIDER='1', PYTHONUNBUFFERED='1',
                           PYTHONPATH=str(snapshot / 'mainfiles'), MASTER_KEY=Fernet.generate_key().decode(),
                           DATABASE_URL=f'sqlite+aiosqlite:///{snapshot.as_posix()}/smoke.db',
                           CHROMA_DB_PATH=str(snapshot / 'smoke-chroma'),
                           ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
                           FEATURE_MCP='false', FEATURE_LEARNING='true',
                           OLLAMA_AUTO_START='false',
                           VOICE_TTS_ENGINE='none', VOICE_STT_ENGINE='none', IMAGE_GEN_ENGINE='none',
                           DEPLOYMENT_UPDATE_VERSION='1.10.0',
                           WORKSPACE_ROOT=str(code_workspace))
        backend = None
        try:
            with (artifacts / 'backend.log').open('w', encoding='utf-8') as log:
                # This harness accepts only its test provider. Avoid discovery
                # starting a real Ollama process or reading the user's models.
                boot = ('import faulthandler; faulthandler.enable(); '
                        'from unittest.mock import AsyncMock; '
                        'import backend.providers.ollama as local_provider; '
                        'local_provider.OllamaProvider.list_models = AsyncMock(return_value=[]); '
                        '\nfrom backend import llm, providers, websearch\n'
                        'from backend.providers import model_discovery\n'
                        'providers.fetch_ollama_models = AsyncMock(return_value=[])\n'
                        'model_discovery._ollama_reachable = AsyncMock(return_value=False)\n'
                        'from backend.providers import mock_provider\n'
                        'from backend.api_routes import chat_stream_routes\n'
                        'chat_stream_routes.recall_with_status = AsyncMock(return_value=([], {}))\n'
                        'chat_stream_routes.extract_from_turn_background = lambda *args, **kwargs: None\n'
                        'chat_stream_routes.extract_from_turn_llm_background = lambda *args, **kwargs: None\n'
                        'original_mock_model_info = mock_provider.mock_model_info\n'
                        'def image_mock_model_info():\n'
                        '    model = original_mock_model_info()\n'
                        '    model.capabilities.vision = True\n'
                        '    model.capabilities.chat_image_input = True\n'
                        '    model.capabilities.tools = True\n'
                        '    return model\n'
                        'mock_provider.mock_model_info = image_mock_model_info\n'
                        'from backend.response_events import FinishReason, ModelCapabilities\n'
                        'from backend.providers.base import ModelInfo, ProviderStreamChunk\n'
                        '_smoke_catalog = chat_stream_routes.get_catalog_model\n'
                        'def smoke_image_reply_catalog(model_id):\n'
                        '    if model_id == "openrouter::fixture/image-chat":\n'
                        '        return ModelInfo(model_id, "Image reply fixture", "openrouter", "OpenRouter",\n'
                        '                         capabilities=ModelCapabilities(chat_image_output=True))\n'
                        '    return _smoke_catalog(model_id)\n'
                        'chat_stream_routes.get_catalog_model = smoke_image_reply_catalog\n'
                        'from backend.tools.charts import CHART_TOOL_NAME, LINE_CHART_TOOL_NAME\n'
                        '_smoke_stream = mock_provider.MockProvider.stream_completion\n'
                        'async def chart_smoke_stream(self, **kwargs):\n'
                        '    messages = kwargs["messages"]\n'
                        '    user = next(m["content"] for m in reversed(messages) if m["role"] == "user")\n'
                        '    if user == "Generate the saved attachment fixture for this browser check":\n'
                        f'        png = {GENERATED_PNG!r}\n'
                        '        yield ProviderStreamChunk(artifacts=[{"type": "image", "filename": "Generated pixel.png",\n'
                        '            "content": "data:image/png;base64," + png}], finish_reason=FinishReason.STOP, terminal=True)\n'
                        '        return\n'
                        '    if user == "Create a bar chart for smoke data with Orchard 6, Garden -3 and Ponds 0":\n'
                        '        if messages[-1]["role"] == "tool":\n'
                        '            yield ProviderStreamChunk(text="Here is the chart.", finish_reason=FinishReason.STOP, terminal=True)\n'
                        '            return\n'
                        '        assert CHART_TOOL_NAME in [tool["function"]["name"] for tool in kwargs["tools"]]\n'
                        '        args = {"title": "Smoke data", "rows": [{"label": "Orchard", "value": 6},\n'
                        '                {"label": "Garden", "value": -3}, {"label": "Ponds", "value": 0}]}\n'
                        '        yield ProviderStreamChunk(tool_calls=[{"id": "chart-fixture", "function":\n'
                        '                   {"name": CHART_TOOL_NAME, "arguments": args}}], finish_reason=FinishReason.TOOL, terminal=True)\n'
                        '        return\n'
                        '    if user == "Create a line chart for smoke trend data with Mon -2, Tue 0 and Wed 6":\n'
                        '        if messages[-1]["role"] == "tool":\n'
                        '            yield ProviderStreamChunk(text="The trend is ready.", finish_reason=FinishReason.STOP, terminal=True)\n'
                        '            return\n'
                        '        assert [tool["function"]["name"] for tool in kwargs["tools"]] == [LINE_CHART_TOOL_NAME]\n'
                        '        args = {"title": "Smoke trend", "rows": [{"label": "Mon", "value": -2},\n'
                        '                {"label": "Tue", "value": 0}, {"label": "Wed", "value": 6}]}\n'
                        '        yield ProviderStreamChunk(tool_calls=[{"id": "line-fixture", "function":\n'
                        '                   {"name": LINE_CHART_TOOL_NAME, "arguments": args}}], finish_reason=FinishReason.TOOL, terminal=True)\n'
                        '        return\n'
                        '    async for chunk in _smoke_stream(self, **kwargs):\n'
                        '        yield chunk\n'
                        'mock_provider.MockProvider.stream_completion = chart_smoke_stream\n'
                        'async def smoke_image_support(model):\n'
                        '    return model == "mock::smoke-test"\n'
                        'chat_stream_routes.ollama_accepts_chat_images = smoke_image_support\n'
                        'import asyncio\n'
                        'async def fixture_search(query, max_results=5):\n'
                        '    assert "Forbidden smoke search" not in query\n'
                        '    return [websearch.SearchResult("Smoke search fixture", "https://example.test/fixture", "Fixture search result")]\n'
                        'websearch.web_search = fixture_search\n'
                        'from backend import rag\n'
                        'from backend.api_routes import notebooks_routes\n'
                        'async def fixture_page(url):\n'
                        '    assert url == "https://example.com/project-brief"\n'
                        '    return "Webpage excerpt marker", "text/plain"\n'
                        'notebooks_routes.fetch_page_text = fixture_page\n'
                        'rag.index_document = lambda *args, **kwargs: None\n'
                        '_stream = llm.stream_response_events\n'
                        'async def controlled_stream(**kwargs):\n'
                        '    prompt = kwargs["messages"][-1]["content"]\n'
                        '    if kwargs["model_id"] == "openrouter::fixture/image-chat":\n'
                        '        from backend.response_events import ResponseEventBuilder\n'
                        '        assert kwargs["reply_media"] == "image" and kwargs["allow_tools"] is False\n'
                        '        builder = ResponseEventBuilder("openrouter", kwargs["model_id"], kwargs["message_id"])\n'
                        '        yield builder.message_start()\n'
                        '        yield builder.media_start("image", {"filename": "OpenRouter pixel.png"})\n'
                        f'        yield builder.media_end("data:image/png;base64," + {GENERATED_PNG!r})\n'
                        '        yield builder.message_end(metadata={"provider_cost_usd": 0.0024})\n'
                        '        return\n'
                        '    if kwargs["model_id"] == "openai::openai/gpt-audio-1.5":\n'
                        '        from backend.response_events import ResponseEventBuilder\n'
                        '        assert kwargs["reply_media"] == "audio" and kwargs["allow_tools"] is False\n'
                        '        assert kwargs["messages"][-1]["content_parts"][-1] == {"type": "input_audio", "input_audio": {"data": ' + repr(GENERATED_WAV) + ', "format": "wav"}}\n'
                        '        builder = ResponseEventBuilder("openai", kwargs["model_id"], kwargs["message_id"])\n'
                        '        yield builder.message_start()\n'
                        '        for event in builder.text_delta("This is the spoken fixture."):\n'
                        '            yield event\n'
                        '        yield builder.text_end()\n'
                        '        yield builder.media_start("audio", {"filename": "Hosted clip.wav"})\n'
                        f'        yield builder.media_end("data:audio/wav;base64," + {GENERATED_WAV!r})\n'
                        '        yield builder.message_end()\n'
                        '        return\n'
                        '    first_line = prompt.partition("\\n")[0]\n'
                        '    if first_line in {"Simulate provider rate limit", "Simulate provider quota limit"}:\n'
                        '        import httpx\n'
                        '        from backend.response_events import ResponseEventBuilder, normalize_error\n'
                        '        status = 429 if first_line == "Simulate provider rate limit" else 402\n'
                        '        request = httpx.Request("POST", "https://provider.example.test/chat")\n'
                        '        marker = "fixture-private-account-identifier"\n'
                        '        response = httpx.Response(status, request=request, headers={"Retry-After": "17"},\n'
                        '                                  json={"error": {"code": marker, "message": marker}})\n'
                        '        error = httpx.HTTPStatusError(marker, request=request, response=response)\n'
                        '        builder = ResponseEventBuilder("mock", kwargs["model_id"], kwargs["message_id"])\n'
                        '        yield builder.message_start()\n'
                        '        yield builder.error(normalize_error(error, provider="mock"))\n'
                        '        return\n'
                        '    if prompt in {"Describe this smoke image", "Keep the Chat draft while opening Studio"}:\n'
                        '        parts = kwargs["messages"][-1]["content_parts"]\n'
                        '        assert len(parts) == 2 and parts[1]["image_url"]["url"].startswith("data:image/png;base64,iVBOR")\n'
                        '    if prompt == "What about the saved smoke image?":\n'
                        '        history = next(m for m in kwargs["messages"] if m["content"] == "Describe this smoke image")\n'
                        '        assert history["content_parts"][1]["image_url"]["url"].startswith("data:image/png;base64,iVBOR")\n'
                        '        assert all("_saved_image_message_id" not in m for m in kwargs["messages"])\n'
                        '    if "Check output style in smoke" in prompt:\n'
                        '        assert any(message["role"] == "system" and message["content"].startswith("Keep the reply concise.")\n'
                        '                   for message in kwargs["messages"])\n'
                        '    if "Check formal style in smoke" in prompt:\n'
                        '        assert any(message["role"] == "system" and message["content"].startswith("Use a formal, professional tone.")\n'
                        '                   for message in kwargs["messages"])\n'
                        '    if prompt in {"Check analysis mode in smoke", "Parallel Beta smoke prompt"}:\n'
                        '        assert any(message["role"] == "system" and message["content"].startswith("Analyze mode.")\n'
                        '                   for message in kwargs["messages"])\n'
                        '    if prompt == "Verify model tools are skipped for this reply" and kwargs["model_id"] == "mock::smoke-test":\n'
                        '        assert kwargs.get("allow_tools") is False\n'
                        '    if "Search this smoke turn" in prompt or "Follow up without search" in prompt or "What happened in the news today in smoke" in prompt or "Explain photosynthesis in smoke" in prompt:\n'
                        '        search_used = any(message["role"] == "user" and "Smoke search fixture" in message["content"] for message in kwargs["messages"])\n'
                        '        assert not any(message["role"] == "system" and "Smoke search fixture" in message["content"] for message in kwargs["messages"])\n'
                        '        assert search_used == ("Search this smoke turn" in prompt or "What happened in the news today in smoke" in prompt)\n'
                        '    if "project source in smoke" in prompt:\n'
                        '        assert kwargs.get("allow_tools") is False\n'
                        '        assert "Editorial memory fixture" in prompt\n'
                        '        selected = "Use my selected" in prompt\n'
                        '        assert ("Browser document search marker" in prompt) == selected\n'
                        '        assert not any("Browser document search marker" in message["content"]\n'
                        '                       for message in kwargs["messages"][:-1] if message["role"] == "user")\n'
                        '    if "Reuse a saved project reply in smoke" in prompt:\n'
                        '        assert "Follow up without a project source in smoke" in prompt\n'
                        '    if "Editorial memory fixture" in prompt or "\\n\\n[Selected project source]" in prompt:\n'
                        '        plain_prompt = prompt.split("\\n\\n[Selected project source]", 1)[0]\n'
                        '        plain_prompt = plain_prompt.split("\\n\\n[Project memory]", 1)[0]\n'
                        '        kwargs = {**kwargs, "messages": [*kwargs["messages"][:-1], {**kwargs["messages"][-1], "content": plain_prompt}]}\n'
                        '    if "Forbidden smoke search" in prompt:\n'
                        '        assert not any("Web search was unavailable" in message["content"] or "Smoke search fixture" in message["content"]\n'
                        '                       for message in kwargs["messages"])\n'
                        '    if kwargs["model_id"] == "mock::branch-alternative":\n'
                        '        kwargs = {**kwargs, "model_id": "mock::smoke-test"}\n'
                        '    async for event in _stream(**kwargs):\n'
                        '        yield event\n'
                        '        if event.type == "text_delta" and "Interrupt this smoke reply" in prompt:\n'
                        '            await asyncio.sleep(30)\n'
                        'llm.stream_response_events = controlled_stream\n'
                        '_completion = llm.stream_completion\n'
                        'team_failures = set()\n'
                        'async def compare_completion(model_id, messages, db, **kwargs):\n'
                        '    prompt = messages[-1]["content"]\n'
                        '    if (prompt == "Exercise specialist retry in smoke" and\n'
                        '            messages[0]["content"].startswith("You are a research specialist.")):\n'
                        '        if prompt not in team_failures:\n'
                        '            team_failures.add(prompt)\n'
                        '            yield "Partial specialist observation"\n'
                        '            raise RuntimeError("Fixture specialist failure")\n'
                        '        yield "Recovered specialist output"\n'
                        '        return\n'
                        '    if model_id in {"mock::first", "mock::second"}:\n'
                        '        yield f"Fixture reply from {model_id}"\n'
                        '        return\n'
                        '    async for chunk in _completion(model_id, messages, db, **kwargs):\n'
                        '        yield chunk\n'
                        'llm.stream_completion = compare_completion\n'
                        f'import uvicorn; uvicorn.run("backend.main:app", host="127.0.0.1", port={port})')
                backend = subprocess.Popen([sys.executable, '-u', '-c', boot], cwd=backend_cwd,
                                           env=environment, stdout=log, stderr=subprocess.STDOUT)
                startup_seconds = int(os.environ.get('SANGAM_SMOKE_STARTUP_SECONDS', '120'))
                print(f'Waiting for isolated backend ({startup_seconds} second limit)...', flush=True)
                deadline = time.monotonic() + startup_seconds
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                while time.monotonic() < deadline:
                    if backend.poll() is not None:
                        raise RuntimeError(f'Backend exited {backend.returncode}; see {artifacts / "backend.log"}')
                    try:
                        with opener.open(backend_url + '/api/health', timeout=1) as response:
                            if response.status == 200:
                                break
                    except (OSError, urllib.error.URLError):
                        time.sleep(0.5)
                else:
                    raise TimeoutError(f'Backend startup exceeded {startup_seconds} seconds; see {artifacts / "backend.log"}')
                try:
                    if not args.zoom_only:
                        run_browser(frontend_url, backend_url, artifacts, visual=visual,
                                    update_visuals=args.update_visual_baselines, code_only=args.code_document_only,
                                    media_only=args.hosted_media_only, share_only=args.chat_share_only,
                                    design_only=args.design_preview_only, perf_only=args.perf_only, auto_search_only=args.auto_search_only,
                                    code_completeness_only=args.code_completeness_only, file_links_only=args.file_links_only,
                                    continue_retry_only=args.continue_retry_only, eval_only=args.eval_only,
                                    db_path=snapshot / 'smoke.db')
                    focused_smoke = (visual or args.code_document_only or args.hosted_media_only
                                     or args.chat_share_only or args.design_preview_only or args.perf_only or args.auto_search_only
                                     or args.code_completeness_only or args.file_links_only or args.continue_retry_only
                                     or args.eval_only)
                    if not focused_smoke:
                        verify_browser_restart(frontend_url, backend_url, zoom_only=args.zoom_only)
                except Exception:
                    if backend.poll() is not None:
                        print(f'Isolated backend exited {backend.returncode}; see {artifacts / "backend.log"}',
                              file=sys.stderr, flush=True)
                    raise
        finally:
            try:
                if backend is not None and backend.poll() is None:
                    kill_result = None
                    if os.name == 'nt':
                        # The Windows venv launcher owns a child Python process.
                        kill_result = subprocess.run(
                            ['taskkill', '/PID', str(backend.pid), '/T', '/F'],
                            capture_output=True, timeout=10, check=False,
                        )
                    else:
                        backend.terminate()
                    try:
                        backend.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        backend.kill()
                        backend.wait(timeout=10)
                    if kill_result is not None and kill_result.returncode != 0:
                        # taskkill can report a process that exited during the tree walk.
                        with socket.socket() as probe:
                            probe.settimeout(1)
                            if probe.connect_ex(('127.0.0.1', port)) == 0:
                                kill_result.check_returncode()
            finally:
                frontend.shutdown()
                frontend.server_close()


if __name__ == '__main__':
    main()
