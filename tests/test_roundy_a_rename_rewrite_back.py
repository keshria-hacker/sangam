"""Round Y lane A — rename/rewrite-apply Back guard + chat panels.

Brief invariants: phone Back closes/asks, never leaves Sangam or
loses typed words; a write already sent is never offered as
"discard"; results/failures land where the person can see them;
delete/publish/spend/send approval unchanged (never Always).

Reproduced in real Chromium (390 + 1280, mock APIs, no live
provider) on base bc7eba124 before fixing:
1. Notebook note rename-apply in flight + Back: discard question
   ("permanently removed") for a rename already sent; Discard
   closed the note, then the apply landed and reopened it.
   Rewrite-apply/preview and rename preview had no busy guard;
   apply buttons stayed enabled (double-send possible).
2. Chat rename + phone Back: drawer closed and blur silently
   saved the typed name; desktop Back switched tab under the
   open rename.
3. Chat rewrite dialog + Back mid-rewrite: dialog closed, the
   failure was written to the detached dialog — silent. Same
   class in side/multi/edit/overview/background-command panels,
   and typed side/edit/command words were lost on Back with no
   question.
4. Code save marked words typed during the save as saved; Run
   could run a different path typed while saving. Notebook
   rename save overwrote words typed while saving.

After the fix (judge pass, 390/1280): busy Back refuses in plain
words and re-arms, dirty Back asks (keep keeps words+focus and
re-arms, discard closes, nothing saved), clean Back closes only
the editor, apply buttons disable in flight, lock/rewrite
results stay visible, mic-no-engine and model no-results stay
plain with the draft kept, guard buttons 44px, no overflow.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.workspace_browser import mount, shell

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_notebook_note_writes_share_one_busy_guard():
    src = _read("features/knowledge/notebooks.js")
    assert "let noteBusy = 0;" in src
    assert "if (noteBusy > 0) {" in src
    # Every write goes through the guard, not just note save.
    assert src.count("await noteWrite(async () => {") == 5
    for btn in ("nbRenameApplyBtn", "nbRewriteApplyBtn",
                "nbRenamePreviewBtn", "nbRewriteBtn"):
        assert btn in src.split("const syncNoteBusy")[1].split("};")[0]
    # A finished apply never reopens a note already closed.
    assert src.count("box.dataset.noteId === noteId") == 2
    # Words typed during the notebook rename save stay unsaved.
    assert "Your newer words" in src


def test_chat_rename_back_is_cancel_not_drawer_close():
    src = _read("features/sidebar/sidebar.js")
    assert "pushOverlayHistory(renameBack);" in src
    assert "Discard the new chat name?" in src
    # The blur the discard question causes must not save.
    assert "if (!renameAsking) finish(true);" in src
    assert "popOverlayHistory(renameBack);" in src


def test_chat_panels_guard_busy_and_dirty_close():
    src = _read("features/chat/chat_panels.js")
    assert "function guardPanelClose(dialog" in src
    assert src.count("guardPanelClose(dialog, {") == 7  # 6 panels + def
    assert src.count("requestPanelClose(dialog)") == 7  # 6 panels + def
    assert "Discard your typed words?" in src
    assert "this is still working" in src


def test_code_save_snapshots_what_was_sent():
    src = _read("features/code-agent/code-agent.js")
    assert "const sentContent = humanCode.value;" in src
    assert "caHumanSaved = sentContent;" in src
    assert "{ path: saved.path }" in src


def _notebook_page(page, state):
    def api(route):  # noqa: PLR0911 - one response per test endpoint
        path = route.request.url.split("/api", 1)[1].split("?")[0]

        def j(obj):
            route.fulfill(body=json.dumps(obj),
                          content_type="application/json")

        if path == "/notebooks":
            return j({"notebooks": [{"id": "nb1", "name": "Book",
                                     "description": "",
                                     "updated_at": "t1"}]})
        if path == "/notebooks/nb1":
            return j({"id": "nb1", "name": "Book", "description": "",
                      "updated_at": "t1"})
        if path == "/notebooks/nb1/notes":
            return j({"notes": [{"id": "n1", "title": state["title"],
                                 "content": "hello note"}]})
        if path.endswith("/backlinks"):
            return j({"backlinks": []})
        if path == "/notebooks/nb1/notes/n1" and route.request.method == "GET":
            return j({"id": "n1", "title": state["title"],
                      "content": "hello note"})
        if path == "/notebooks/nb1/notes/n1":
            state["puts"] += 1
            state["title"] = "New title"
            return j({"links_rewritten_in": 0})
        return j({"sources": [], "transforms": [],
                  "saved_transforms": [], "files": [], "chats": []})

    page.route("**/api/**", api)
    page.evaluate("""async () => {
        document.querySelector('#authOverlay').style.display = 'none';
        const host = document.createElement('div');
        host.id = 'nbHost';
        host.innerHTML = `<input id="nbName"><input id="nbDesc">
          <button id="nbCreateBtn">Create notebook</button>
          <input id="nbSearch"><div id="nbList"></div>
          <div id="nbDetail"></div>`;
        document.body.appendChild(host);
        const realFetch = window.fetch.bind(window);
        window.fetch = (url, opts = {}) => {
          if (String(url).includes('/notes/n1')
              && (opts.method || 'GET') === 'PUT'
              && !String(url).includes('preview')) {
            window.__renameStarted = true;
            return new Promise((resolve) => {
              window.__releaseRename =
                () => resolve(realFetch(url, opts));
            });
          }
          return realFetch(url, opts);
        };
        const tabs = await import('/js/features/tabs/tabs.js');
        tabs.initTabs();
        const nb = await import('/js/features/knowledge/notebooks.js');
        nb.initNotebooks(host);
    }""")
    page.click('[data-nb-open="nb1"]')
    page.wait_for_selector('[data-nb-note-view="n1"]')
    page.click('[data-nb-note-view="n1"]')
    page.wait_for_selector("#nbRenameApplyBtn")


@pytest.mark.parametrize("width", [390, 1280])
def test_back_mid_rename_apply_refuses_not_discards(width):
    state = {"title": "Old title", "puts": 0}
    with shell(width, 844) as page:
        _notebook_page(page, state)
        page.fill("#nbRenameTitle", "New title")
        page.click("#nbRenameApplyBtn")
        page.wait_for_function("window.__renameStarted === true")
        assert page.evaluate(
            "() => document.querySelector('#nbRenameApplyBtn').disabled")
        page.go_back()
        page.wait_for_timeout(600)
        # No false discard question; the note stays open.
        assert page.evaluate(
            "() => !document.querySelector('.confirm-overlay')"
            " && Boolean(document.querySelector('#nbRenameApplyBtn'))")
        page.evaluate("window.__releaseRename()")
        page.wait_for_timeout(1500)
        assert state["puts"] == 1
        assert page.evaluate(
            "() => document.querySelector('[data-nb-note-heading]')"
            "?.textContent") == "New title"


@pytest.mark.parametrize("width", [390, 1280])
def test_chat_rename_back_asks_and_never_silently_saves(width):
    puts = []
    with shell(width, 844) as page:
        def api(route):
            if route.request.method in ("PUT", "PATCH", "POST"):
                puts.append(route.request.url)
            route.fulfill(body=json.dumps({"chats": [{
                "id": "c1", "title": "Old chat",
                "updated_at": "2026-12-27T00:00:00Z"}]}),
                content_type="application/json")

        page.route("**/api/**", api)
        mount(page)
        page.evaluate("""async () => {
            const sb = await import('/js/features/sidebar/sidebar.js');
            sb.initSidebar();
            const state = await import('/js/core/state.js');
            state.setChats([{id: 'c1', title: 'Old chat',
              updated_at: '2026-12-27T00:00:00Z'}]);
            sb.renderChatHistory();
            sb.openMobileSidebar();
            history.pushState({sangamTab: 'main'}, '');
        }""")
        page.focus('[data-chat-id="c1"]')
        page.keyboard.press("F2")
        page.wait_for_selector(".chat-rename-input")
        page.fill(".chat-rename-input", "Typed new name")
        page.go_back()
        page.wait_for_selector(".confirm-overlay")
        assert puts == []
        page.click(".confirm-overlay [data-confirm-cancel]")
        page.wait_for_timeout(400)
        assert page.evaluate(
            "() => document.querySelector('.chat-rename-input')?.value"
        ) == "Typed new name"
        page.go_back()
        page.wait_for_selector(".confirm-overlay")
        page.click(".confirm-overlay [data-confirm-ok]")
        page.wait_for_timeout(400)
        assert puts == []
        assert page.evaluate(
            "() => document.querySelector('.chat-item-title')"
            "?.textContent") == "Old chat"


def test_rewrite_back_mid_apply_keeps_failure_visible():
    with shell(390, 844) as page:
        page.route("**/api/**", lambda r: r.fulfill(
            body=json.dumps({}), content_type="application/json"))
        mount(page)
        page.evaluate("""async () => {
            const realFetch = window.fetch.bind(window);
            window.fetch = (url, opts = {}) => {
              if (String(url).includes('/rewrite')) {
                window.__rwStarted = true;
                return new Promise((resolve) => {
                  window.__releaseRw = () => resolve(new Response(
                    JSON.stringify({detail: 'Model unavailable'}),
                    {status: 503,
                     headers: {'Content-Type': 'application/json'}}));
                });
              }
              return realFetch(url, opts);
            };
            const panels =
              await import('/js/features/chat/chat_panels.js');
            panels.openRewrite({chatId: 'c1', message: {id: 'm1'},
              modelId: 'fixture'});
        }""")
        page.wait_for_selector('[data-rw-style="shorter"]')
        page.click('[data-rw-style="shorter"]')
        page.wait_for_function("window.__rwStarted === true")
        page.go_back()
        page.wait_for_timeout(500)
        assert page.evaluate(
            "() => Boolean(document.querySelector('[data-chat-panel]'))")
        page.evaluate("window.__releaseRw()")
        page.wait_for_timeout(800)
        status = page.evaluate(
            "() => document.querySelector('[data-rw-status]')"
            "?.textContent || ''")
        assert "Could not rewrite" in status


def test_side_chat_dirty_back_asks_keep_or_discard():
    with shell(390, 844) as page:
        page.route("**/api/**", lambda r: r.fulfill(
            body=json.dumps({}), content_type="application/json"))
        mount(page)
        page.evaluate("""async () => {
            const panels =
              await import('/js/features/chat/chat_panels.js');
            panels.openSideChat({chatId: 'c1', messageId: 'm1',
              modelId: 'fixture'});
        }""")
        page.wait_for_selector("[data-side-q]")
        page.fill("[data-side-q]", "my side question")
        page.go_back()
        page.wait_for_timeout(500)
        assert page.evaluate(
            "() => Boolean(document.querySelector('[data-guard-keep]'))")
        keep_h = page.evaluate(
            "() => document.querySelector('[data-guard-keep]')"
            ".getBoundingClientRect().height")
        assert keep_h >= 44
        page.click("[data-guard-keep]")
        page.wait_for_timeout(300)
        assert page.evaluate(
            "() => document.querySelector('[data-side-q]').value"
        ) == "my side question"
        page.go_back()
        page.wait_for_timeout(400)
        page.click("[data-guard-discard]")
        page.wait_for_timeout(400)
        assert page.evaluate(
            "() => !document.querySelector('[data-chat-panel]')")
