"""Round P lane A: shell residuals (title, landing focus, tab bar).

Real-Chromium evidence (isolated backend, mock provider, desktop
1280x800 + phone 390x844):

1. Browser title: a slow pinned-chat reply finishing while Settings
   was open renamed the browser tab from "Settings — Sangam" to the
   chat title. The chat wrote document.title directly whenever it
   was the pinned (main) workspace, active or not. Chat titles now
   go through tabs.setChatTitle: shown only while Chat is active,
   otherwise remembered so returning to Chat shows the finished
   title, not the stale "Generating…" saved on the way out.

2. Public-links landing: Settings search "public link" -> "Review
   public conversation links" opened and focused the summary only
   after the whole Data overview section settled (3.8s desktop,
   1.7s phone), though the summary is rendered at once while the
   section keeps loading ledgers/counts. A field already on the
   page now opens/focuses immediately and is re-centred after
   settling if focus stayed on it; a field that appears only after
   loading still waits for the section to be ready.

3. Tab bar overlap: .app-shell/.tab-strip/.tool-view used
   overflow:hidden, which is still a scroll container — scrolling
   it (focus/scrollIntoView/programmatic) slid Settings header
   buttons under the tab bar (measured Export/Import/Reset at
   top -25 under a 37px strip, General half-covered) with no way
   to scroll back. overflow:clip clips without becoming a
   scroller; the real scrollers gain scroll-padding-top so
   landings clear their top edge.

Fresh journeys verified working as-is in the same probes:
welcome -> wrong password (plain error, username kept) -> sign in,
draft kept across reload, chat send/stream, Stop -> Continue reply
joins the same reply, edit message, regenerate (Version 2 of 2),
Thinking shows the real connecting step, code block Copy/Run
(42 printed)/Download, attachment chip + named source, Analyze
mode plain one-number answer, suggestions request answered
(no chips for the mock reply), no page errors, no overflow.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_chat_title_never_renames_another_tab():
    chat = _read("js/features/chat/chat.js")
    tabs = _read("js/features/tabs/tabs.js")
    # The pinned chat no longer writes the browser title itself.
    assert "document.title" not in chat
    assert "setChatTitle('Generating… — Sangam')" in chat
    assert chat.count("setChatTitle(") == 3  # generating, finished, auto-title
    assert "openToolTab, setChatTitle, switchTab" in chat
    # Tabs own the title: shown only while Chat is active, else saved
    # for the return (switchTab restores savedChatTitle on main).
    assert "export function setChatTitle(title)" in tabs
    assert "savedChatTitle = title;" in tabs
    assert "if (activeTabId === 'main') document.title = title;" in tabs
    assert "if (isMain && savedChatTitle) document.title = savedChatTitle;" in tabs


def test_settings_landing_focuses_field_already_on_page():
    page = _read("js/features/settings/settings_page.js")
    # Immediate attempt first; waiting for the section is the fallback
    # for a field that only appears after loading.
    assert "if (focusField()) {" in page
    assert "Promise.resolve(sectionReady.get(target)).then(focusField);" in page
    # The old shape — focus only inside the ready promise — is gone.
    assert "Promise.resolve(sectionReady.get(target)).then(() => {\n      // A slow section" not in page
    # Focus on the landed field still counts as "hasn't moved on", so
    # the post-settle re-centre can run without stealing focus back.
    assert "target.contains(document.activeElement)" in page
    assert "document.activeElement.scrollIntoView({ block: 'center' });" in page
    # Summary landings still open their details (public links).
    assert "if (details && field.tagName === 'SUMMARY') details.open = true;" in page


def test_shell_containers_clip_instead_of_scrolling_under_tab_bar():
    css = _read("css/style.css")
    assert ".app-shell{display:flex; height:100vh; height:100dvh; overflow:hidden; overflow:clip;" in css
    assert "overflow:hidden; overflow:clip; position:relative;\n  transition:background" in css
    assert "background:var(--surface-raised); overflow:hidden; overflow:clip;" in css
    # Real scrollers keep landings clear of their top edge.
    assert ".tool-view-body{flex:1; overflow-y:auto;" in css
    assert "scroll-padding-top:var(--space-6);}" in css
    surfaces = _read("css/surfaces.css")
    assert ".sp-list{display:flex;" in surfaces
    assert "scroll-padding-top:var(--space-6);}" in surfaces
