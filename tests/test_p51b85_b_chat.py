"""P51B85-B chat/Thinking/voice defects, black-box probed first.

Probe: tests/e2e/probe_p51b85_b.py (mock provider, 1280/390/320).
Pre-fix probe: mic beside Send PASS all widths, transparent
output PASS, but Send while dictating sent the typed draft
without the spoken words; Thinking said both "on this computer"
and "online" for the local mock; the panel never settled
collapsed (insertion toggle recorded as a user choice).
White-box: Continue offered on a latest Temporary reply it
cannot honour; Temporary prose truncation had no lasting
notice.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js"
        ).read_text(encoding="utf-8")
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
        ).read_text(encoding="utf-8")
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js"
        ).read_text(encoding="utf-8")


def test_thinking_where_local_providers_never_online(monkeypatch):
    from backend.api_routes import chat_stream_routes as routes

    # Static local runtimes, registry initialised or not.
    for provider in ("ollama", "mock", "gateway"):
        assert routes.thinking_where(provider) == "on this computer"
    assert routes.thinking_where("openai") == "online"
    assert routes.thinking_where("no-such-provider") == "online"

    # A custom provider on a loopback base is on this computer;
    # the same shape on a public host is online.
    configs = {
        "custom-local": SimpleNamespace(
            local=False, api_base="http://127.0.0.1:1234/v1"),
        "custom-remote": SimpleNamespace(
            local=False, api_base="https://api.example.com/v1"),
    }
    monkeypatch.setattr(routes.llm.registry, "get_config",
                        configs.get)
    assert routes.thinking_where("custom-local") == "on this computer"
    assert routes.thinking_where("custom-remote") == "online"
    # The stream step uses the helper, not an ollama-only check.
    src = Path(routes.__file__).read_text(encoding="utf-8")
    assert "_where = thinking_where(model_info.provider_id)" in src


def test_send_while_dictating_stops_and_keeps_words():
    # Controller publishes composer-dictation state; callback and
    # other-field dictation never blocks the composer's Send.
    assert "window.__sangamDictState = s;" in CTRL
    assert "window.__sangamDictComposer = !dictCallback" in CTRL
    guard = CHAT.split("async function handleSendInner()", 1)[1]
    guard = guard.split("let history = getChatHistoryLoad();", 1)[0]
    assert "window.__sangamDictState === 'recording'" in guard
    assert "window.__sangamDictState === 'transcribing'" in guard
    assert "'[data-chat-field=\"micBtn\"], #micBtn')?.click();" in guard
    assert "check them, then press Send" in guard
    # A voice session's own auto-send is never blocked by the guard
    # (server STT delivers before the state idles).
    assert "!window.__sangamVoiceSession" in guard
    # Refine A: the dictating composer's own Send is guarded
    # (main or workspace), never another tab's.
    assert "window.__sangamDictTarget === elements.messageInput" in guard


def test_thinking_insertion_toggle_not_a_user_choice():
    panel = VIEW.split("export function ensureThinkingPanel", 1)[1]
    panel = panel.split("export function addThinkingStatus", 1)[0]
    # The insertion toggle is marked programmatic before inserting,
    # so remembered/userToggled stay untouched and the done phase
    # can settle the panel collapsed under the Collapse setting.
    assert "section.dataset.programmaticToggle = '1';" in panel
    assert "section.dataset.programmaticOpen = String(open);" in panel
    assert panel.index("programmaticToggle") < panel.index("insertBefore")
    # A genuine user toggle still records (summary click handler).
    assert "details.open ? '0' : '1'" in panel


def test_continue_only_where_it_works():
    assert "const canContinue = msg.content.length <= 100_000" in VIEW
    assert "Boolean(msg.id || msg.interrupted || !isLatestMsg)" in VIEW
    # No Continue button is rendered outside the canContinue gate.
    assert VIEW.count("continue-reply-btn") == 7  # 3 buttons x2 + wiring
    assert VIEW.count("${canContinue ? '<button") == 2
    assert "${msg.interrupted && canContinue ?" in VIEW
    # Latest unsaved (Temporary) names the real next step; older
    # saved replies keep Continue visible (FIX43-A, click explains).
    assert "Ask for the next part in a new message" in VIEW


def test_temporary_truncation_keeps_honest_notice():
    temp = CHAT.split("async function runTemporaryGeneration", 1)[1]
    assert "reply.generation = { truncated: true };" in temp
    # Temporary replies have no id, so canContinue stays false and
    # the notice carries no dead button (gate above).
