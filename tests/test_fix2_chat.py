"""FIX2-CHAT (fix-and-perfect round 2, batch A): chat defect fixes.

No new features. Each test pins one defect found by audit + live
Chromium probe (desktop/mobile, real qwen2.5:0.5b): More-menu
Escape with focus inside, cross-workspace More close, waiting-note
throttling, raw model ids in Auto/fallback Thinking steps,
workspace-picker local-model warm, expanded-Thinking per-token
markdown renders, ghost IME/caret/Escape, trigger cache poisoning,
edit-draft loss, voice session leaving the mic on, mic-start race,
dictation auto-send from other fields, telling strip re-enable /
ack-during-poll / repeated speech, undo list stale overwrite and
focus loss. Static pins in the UI-round style; behaviour
probe-verified (docs/planning/phase51/FIX2-CHAT.md).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


CHAT = _read("features/chat/chat.js")
VIEW = _read("features/chat/message_view.js")
GHOST = _read("features/composer/ghost.js")
TRIGGERS = _read("features/composer/triggers.js")
MODELS = _read("features/models/models.js")
VOICE = _read("features/voice/controller.js")
SESSION = _read("features/voice/session.js")
TELLING = _read("features/telling/strip.js")
NOTIF = _read("features/notifications/notifications.js")


def test_more_escape_closes_with_focus_inside():
    body = CHAT.split("A sub-popover (Mode/Tools/Tune) owns Escape first")[1][:600]
    assert "!more.contains(document.activeElement)" not in body
    assert "composer-popover:not(.hidden)" in body  # sub-popover still first
    assert "event.target.closest" in body  # its Escape is not stolen


def test_more_close_on_send_scoped_to_workspace():
    assert "document.querySelectorAll('.composer-more:not([hidden])')" not in CHAT
    assert "elements.composerMore.hidden = true" in CHAT


def test_waiting_notes_survive_interval_throttling():
    assert "elapsed === 8" not in CHAT and "elapsed === 25" not in CHAT
    assert "_waitNotesShown" in CHAT
    assert "elapsed >= 60" in CHAT


def test_auto_fallback_thinking_steps_plain_names():
    assert "switching to ${parsed.to_model}" not in CHAT
    assert "Auto chose ${parsed.model}" not in CHAT
    assert CHAT.count("split('::').pop()") >= 3  # fallback, routing, final note


def test_workspace_picker_warms_local_model():
    assert "export function warmLocalModel" in MODELS
    body = CHAT.split("function setWorkspaceModelId")[1][:500]
    assert "warmLocalModel(" in body


def test_expanded_thinking_reasoning_coalesced_per_frame():
    body = VIEW.split("export function showReasoningInNode")[1][:2200]
    assert "requestAnimationFrame" in body
    assert "section.reasoningFrame" in body


def test_ghost_ime_caret_and_escape():
    assert "e.isComposing" in GHOST
    assert "textarea.selectionStart !== textarea.value.length" in GHOST
    # P51B87-B: the first Escape branch (pending ghost, FIX9)
    # deliberately lets Escape keep its stop-reply job; the
    # visible-ghost branch must stop propagation.
    esc = GHOST.split("} else if (e.key === 'Escape') {")[1][:300]
    assert "stopImmediatePropagation" in esc


def test_trigger_caches_expire_and_never_cache_failure():
    assert "TRIGGER_CACHE_MS" in TRIGGERS
    assert "catch { skillsCache = []; }" not in TRIGGERS
    assert "catch { knowledgeCache = []; }" not in TRIGGERS


def test_message_edit_draft_preserved():
    assert 'sangam-edit-draft:' in VIEW
    assert "editDrafts.set(editDraftKey, ta.value)" in VIEW
    assert "editDrafts.delete(editDraftKey)" in VIEW


def test_voice_session_stop_ends_listening():
    body = SESSION.split("export function stopVoiceSession")[1][:500]
    assert "stopAllVoice()" in body


def test_mic_start_race_guarded():
    assert "dictStarting" in VOICE and "dictStartToken" in VOICE
    body = VOICE.split("export function stopRecording")[1][:300]
    assert "dictStartToken++" in body


def test_dictation_autosend_only_from_composer():
    body = VOICE.split("function deliverTranscript")[1][:2000]
    # Auto-send only from the composer, and only in a voice
    # session (owner rule: dictation lands editable first).
    assert "target === input && targetWasConnected" in body
    assert "__sangamVoiceSession" in body


def test_telling_reenable_ack_queue_and_speak_once():
    assert "spokenThisSession" in TELLING
    assert "refreshQueued" in TELLING
    disabled = TELLING.split("data.enabled === false")[1][:500]
    assert "lastSignature = ''" in disabled
    assert "visibilitychange" in TELLING


def test_undo_list_sequenced_and_focus_kept():
    assert "undoLoadSeq" in NOTIF
    assert "seq !== undoLoadSeq" in NOTIF
    body = NOTIF.split("undo.addEventListener('click'")[1][:1400]
    assert "hadFocus" in body
