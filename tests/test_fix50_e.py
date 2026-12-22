"""FIX50-E: customer E2E journeys + defect found.

Journeys: tests/e2e/probe_fix50_e2e.py (J01-J13 + J07b, real
qwen2.5:0.5b): welcome->create account->chat, transparent
output measured, suggestion chip click, draft preserved +
reload restore, analyze/research/code streams, code ask +
Run, stop generating, length Continue, customization preset
persists, logout/wrong-password/login, no-model honest.

Defect fixed: a draft typed in a saved chat was stored on
reload but never shown — boot landed on a new chat and the
words only returned if the customer reopened that chat by
hand (reproduced: composer empty after reload, draft still in
localStorage; one run resurfaced the first sent prompt
instead). That broke the "Recover Chat drafts on reload"
promise in Settings > Privacy. Boot now reopens the chat
holding the newest recoverable draft (only when it is still
in the chat list), so the prompt is back in the composer, in
its conversation.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "mainfiles/frontend/js/app.js").read_text(encoding="utf-8")
DRAFT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
            / "draft_recovery.js").read_text(encoding="utf-8")


def test_draft_chat_id_picks_newest_saved_chat_draft():
    assert "export function readRecoverableDraftChatId" in DRAFT_JS
    branch = DRAFT_JS[DRAFT_JS.index(
        "readRecoverableDraftChatId"):]
    branch = branch[:branch.index("\n}\n")]
    # Only saved-chat drafts (null new-chat drafts restore in
    # place), newest by stored version stamp.
    assert "CHAT_ID.test(id)" in branch
    assert "metaFor(saved.draftVersions, 'main')" in branch
    assert "t >= bestT" in branch
    # Draft recovery opt-out still wins.
    assert "if (!enabled || !storageKey) return null" in branch


def test_boot_reopens_draft_chat():
    assert "readRecoverableDraftChatId" in APP_JS
    branch = APP_JS[APP_JS.index("const draftChat"):]
    branch = branch[:branch.index("preserveDraft: true")]
    # Remembered workspace chat still wins; a deleted/archived
    # draft chat (not in the list) falls back to a new chat
    # instead of opening an error screen.
    assert "rememberedChat ? null" in branch
    assert "getChats().some((c) => c.id === draftChat)" in branch
    assert "openDefaultChatConversation(reopenChat)" in branch


def test_probe_covers_customer_journeys():
    PROBE = (ROOT / "tests/e2e/probe_fix50_e2e.py").read_text(encoding="utf-8")
    for needle in ("J02 welcome", "create account UI",
                   "J03 chat answers", "transparent measured",
                   "J04 suggestion chip", "J05 draft preserved",
                   "J06 analyze/research/code",
                   "J07 code ask in UI", "run-code-btn",
                   "J07b stop generating",
                   "J08 length-limited", "continue-reply-btn",
                   "J09 customization preset",
                   "J10 logout", "wrong password",
                   "J11 no-model", "connect a model",
                   "data-theme-preset", "chat-followup-chip"):
        assert needle in PROBE, needle
