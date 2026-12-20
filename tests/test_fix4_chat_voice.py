"""FIX4-CHAT-VOICE (fix-and-perfect round 4): chat + voice defects.

No new features. Behaviour tests for the backend stream heartbeat
and static pins for the frontend races (FIX2/FIX3 style; the JS
paths are probe-verified separately where a browser is needed).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend" / "js"
BE = ROOT / "mainfiles" / "backend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


# --- backend: idle heartbeat while the provider is silent -------------------

def test_idle_heartbeat_fires_while_provider_silent():
    """Provider hang mid-stream: heartbeat must ride a timer, not
    provider events (FIX3 honest remaining). Events still arrive in
    order after the silence."""
    from backend.api_routes.chat_stream_routes import _with_idle_heartbeat

    async def provider():
        yield "first"
        await asyncio.sleep(0.22)
        yield "second"

    async def run():
        seen = []
        async for is_heartbeat, item in _with_idle_heartbeat(provider(), 0.05):
            seen.append(("hb", None) if is_heartbeat else ("ev", item))
        return seen

    seen = asyncio.run(run())
    events = [item for kind, item in seen if kind == "ev"]
    heartbeats = [1 for kind, _ in seen if kind == "hb"]
    assert events == ["first", "second"]
    assert len(heartbeats) >= 2, seen
    # Heartbeats only during the silence, between the two events.
    assert seen[0] == ("ev", "first") and seen[-1] == ("ev", "second")


def test_idle_heartbeat_close_cancels_provider():
    """Stop/disconnect while waiting: the provider generator is
    closed, not left generating (and spending) in the background."""
    from backend.api_routes.chat_stream_routes import _with_idle_heartbeat

    state = {"closed": False}

    async def provider():
        try:
            yield "first"
            await asyncio.sleep(30)
            yield "never"
        finally:
            state["closed"] = True

    async def run():
        stream = _with_idle_heartbeat(provider(), 0.05)
        assert await anext(stream) == (False, "first")
        assert (await anext(stream))[0] is True  # heartbeat while silent
        await stream.aclose()

    asyncio.run(asyncio.wait_for(run(), timeout=5))
    assert state["closed"] is True


def test_both_chat_streams_use_idle_heartbeat():
    src = (BE / "api_routes" / "chat_stream_routes.py").read_text(encoding="utf-8")
    assert src.count("_with_idle_heartbeat(") >= 3  # def + main + temporary


def test_tts_synthesis_runs_off_event_loop():
    """synthesize() is synchronous engine work; calling it inline in
    the async route stalled every chat stream/heartbeat meanwhile."""
    src = (BE / "api_routes" / "voice_routes.py").read_text(encoding="utf-8")
    assert "run_in_threadpool" in src
    tts = src.split("async def text_to_speech", 1)[1].split("@router.post", 1)[0]
    assert "run_in_threadpool" in tts and "synthesize(" in tts


# --- frontend chat -----------------------------------------------------------

def test_partial_reply_kept_when_provider_dies_mid_stream():
    src = _read("features/chat/chat.js")
    # Any stream error with visible partial text (not only the two
    # interrupted codes) keeps the partial + Continue recovery.
    assert "streamError && !historyConflict" in src


def test_whitespace_only_reply_leaves_no_ghost_node():
    src = _read("features/chat/chat.js")
    assert "else if (aborted || !collected.trim())" in src


def test_optional_stream_events_cannot_kill_the_reply():
    src = _read("features/chat/chat.js")
    for event in ("context_budget", "chat_history_revision"):
        block = src.split(f"event === '{event}'", 1)[1][:600]
        assert "try {" in block, event


def test_queued_words_survive_chat_switch_and_reload_snapshot():
    src = _read("features/chat/chat.js")
    opening = src.split("async function openConversation", 1)[1][:2500]
    assert "clearQueue({ restore: true })" in opening
    snapshot = src.split("function snapshotComposerDrafts", 1)[1][:900]
    assert "queuedMessages" in snapshot


def test_followup_chip_queue_keeps_typed_draft():
    src = _read("features/chat/chat.js")
    assert "queueFollowUp(text, { clearComposer: false })" in src


def test_instant_command_waits_its_turn_while_generating():
    src = _read("features/chat/chat.js")
    # FIX8-CHAT: the temporary guard checks candidacy first; the
    # routing call is the last occurrence.
    instant = src[:src.rindex("isInstantCandidate")][-500:]
    assert "getIsGenerating()" in instant


def test_stop_stays_live_until_generation_actually_ends():
    src = _read("features/chat/chat.js")
    end = src.split("messageEnd: () => {", 1)[1][:500]
    assert "stopBtn.disabled = true" not in end


def test_background_send_never_clobbers_new_typing():
    src = _read("features/chat/chat.js")
    block = src.split("async function sendBackgroundTurn", 1)[1][:2200]
    assert "elements.messageInput.value === draft" in block


def test_error_guidance_not_fooled_by_substrings():
    src = _read("features/chat/chat.js")
    # "invalid max_tokens" must not be diagnosed as a bad API key,
    # and any mention of "token" is not a context-length failure.
    assert "errLow.includes('invalid')" not in src
    assert "errLow.includes('token')" not in src
    assert "invalid api key" in src


def test_temporary_stream_paints_coalesced_not_per_token():
    src = _read("features/chat/chat.js")
    block = src.split("async function runTemporaryGeneration", 1)[1][:6000]  # FIX8/P51B4-A: Tune + reasoning fields added
    assert "requestAnimationFrame" in block


def test_dispose_stops_queue_and_background_poll():
    src = _read("features/chat/chat.js")
    block = src.split("function dispose()", 1)[1][:700]
    assert "clearQueue" in block and "stopBackgroundPoll" in block


def test_parse_sse_cancels_reader_on_early_exit():
    src = _read("shared/http.js")
    block = src.split("export async function* parseSSE", 1)[1]
    assert "reader.cancel" in block


def test_response_controller_flushes_before_malformed_error():
    src = _read("features/chat/response_controller.js")
    block = src.split("could not be read", 1)[0][-400:]
    assert "flushBuffers()" in block  # FIX6: internal flush, not finalize
    # Legacy duplicate terminal frames emit once.
    legacy = src.split("function handleLegacy", 1)[1][:700]
    assert "terminal" in legacy.split("emit(\"error\"")[0]


# --- frontend voice ----------------------------------------------------------

def test_transcription_race_never_idles_new_recording():
    src = _read("features/voice/controller.js")
    block = src.split("async function sendForTranscription", 1)[1]
    finally_block = block.split("finally {", 1)[1][:500]
    assert "token === dictToken" in finally_block
    catch_block = block.split("catch (err) {", 1)[1][:600]
    assert "dictCancelled" in catch_block or "token !== dictToken" in catch_block


def test_failed_transcription_retry_is_real():
    src = _read("features/voice/controller.js")
    assert "retryTranscription" in src or "lastBlob" in src.split(
        "export async function toggleRecording", 1)[1][:900]


def test_browser_dictation_does_not_duplicate_finals():
    src = _read("features/voice/controller.js")
    assert "resultIndex" in src


def test_push_to_talk_release_outside_does_not_eat_next_click():
    src = _read("features/voice/controller.js")
    block = src.split("export function wirePushToTalk", 1)[1]
    assert "pointercancel" in block
    assert "suppressClickAt" in block or "Date.now()" in block.split(
        "suppressClick", 1)[1][:400]


def test_spoken_reply_not_silently_truncated_at_4000():
    src = _read("features/voice/controller.js")
    assert "splitSpeechChunks" in src
    assert "text.slice(0, 4000)" not in src
    assert "revokeObjectURL" in src


def test_speak_button_listener_unsubscribes_when_node_gone():
    src = _read("features/chat/message_view.js")
    block = src.split("speak-msg-btn", 1)[1]
    assert "isConnected" in block.split("onVoiceState", 1)[1][:600]


def test_custom_actions_use_own_workspace_composer():
    src = _read("features/chat/message_view.js")
    block = src.split("function wireCustomActions", 1)[1][:1600]
    assert "closest('.chat-view')" in block or 'closest(".chat-view")' in block


def test_barge_monitor_resumes_audio_context():
    src = _read("features/voice/session.js")
    assert "ctx.resume" in src


def test_one_huge_draft_does_not_kill_all_draft_recovery():
    src = _read("features/chat/draft_recovery.js")
    block = src.split("export function saveRecoverableDrafts", 1)[1].split("export function readWorkspaceDrafts", 1)[0]  # FIX6: merge precedes trim
    assert "entries.length > 1" in block or "while" in block


def test_stopped_reply_settles_thinking_label():
    chat = _read("features/chat/chat.js")
    assert "setThinkingPhase(typingNode, 'stopped', elapsedSec)" in chat
    view = _read("features/chat/message_view.js")
    # P51B8-A: one premium duration form ("10.0s"/"65m" gone).
    assert "Stopped — ${took}" in view


def test_mobile_more_menu_stays_two_columns():
    css = (ROOT / "mainfiles" / "frontend" / "css" / "style.css").read_text(
        encoding="utf-8")
    mobile = css.split("@media (max-width:640px){.composer-more{", 1)[1][:160]
    assert "grid-template-columns:minmax(0,1fr) minmax(0,1fr)" in mobile


def test_interrupted_snapshot_clears_pending_draft_duplicate():
    src = _read("features/chat/chat.js")
    assert src.count("snapshotInterruptedState())") >= 3
    assert "clearPendingDraft(pendingDraftId)" in src
