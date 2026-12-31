"""Round X lane B — research/documents/design/media journeys.

Brief/invariants (testable): phone Back closes the top opened
inline editor only, staying in the same destination; dirty
words are never silently discarded (same discard question as
the editor's own Cancel/Back-to-list, keep-editing keeps words
and re-arms, newer words typed while deciding are kept); busy
save/decision work refuses Back; manual close leaves no dead
Back; a navigated-away editor does not swallow Back; focus
returns to the opener/summary; nested layers close top-first;
exports refuse plainly instead of silently dropping words.

Reproduced in real Chromium (desktop 1280 + phone 390) on base
5728df047 before fixing:

- Documents: Back from the document editor (clean or dirty)
  switched tab to Chat, left the editor open unseen, no discard
  question, focus on <body>. Contents/Review panels, slide
  text/table inline edits and sheet cell edits likewise.
  Deleting a document also left the New blank header/job line
  hidden and focus on <body>; a title over 200 characters was
  silently cut to 200 on save.
- Research: Back from the edited plan card switched tab and
  left the plan open unseen. A cost line missing token counts
  crashed the report render; a missing source id showed
  [undefined]; a malformed double-check answer could crash.
- Media/studio: Back from opened Diagram check / Subtitles
  sections switched tab. Storyboard lines silently dropped
  everything after the third '|' and turned bad/zero seconds
  into 3; the backend silently cut title/body to 120/600 and
  the rendered card showed only 3 title / 6 body lines.
  Download links were 16px tall at 390px. Over-long
  text/prompt/lyrics/model/address met a generic server
  refusal naming no limit. Diagram check answered raw JSON
  with machine codes/paths.
- Design/poster: Back from the design guide / poster groups
  switched tab. Every keystroke rewrote the whole design
  draft (guide up to 262,144 chars) to storage. A Hindi poster
  title downloaded as '-.png' (\\w strips non-English letters
  and combining marks).

After the fix, verified in Chromium at 390 and 1280: dirty
document Back asks, keep-editing keeps words, discard lands
on the list with header + focus on New blank, next Back goes
to Chat (no dead Back); Contents closes before the editor;
Export menu closes before the editor; words typed while the
discard question is open are kept; clean editor section-switch
then Back goes to Chat (navigated-away editor does not swallow
Back); slide text and sheet cell Back cancel like Escape with
the editor still open; studio Diagram/Subtitles close
last-opened first with words kept and focus on the summary;
manual details close leaves no dead Back; design guide and
poster groups close on Back; Hindi poster filename keeps its
letters; research plan dirty Back asks, discard leaves a
"Show the plan again" note (never a server rejection), reopen
restores the plan, clean Back hides it, next Back goes to
Chat; storyboard 'Title | a | b | 3' keeps body 'a | b', bad
seconds refuse plainly naming the scene with nothing posted;
download link measures 44px; no horizontal overflow.

Honest unchecked: live provider/media-engine/mailbox/mic legs,
Windows GUI/WebView2, owner laptop/phone retest. Always-visible
media/studio/design forms keep their words on Back-to-previous-
tab (no opened-editor boundary to close). Busy save/approve
Back-refusal is source-guarded (pendingSaves/deciding) but not
browser-timed with a delayed server.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_shared_inline_editor_back_helper_invariants():
    src = _read("js/shared/inline_editor_back.js")
    # Navigated-away editors let Back continue; one closer per
    # element so re-renders never stack duplicates.
    assert "if (!rec.visible()) { history.back(); return; }" in src
    assert "const records = new WeakMap();" in src
    assert "pushOverlayHistory(rec.closer)" in src
    assert "popOverlayHistory(rec.closer)" in src
    # Details editors: Back closes only the section, focus to
    # summary, manual close disarms.
    assert "details.open = false;" in src
    assert "disarmInlineEditorBack(details)" in src


def test_document_editor_back_is_back_to_list():
    src = _read("js/features/create/hub.js")
    assert "armInlineEditorBack(root, {" in src
    assert "editorVisible(wrap.querySelector('.create-editor'))" in src
    # Dirty asks the same question, newer words kept, busy
    # save/delete/export refuses and re-arms.
    assert "Discard unsaved changes?" in src
    assert "Your document changed while you were deciding" in src
    assert "pendingSaves.has(a.id) || deletingArtifact" in src
    assert "Wait for that to finish, then go back." in src
    # Old version returns to current before the list; Contents
    # and Review panels arm above the editor.
    assert "if (viewVersion) {" in src
    assert "armInlineEditorBack(nav, {" in src
    assert "armInlineEditorBack(reviewPanel, {" in src
    assert "wireAllDetailsBack(wrap);" in src
    # Delete close restores header/job line/focus like Back.
    assert src.count("root.querySelector('#createNewBtn')?.focus();") >= 2
    # Title over 200 refuses plainly instead of silent cut.
    assert "That title is too long" in src
    assert "Titles can be up to 200 characters" in src


def test_slide_and_sheet_inline_back_cancels_like_escape():
    slide = _read("js/features/create/slide_editor.js")
    assert slide.count("armInlineEditorBack(area, {") == 2  # text + table
    assert "const armTableBack = () => armInlineEditorBack(area, {" in slide
    assert "armTableBack(); // still editing: Back stays armed" in slide
    assert "Edit cancelled — the words are as they were" in slide
    assert slide.count("disarmInlineEditorBack(area);") == 2
    sheet = _read("js/features/create/spreadsheet.js")
    assert "armInlineEditorBack(input, {" in sheet
    assert "disarmInlineEditorBack(input);" in sheet
    # Cancel restores the formula bar to the cell's own words.
    assert sheet.count("formulaInput.value = cellAt(row, col).v || '';") == 2


def test_research_plan_back_never_decides_and_reopens():
    src = _read("js/features/knowledge/research.js")
    assert "armInlineEditorBack(card, {" in src
    assert "Discard your plan edits?" in src
    assert "Your newer plan words were kept." in src
    assert "Wait for that decision to finish, then go back." in src
    assert "Show the plan again" in src
    assert "nothing was searched" in src
    # Approve disarms; display() disarms a replaced card.
    assert "disarmInlineEditorBack(card);" in src
    assert "disarmInlineEditorBack(activePlanCard)" in src
    # Result sections are Back-closable details.
    assert "wireDetailsBack(details);" in src
    # Display robustness: no crash on missing token counts,
    # source ids, or malformed double-check answers.
    assert "'not reported'" in src
    assert "source.source_id || 'Source'" in src
    assert "Array.isArray(data?.claims)" in src


def test_media_studio_design_poster_details_and_plain_limits():
    studio = _read("js/features/media/studio.js")
    assert "wireAllDetailsBack(container);" in studio
    assert "This diagram is valid" in studio
    assert "supportedFixes" in studio
    assert "JSON.stringify(result, null, 2)" not in studio
    for label in ("The description", "The lyrics",
                  "The model name", "The service address"):
        assert label in studio
    media = _read("js/features/media/media.js")
    assert "at most 20 can be edited together" in media
    assert "Paste one complete link starting with http://" in media
    assert "must last 1 to 30 seconds" in media
    assert "parts.slice(1, -1).join(' | ')" in media
    assert "Number(seconds) || 3" not in media
    design = _read("js/features/design/design-studio.js")
    assert "wireAllDetailsBack(bodyEl);" in design
    assert "schedulePersistDraft" in design
    assert "window.addEventListener('pagehide', flushPersistOnHide)" in design
    poster = _read("js/features/design/poster-canvas.js")
    assert "wireAllDetailsBack(bodyEl);" in poster
    assert "wireDetailsBack(box.querySelector('details'))" in poster
    # Hindi titles keep letters + combining marks in filenames.
    assert r"[^\p{L}\p{M}\p{N}_-]+" in poster
    # Download links are 44px targets (deferred surfaces CSS).
    css = _read("css/surfaces.css")
    assert ".media-download-link{display:inline-flex;align-items:center;" \
        "min-height:44px;}" in css
    assert media.count('class="media-download-link"') == 2
    assert studio.count('class="media-download-link"') == 3


def test_storyboard_backend_refuses_instead_of_cutting():
    from mainfiles.backend.storyboard_video import (
        StoryboardError,
        _scene_text_lines,
        validate_scenes,
    )
    with pytest.raises(StoryboardError, match="title is too long"):
        validate_scenes([{"title": "x" * 121}])
    with pytest.raises(StoryboardError, match="words are too long"):
        validate_scenes([{"title": "t", "body": "y" * 601}])
    # Every validated word reaches the card, even at the caps
    # and with one unbroken 600-character word.
    scene = validate_scenes([{
        "title": " ".join(["word"] * 24),
        "body": " ".join(["story"] * 100), "seconds": 5}])[0]
    layout = _scene_text_lines(scene)
    assert " ".join(layout["title_lines"]).split() == scene["title"].split()
    assert " ".join(layout["body_lines"]).split() == scene["body"].split()
    unbroken = validate_scenes([{"title": "t", "body": "x" * 600}])[0]
    layout = _scene_text_lines(unbroken)
    assert sum(len(line) for line in layout["body_lines"]) == 600


def test_first_load_pin_unchanged_lazy_editors():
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
    names = {p.name for p in seen}
    assert "inline_editor_back.js" not in names
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total == 420938, total  # Web layout and buttons, budget 455000
    assert 455_000 - total >= 600  # 34,427 B headroom


def _setup(page, posts):
    def api(route):  # noqa: PLR0911 - one response per test endpoint
        url, method = route.request.url, route.request.method
        if method == "POST":
            try:
                posts.append((url, route.request.post_data_json))
            except Exception:
                posts.append((url, None))
        if "/api/artifacts" in url and method == "POST" \
                and url.rstrip("/").endswith("artifacts"):
            return route.fulfill(json={"id": "doc1"})
        if "/api/artifacts/doc1" in url:
            return route.fulfill(json={
                "id": "doc1", "title": "My doc", "type": "doc",
                "content": "# Hello\n\nBody words", "version": 1,
                "revision_id": "r1"})
        if "/api/media-edit/capabilities" in url:
            return route.fulfill(json={
                "available": True,
                "operations": [{"id": "audio_volume_fade",
                                "label": "Volume / fade", "note": ""}],
                "fetch_url": {"available": True, "note": ""},
                "storyboard_video": {"available": True, "note": ""}})
        if "/api/media-jobs" in url and method == "GET":
            return route.fulfill(json={"jobs": [{
                "id": "mj1", "kind": "image", "status": "succeeded",
                "title": "Pic",
                "result": {"images": [{"url": "/x.png"}]}}], "total": 1})
        if "/api/media-jobs" in url:
            return route.fulfill(json={"id": "mj2", "status": "queued"})
        if "/api/media-gen/status" in url:
            return route.fulfill(json={
                "video": {"configured": False},
                "music": {"configured": False}})
        if "/api/research/search-provider" in url:
            return route.fulfill(json={
                "provider": "duckduckgo", "enabled": True})
        if "/api/research/jobs" in url and method == "POST" \
                and url.rstrip("/").endswith("jobs"):
            return route.fulfill(json={
                "id": "rj1", "question": "Q?", "status": "planned",
                "plan_status": "pending",
                "plan_steps": [{"id": "s1", "text": "search one",
                                "original_text": "search one"}]})
        if "/api/research/jobs" in url:
            return route.fulfill(
                json={"jobs": [], "total": 0, "has_more": False})
        return route.fulfill(json={})
    page.route("**/api/**", api)
    from tests.workspace_browser import mount
    mount(page)
    page.evaluate("""async () => {
      const tabs = await import('/js/features/tabs/tabs.js');
      tabs.registerTabRenderer('create', async (b) => {
        const m = await import('/js/features/create/hub.js');
        await m.renderCreateHub(b); });
      tabs.registerTabRenderer('knowledge', async (b) => {
        const m = await import('/js/features/knowledge/knowledge.js');
        await m.renderKnowledgeTab(b); });
      window.__tabs = tabs;
    }""")
    page.wait_for_timeout(400)


def _vis(page, sel):
    return page.evaluate(
        f"(()=>{{const e=document.querySelector({sel!r});"
        "return !!e&&e.getClientRects().length>0})()")


def _back(page):
    page.go_back()
    page.wait_for_timeout(600)


def _confirm(page, pattern):
    page.evaluate(
        "[...document.querySelectorAll('.confirm-overlay button')]"
        f".find(b=>/{pattern}/i.test(b.textContent))?.click()")
    page.wait_for_timeout(500)


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 900)])
def test_browser_back_journeys(width, height):
    from tests.workspace_browser import shell
    posts = []
    with shell(width, height) as page:
        _setup(page, posts)
        page.evaluate("window.__tabs.showTool('create.documents')")
        page.wait_for_selector("#createNewBtn")
        page.wait_for_timeout(500)
        page.click("#createNewBtn")
        page.wait_for_timeout(300)
        page.evaluate(
            "document.querySelector('[data-newtype=\"doc\"]').click()")
        page.wait_for_selector("#ceContent")
        page.wait_for_timeout(400)
        page.fill("#ceContent", "# Hello\n\nEdited words here")
        page.wait_for_timeout(200)
        _back(page)
        assert _vis(page, ".confirm-overlay")
        assert not _vis(page, "#chatView")
        _confirm(page, "keep|cancel")
        assert _vis(page, "#ceContent")
        assert "Edited words" in page.input_value("#ceContent")
        _back(page)
        _confirm(page, "discard")
        assert _vis(page, "#createNewBtn")
        assert _vis(page, ".create-hub-header")
        assert page.evaluate("document.activeElement?.id") == "createNewBtn"
        _back(page)  # no dead Back: previous tab
        assert _vis(page, "#chatView")
        # Studio details close last-opened first, words kept.
        page.evaluate("window.__tabs.showTool('create')")
        page.wait_for_timeout(500)
        page.click('[data-open-tool="create.media"]')
        page.wait_for_selector("#mjText")
        page.wait_for_timeout(600)
        # Deferred surfaces CSS flips on in the real app after
        # sign-in; flip it here to measure the download target.
        page.evaluate(
            "document.querySelector('#surfaceStyles').media='all'")
        page.wait_for_timeout(400)
        height_px = page.evaluate(
            "document.querySelector('.media-download-link')"
            "?.getBoundingClientRect().height")
        assert height_px >= 44
        # Storyboard keeps pipes in words, refuses bad seconds.
        posts.clear()
        page.fill("[data-r2-scenes]", "Title | a | b | 3\nTwo | words | soon")
        page.evaluate("document.querySelector('[data-r2-story]').click()")
        page.wait_for_timeout(400)
        assert not [p for p in posts if "media-jobs" in p[0]]
        page.fill("[data-r2-scenes]", "Title | a | b | 3")
        page.evaluate("document.querySelector('[data-r2-story]').click()")
        page.wait_for_timeout(500)
        sent = [p[1] for p in posts if "media-jobs" in p[0]]
        assert sent and sent[-1]["scenes"] == [
            {"title": "Title", "body": "a | b", "seconds": 3}]
        page.evaluate("window.__tabs.showTool('create.studio')")
        page.wait_for_selector("#studioText")
        page.wait_for_timeout(600)
        page.evaluate(
            "document.querySelector('#studioDiagram')"
            ".closest('details').open=true")
        page.wait_for_timeout(200)
        page.fill("#studioDiagram", '{"x":1}')
        page.evaluate(
            "document.querySelector('#studioDub')"
            ".closest('details').open=true")
        page.wait_for_timeout(200)
        _back(page)
        assert page.evaluate(
            "!document.querySelector('#studioDub').closest('details').open")
        assert page.evaluate(
            "document.querySelector('#studioDiagram')"
            ".closest('details').open")
        _back(page)
        assert page.evaluate(
            "!document.querySelector('#studioDiagram')"
            ".closest('details').open")
        assert page.input_value("#studioDiagram") == '{"x":1}'
        assert not _vis(page, "#chatView")
        assert page.evaluate(
            "document.documentElement.scrollWidth-innerWidth") == 0
    with shell(width, height) as page:
        _setup(page, [])
        page.evaluate("window.__tabs.showTool('knowledge')")
        page.wait_for_timeout(1200)
        page.evaluate(
            "()=>{const b=[...document.querySelectorAll('button')]"
            ".find(x=>x.textContent.trim().startsWith('Research'));"
            "b?.click()}")
        page.wait_for_timeout(1200)
        page.fill("[data-research-form] textarea", "What is best?")
        page.wait_for_timeout(300)
        page.click("[data-review-plan]")
        page.wait_for_timeout(900)
        assert _vis(page, ".ca-plan-card")
        page.fill(".ca-plan-step textarea", "edited search one")
        _back(page)
        assert _vis(page, ".confirm-overlay")
        assert not _vis(page, "#chatView")
        _confirm(page, "keep|cancel")
        assert page.input_value(
            ".ca-plan-step textarea") == "edited search one"
        _back(page)
        _confirm(page, "discard")
        assert _vis(page, "[data-plan-hidden]")
        assert not _vis(page, "#chatView")
        page.evaluate(
            "document.querySelector('[data-plan-hidden] button').click()")
        page.wait_for_timeout(500)
        assert _vis(page, ".ca-plan-card")
        assert page.input_value(".ca-plan-step textarea") == "search one"
        _back(page)
        assert _vis(page, "[data-plan-hidden]")
        _back(page)
        assert _vis(page, "#chatView")
