"""P4-G6 (G-01): composer-draft preservation pins.

The behaviour itself is proven in real Chromium by
tests/e2e/probe_p4_g6_composer_draft.py (default-on, unsent reload,
forced failure, reload mid-turn, success clears, explicit opt-out).
These pins guard the contract in the source so a refactor cannot quietly
revert to opt-in sessionStorage or clear the prompt before the outcome:

- D-G01-2: account/API-scoped localStorage, default ON, explicit opt-out
  stored separately, sign-out removes recoverable text.
- D-G01-3: the exact typed text is held as a pending submitted draft
  before the composer clears, cleared only on success, restored to the
  composer on plain error / reload.
- The server no-save contract is unchanged (no backend file touched by
  this batch; test_clarification.py still pins failed-turn no-save).
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRAFT = (ROOT / "mainfiles/frontend/js/features/chat/draft_recovery.js").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
AUTH = (ROOT / "mainfiles/frontend/js/features/auth/auth.js").read_text(encoding="utf-8")
PRIVACY = (ROOT / "mainfiles/frontend/js/features/settings/privacy.js").read_text(encoding="utf-8")


def test_draft_recovery_is_default_on_local_storage():
    assert "localStorage.getItem(preferenceKey) !== 'disabled'" in DRAFT
    assert "localStorage.setItem(storageKey, snapshot)" in DRAFT
    # Legacy opt-in sessionStorage snapshots migrate, never silently drop.
    assert "sessionStorage.getItem(storageKey)" in DRAFT
    assert "writeSnapshot(legacy)" in DRAFT
    # Explicit opt-out is a stored preference, distinct from no snapshot.
    assert "localStorage.setItem(preferenceKey, 'disabled')" in DRAFT
    assert "localStorage.setItem(preferenceKey, 'enabled')" in DRAFT


def test_sign_out_removes_recoverable_text_but_keeps_preference():
    assert "export function clearDraftRecoveryForLogout()" in DRAFT
    assert "clearDraftRecoveryForLogout();" in AUTH
    logout_clear = DRAFT.split("clearDraftRecoveryForLogout", 1)[1]
    # FIX3-CHAT: the in-memory key is forgotten on logout so the next
    # account re-keys, but the stored preference itself is kept.
    assert "removeItem(preferenceKey)" not in logout_clear
    assert "preferenceKey = null" in logout_clear


def test_pending_submitted_draft_api_is_validated_and_scoped():
    for name in (
        "savePendingSubmittedDraft",
        "readPendingSubmittedDraft",
        "clearPendingSubmittedDraft",
        "clearPendingSubmittedDraftsForChat",
    ):
        assert f"export function {name}" in DRAFT
    assert "MAX_PENDING_LENGTH = 100_000" in DRAFT
    assert "pending: validPending(saved.pending)" in DRAFT


def test_submit_holds_exact_text_before_clearing_composer():
    hold = CHAT.index("rememberPendingSubmittedDraft(originChatId, draft")
    clear = CHAT.index("elements.messageInput.value = '';", hold)
    assert hold < clear


def test_success_clears_and_plain_error_restores_pending():
    # Normal stream success paths clear only on completion.
    assert "completePendingDraft(pendingDraftId);" in CHAT
    assert "completePendingDraft(pendingDraft?.id);" in CHAT
    # Plain provider/network error returns the exact text to the composer
    # and clears the duplicate interrupted-transcript snapshot.
    assert "restorePendingSubmittedDraft(genChatId, pendingDraftId)" in CHAT
    assert "clearInterruptedReply(genChatId, tabId);" in CHAT
    # Agent and council modes follow the same lifecycle.
    assert CHAT.count("restorePendingSubmittedDraft(originChatId, pendingDraft?.id)") >= 4


def test_reload_restores_pending_into_composer():
    # Pinned new-chat view, saved conversation open, and workspace tabs.
    assert "restorePendingSubmittedDraft(null);" in CHAT
    assert "restorePendingSubmittedDraft(chatId);" in CHAT
    # Newer typed text is never overwritten by the restored prompt.
    assert "`${pending.text}\\n\\n${base}`" in CHAT


def test_privacy_copy_states_default_on():
    assert "Chat draft recovery is on by default" in PRIVACY
    assert "stores text in this browser for the signed-in account" in PRIVACY
