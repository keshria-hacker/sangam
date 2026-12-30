"""P51-UI44: chat parity round 44.

Thinking hide/expand must be honoured at done-time, version-pager
actions must act on the version on screen, Workflow/Ask-other-models
must use this reply's prompt (not the latest), empty/dead actions
must say so, save-as-prompt/feedback-style creates fire once,
follow-up chips must not go stale or double-send, quality
check/rewrite must not race, and chat touch targets meet 44px.
Static pins in rounds 17-43 style; behaviour probe-verified.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CHAT = _read("js/features/chat/chat.js")
VIEW = _read("js/features/chat/message_view.js")
SCHEMA_JS = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
CSS = _read("css/style.css")


def test_thinking_pref_honoured_at_done_and_hide_never_renders():
    # Done phase is called without opts; the pref must be stored on
    # the panel at creation or Expand auto-collapses and Hide leaks
    # reasoning when the steps are expanded.
    assert "thinkingDisplay" in VIEW
    assert "section.dataset.thinkingDisplay" in VIEW
    body = VIEW.split("function renderPendingReasoning")[1][:500]
    assert "hide" in body


def test_version_pager_actions_use_viewed_text():
    assert "_viewedText" in VIEW
    # Copy reads the viewed version, not the unseen current reply.
    assert "node?._viewedText" in VIEW or "node._viewedText" in VIEW
    # Restore cannot be navigated away from mid-save.
    assert "prev.disabled = next.disabled = true" in VIEW


def test_workflow_and_multi_ask_use_this_replys_prompt():
    assert "promptForReply" in VIEW
    # The old latest-question lookup must be gone from both paths.
    assert "reverse().find((m) => m.role === 'user')" not in VIEW
    assert ".filter((x) => x.role === 'user').at(-1)" not in VIEW


def test_empty_and_dead_actions_say_so():
    assert "Nothing to quote" in CHAT
    assert "Nothing to download" in CHAT
    assert "Works once this reply is done" in CHAT


def test_save_as_prompt_fires_once():
    body = VIEW.split("save-prompt-msg-btn')?.addEventListener")[1][:900]
    assert "disabled" in body


def test_followup_chips_not_stale_or_double_sent():
    body = CHAT.split("async function loadFollowupChips")[1][:4200]  # P51B89-C: guard moved deeper
    assert "getMessages().at(-1) !== last" in body
    assert "typeof text === 'string'" in body
    assert "chip.disabled = true" in body
    assert "loadFollowupChips(getActiveChatId())" in CHAT


def test_quality_check_rewrite_do_not_race_or_fake_copy():
    assert "qualityBusy" in VIEW
    assert "Nothing to copy" in VIEW.split("quality-copy-btn')?.addEventListener")[1][:400]


def test_quote_style_setting():
    assert "quoteStyle" in SCHEMA_JS
    assert '"quoteStyle"' in CORE
    assert '"quoteStyle"' in BACKEND
    assert "quoteStyle" in CHAT


def test_mobile_floors_for_chat_chips_and_rows():
    tail = CSS.rsplit("P51-UI44", 1)[-1]
    assert "P51-UI44" in CSS
    for sel in (".chat-followup-chip", ".chat-branch-row",
                ".file-chip-remove", ".floating-quick-actions button"):
        assert sel in tail


def test_design_records_ui44():
    assert "actions use the version on screen" in DESIGN
    assert "Touch targets at least **44px**" in DESIGN


def test_more_menu_compact_grouped_counters_out():
    """P51-FIX: owner laptop photo — the More panel took a third of
    the screen. It is now a compact grouped menu floating above the
    composer; usage/token counters live in the quiet meta line."""
    html = _read("index.html")
    # FIX45-A: meta sits before the More button (right cluster), so
    # the panel slice ends at the workspace template, not the meta.
    more = html[html.index('id="composerMore"'):]
    panel = more[:more.index('<template id="chatWorkspaceTemplate">')]
    assert "composer-more-group" in panel
    assert "Next reply" in panel and "This chat" in panel
    assert 'id="tokenCounter"' not in panel
    assert "data-plan-pill" not in panel
    assert 'id="chatProviderNotice"' not in panel
    assert 'id="tokenCounter"' in html  # still present, in meta line
    assert ".composer-more{position:absolute" in CSS
    assert "grid-template-columns:1fr 1fr" in CSS
    assert ".composer-meta{" in CSS
    # Menu closes on outside click / Escape.
    assert "setMoreOpen(false)" in CHAT
    assert "event.key === 'Escape'" in CHAT


def test_stale_failure_link_hidden_when_new_attempt_runs():
    """P51-FIX: "Why did the last reply fail?" floated over a live
    generation. A new attempt hides it; its own failure re-shows."""
    start = CHAT.index("const genStartedAt")
    assert "showFailedTurn(null);" in CHAT[start:start + 400]
    # Plain elapsed progress + honest fallback offer while waiting.
    assert "Still working after 25 seconds" in CHAT
    assert "press Stop and pick another model" in CHAT
