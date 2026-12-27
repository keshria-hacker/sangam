"""Round W lane B: newest draft visible after reload, never hidden.

Residual: a new-chat draft could stay hidden behind the
remembered chat after reload (words recoverable only via New
chat), and a saved-chat draft newer than an older new-chat draft
stayed hidden behind that older draft pre-filled in the composer.
Reproduced in real Chromium (desktop + 390px, workspace memory
on): newest saved-chat draft lost to the older new-chat draft.
Boot now decides from the stored newest draft (new chat
included), which wins over the remembered chat; the older
new-chat draft no longer pre-fills the composer in that case.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "mainfiles/frontend/js/app.js").read_text(encoding="utf-8")
CHAT_JS = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
DRAFT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
            / "draft_recovery.js").read_text(encoding="utf-8")
SMOKE = (ROOT / "tests/e2e/verify_app_smoke.py").read_text(encoding="utf-8")


def test_newest_draft_includes_new_chat_drafts():
    branch = DRAFT_JS[DRAFT_JS.index("function newestDraft"):]
    branch = branch[:branch.index("\n}\n")]
    # Null (new chat) is a real draft home, saved ids validated,
    # newest by stored version stamp; opt-out still wins.
    assert "id !== null && !CHAT_ID.test(id)" in branch
    assert "versions.get(idKey(id))" in branch
    assert "t >= bestT" in branch
    assert "if (!enabled || !storageKey) return null" in branch
    assert "export function readNewestRecoverableDraft" in DRAFT_JS


def test_boot_newest_draft_wins_over_remembered_chat():
    branch = APP_JS[APP_JS.index("const newestDraft"):]
    branch = branch[:branch.index("preserveDraft: true")]
    assert "readNewestRecoverableDraft()" in branch
    # Remembered chat only when there is no stored draft at all.
    assert "(newestDraft ? null : rememberedChat)" in branch
    # A draft chat gone from the list falls back visibly, and a
    # new-chat draft not yet in the box is restored, not hidden.
    assert "getChats().some((c) => c.id === draftChat)" in branch
    assert "await chatStartNewChat();" in branch
    # Words typed during boot are still never yanked away.
    assert "!wordsInBox" in branch


def test_older_new_chat_draft_does_not_block_newer_saved_draft():
    branch = CHAT_JS[CHAT_JS.index("applyRestoredDrafts"):]
    branch = branch[:branch.index("recoverInterruptedReply")]
    assert "!readNewestRecoverableDraft()?.chatId" in branch
    assert "restoreComposerDraft(null)" in branch


def test_smoke_reloads_at_phone_width_instead_of_avoiding_it():
    # The Round V workaround (resize without reload, because reload
    # hid the caller's new-chat draft) is now a real reload proof.
    assert "without reload: reloading here would" not in SMOKE
    branch = SMOKE[SMOKE.index("proj-browser-empty"):]
    branch = branch[:branch.index("PASS: empty and partially broken")]
    assert "page.reload()" in branch
    assert "'width': 390" in branch
