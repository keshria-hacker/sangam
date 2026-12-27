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


def test_preserved_new_chat_draft_is_not_remembered_twice():
    # Seam regression, second half: boot restores the new-chat
    # draft into the composer, then startNewChat(preserveDraft)
    # remembered the same words into the draft map. After the
    # words were replaced and sent, New chat resurfaced the
    # stale copy (and blocked the default composer mode).
    branch = CHAT_JS[CHAT_JS.index("async function startNewChat("):]
    branch = branch[:branch.index("temporaryMode = false")]
    assert "(!preserveDraft || getActiveChatId() !== null)" in branch
    assert "rememberComposerDraft()" in branch


def test_held_older_draft_survives_boot_opening_newer_draft():
    # Seam regression, third half: at boot the older new-chat
    # draft is held in the draft map while the newer saved-chat
    # draft takes the composer. Opening that saved chat called
    # rememberComposerDraft with an empty box, which deleted
    # the held draft — the words were lost, not just hidden.
    branch = CHAT_JS[CHAT_JS.index("function rememberComposerDraft"):]
    branch = branch[:branch.index("function restoreComposerDraft")]
    assert "composerDrafts.delete(id)" not in branch
    assert "composerDrafts.set(id" in branch


def test_smoke_reload_sets_draft_recovery_precondition():
    # Seam regression: the full smoke sequence's Privacy block
    # leaves Chat draft recovery opted out for the rest of the
    # run, so the design-preview reload persisted nothing and
    # the caller's draft assertion failed on an empty composer
    # (product correctly honouring the opt-out). The reload
    # proof must enable recovery first and restore the prior
    # state afterwards, in that order around the reload.
    assert "leaves all three off for the rest of the run" in SMOKE
    branch = SMOKE[SMOKE.index("proj-browser-empty"):]
    branch = branch[:branch.index("PASS: empty and partially broken")]
    enable = branch.index("_set_chat_draft_recovery(page, True)")
    reload_at = branch.index("page.reload()")
    restore = branch.index(
        "_set_chat_draft_recovery(page, recovery_was_enabled)")
    assert enable < reload_at < restore
    assert "recovery_was_enabled = _chat_draft_recovery_enabled(page)" \
        in branch
    # The caller still asserts the draft itself after the reload;
    # the precondition fix must not weaken that assertion away.
    assert "expect(composer_image).to_have_value(" \
        "'Keep the Chat draft while opening Studio')" in SMOKE[
            SMOKE.index("verify_design_previews(page, browser, "
                        "frontend_url, backend_url, db_path=db_path)"):]
    # The reload also drops tabs opened before it (workspace
    # memory off), so the later leftover-Documents-tab cleanup
    # must tolerate the tab already being gone.
    assert "if leftover_doc.count():" in SMOKE
    # Per-conversation recovery block: the saved-chat draft is
    # typed after the blank-conversation draft, so newest-wins
    # boot shows it first; the blank draft returns via New chat.
    block = SMOKE[SMOKE.index("Recover this blank-conversation draft"):]
    block = block[:block.index("Chat text recovers per conversation")]
    newest = block.index(
        "expect(composer).to_have_value('Recover this conversation draft')")
    blank = block.index(
        "expect(composer).to_have_value('Recover this blank-conversation draft')")
    assert newest < blank
