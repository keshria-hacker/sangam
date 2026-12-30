"""Round Y lane H: explicit New Chat survives reload.

CI browser-release failed late (554 PASS) at the workspace-
memory restart journey: split Documents+Chat, reload, click
New Chat, reload again — the old conversation was back.
Reproduced in real Chromium under CPU throttling and traced
with localStorage writes: the chat just left held a draft
("Keep the draft when dragging Chat"), and boot's newest-
draft rule (FIX50-E/RW-B) reopened it over the explicit New
Chat. The empty-messages check only passed when the reopen
rendered slowly enough to miss it. Pre-existing race, not a
Round Y regression (RW-B is in the pre-Round-Y base; Round Y
touched neither draft_recovery.js nor chat.js).

Fix: an explicit New Chat stamps the new-chat home (null) as
the newest draft home, preserved across draft snapshots
(pagehide included); boot honours the marker, while a saved
draft typed later still wins by its newer stamp. The held
draft itself is kept for a manual reopen.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT_JS = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
DRAFT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
            / "draft_recovery.js").read_text(encoding="utf-8")
SMOKE = (ROOT / "tests/e2e/verify_app_smoke.py").read_text(encoding="utf-8")


def test_explicit_new_chat_stamps_newest_draft_home():
    assert "export function markExplicitNewChat()" in DRAFT_JS
    branch = DRAFT_JS[DRAFT_JS.index("export function markExplicitNewChat"):]
    branch = branch[:branch.index("\n}\n")]
    # Marker beats every existing draft version, opt-out wins,
    # and the held drafts themselves are not deleted.
    assert "Math.max(stamp(), newest + 1)" in branch
    assert "['main', null, t, writerId]" in branch
    assert "if (!enabled || !storageKey) return" in branch
    assert "saved.drafts" not in branch


def test_boot_honours_marker_but_later_saved_draft_wins():
    branch = DRAFT_JS[DRAFT_JS.index("function newestDraft"):]
    branch = branch[:branch.index("\n}\n")]
    # Marker only wins when strictly newer than every saved
    # draft, and never for the saved-only lookup.
    assert "markerT > 0 && markerT > bestT" in branch
    assert "if (!savedOnly && best?.chatId !== null" in branch
    assert "return { chatId: null }" in branch


def test_marker_survives_draft_snapshots():
    # saveRecoverableDrafts rebuilds version entries from the
    # drafts present; without this the pagehide snapshot after
    # New Chat would drop the marker before the reload reads it.
    assert "scope === 'main' && versions.has('')" in DRAFT_JS
    assert "!next.some((entry) => entry[0] === null)" in DRAFT_JS


def test_start_new_chat_marks_only_explicit_pinned():
    branch = CHAT_JS[CHAT_JS.index("async function startNewChat("):]
    branch = branch[:branch.index("releaseInlineChatAudio")]
    # After the mid-reply refusal, never on boot's preserve
    # path, never from a workspace chat instance.
    assert branch.index("plainReplyInFlight()") < branch.index(
        "markExplicitNewChat()")
    assert "if (!preserveDraft && isPinned) markExplicitNewChat();" in branch


def test_opening_saved_chat_clears_marker():
    # Boot itself starts a new chat when nothing is remembered;
    # that marker must not then block the remembered chat on
    # the next reload once the person opens it explicitly
    # (measured: split Documents+Chat reload lost the chat).
    assert "export function clearExplicitNewChatMarker()" in DRAFT_JS
    branch = CHAT_JS[CHAT_JS.index("async function openConversation("):]
    branch = branch[:branch.index("ensureKnownWorkspaceFiles()")]
    assert "if (isPinned) clearExplicitNewChatMarker();" in branch
    # A real new-chat draft keeps its own version entry.
    clear = DRAFT_JS[DRAFT_JS.index(
        "export function clearExplicitNewChatMarker"):]
    clear = clear[:clear.index("\n}\n")]
    assert "saved.drafts.some(([id]) => id === null)" in clear


def test_smoke_empty_check_cannot_race_pass():
    branch = SMOKE[SMOKE.index("page.locator('#newChatBtn').click()",
                               SMOKE.index(
                                   "PASS: default Chat restores")):]
    branch = branch[:branch.index(
        "PASS: workspace memory restores the active conversation")]
    # The settle wait sits between the reload's chat-list proof
    # and the empty assertion, so a late reopen is caught.
    assert branch.index("to_be_visible(timeout=30000)") < branch.index(
        "page.wait_for_timeout(2500)") < branch.rindex(
        "expect(page.locator('#messages')).to_be_empty()")
