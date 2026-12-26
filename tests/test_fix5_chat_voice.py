"""FIX5-CHAT-VOICE (fix-and-perfect round 5): chat + voice defects.

No new features. Node behaviour tests for the response controller
(standalone module) and static pins for the frontend races
(FIX2/FIX3/FIX4 style; JS paths probe-verified in Chromium).
"""
from __future__ import annotations

import json
import os
import subprocess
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


def _node(script):
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, capture_output=True, text=True, timeout=60, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


RC = "./mainfiles/frontend/js/features/chat/response_controller.js"


def _rc_events(events_js):
    return _node(f"""
import {{ createResponseController }} from '{RC}';
const seen = [];
const c = createResponseController({{
  textDelta: (t) => seen.push(['text', t]),
  reasoningDelta: (t) => seen.push(['reasoning', t]),
  error: (e) => seen.push(['error', e.code || e.message]),
  messageEnd: () => seen.push(['end']),
  warning: () => {{}},
}});
const ev = (type, extra = {{}}) => c.handleSSE({{event: 'response_event',
  data: JSON.stringify({{type, ...extra}})}});
{events_js}
console.log(JSON.stringify(seen));
""")


# --- streaming smoothness / TTFT -------------------------------------------

def test_first_text_delta_emits_immediately_not_next_frame():
    """TTFT: the first token waited for the controller's rAF AND the
    chat paint rAF — two frames of dead air on every reply. The
    first delta of a block emits synchronously; later deltas still
    coalesce per frame."""
    seen = _rc_events("""
ev('message_start', {sequence: 1});
ev('text_start', {sequence: 2});
ev('text_delta', {sequence: 3, content: 'Hel'});
""")
    assert seen == [["text", "Hel"]], seen


def test_first_reasoning_delta_emits_immediately():
    seen = _rc_events("""
ev('message_start', {sequence: 1});
ev('reasoning_start', {sequence: 2});
ev('reasoning_delta', {sequence: 3, content: 'think'});
""")
    assert seen == [["reasoning", "think"]], seen


def test_error_after_message_end_does_not_kill_saved_reply():
    """A stray error frame after message_end turned a saved,
    complete reply into a failure (partial kept, error toast)."""
    seen = _rc_events("""
ev('message_start', {sequence: 1});
ev('text_start', {sequence: 2});
ev('text_delta', {sequence: 3, content: 'done'});
ev('text_end', {sequence: 4});
ev('message_end', {sequence: 5});
ev('error', {sequence: 6, error: {message: 'late boom'}});
""")
    assert ["error", "late boom"] not in seen, seen
    assert seen[-1] == ["end"], seen


def test_dropped_mismatched_event_does_not_create_sequence_gap():
    """An event dropped for a mismatched message id never advanced
    the sequence, so the NEXT good event looked like a gap and the
    whole reply died as 'part missing'."""
    seen = _rc_events("""
ev('message_start', {sequence: 1, message_id: 'aaaaaaaaaaaa'});
ev('text_start', {sequence: 2, message_id: 'aaaaaaaaaaaa'});
ev('citation', {sequence: 3, message_id: 'bbbbbbbbbbbb'});
ev('text_delta', {sequence: 4, message_id: 'aaaaaaaaaaaa', content: 'hi'});
ev('text_end', {sequence: 5, message_id: 'aaaaaaaaaaaa'});
ev('message_end', {sequence: 6, message_id: 'aaaaaaaaaaaa'});
""")
    assert not any(kind == "error" for kind, *_ in seen), seen
    assert ["text", "hi"] in seen, seen


# --- chat.js pins ------------------------------------------------------------

CHAT = "features/chat/chat.js"
MSG = "features/chat/message_view.js"
VOICE = "features/voice/controller.js"
SESSION = "features/voice/session.js"


def test_no_600ms_settle_delay_before_final_reply():
    """The reply was complete but Stop stayed up, actions/queue/
    Send waited 600 ms, and Stop in that window stamped
    'Stopping…' onto the finished Thinking chip forever."""
    src = _read(CHAT)
    assert "setTimeout(r, 600)" not in src


def test_stop_only_labels_a_live_thinking_chip():
    """Stop in agent/council mode stamped 'Stopping…' on the
    PREVIOUS reply's settled Thinking chip (last assistant node)."""
    src = _read(CHAT)
    stop = src[src.index("function stopGeneration"):]
    stop = stop[:stop.index("\n  }")]
    assert "data-phase" in stop


def test_continue_joins_prefix_exactly():
    """Continue inserted a blank line mid-sentence/mid-word:
    prefix + '\\n\\n' + continuation. The model continues the exact
    prefix, so the join is exact concatenation."""
    src = _read(CHAT)
    assert "resumeResponse.content}\\n\\n${collected}" not in src
    # P51B87-B: the join is joinContinuation (display == saved),
    # no longer a raw template concatenation.
    assert "joinContinuation(resumeResponse.content, collected)" in src


def test_temporary_chat_paints_in_place_and_keeps_history_clean():
    """Temporary chat rebuilt the whole node per frame (selection/
    details killed), smooth-scrolled every frame (yanking a reader
    who scrolled up), had no Thinking phase, and wrote its own
    error/'(No reply received.)' text into the history the model
    sees next turn."""
    src = _read(CHAT)
    temp = src[src.index("async function runTemporaryGeneration"):]
    # P51B87-B: slice to the next function (the old marker
    # comment was trimmed); assertions unchanged.
    temp = temp[:temp.index("async function handleSendInner")]
    assert "updateStreamMarkdown" in temp
    assert "scrollToBottomIfNearBottom" in temp
    assert "setThinkingPhase" in temp
    assert "(No reply received.)" not in temp
    assert "Temporary chat error:" not in temp


def test_clarification_options_die_with_the_turn():
    """Clarify buttons stayed live after the user sent something
    else — clicking one later appended an out-of-context turn."""
    src = _read(CHAT)
    assert "clarify-btn" in src
    gen = src[src.index("async function runGeneration"):]
    assert "clarify-btn" in gen[:6000]


def test_instant_and_surface_keep_draft_until_success():
    """/spec and pure surface intents cleared the composer BEFORE
    the action ran; a failure lost the typed words. An instant
    command executed while the user edited vanished from the
    transcript."""
    src = _read(CHAT)
    spec = src[src.index("if (/^\\/spec"):]
    spec = spec[:spec.index("if (!text && files.length")]  # FIX6: files read before /spec guard
    # P51B87-B: clearing is clearSentDraft() now (typed-more
    # suffix preserved); it still runs only after opening.
    # (the queued branch clears only after queueing succeeds)
    assert "await openSpecWorkflow(title);\n      clearSentDraft();" in spec
    assert "executeVisibleAction" in src
    surface = src[src.index("intent?.pure"):]
    surface = surface[:900]
    assert surface.index("executeVisibleAction") < surface.index("clearSentDraft()")


def test_retry_keeps_error_until_generation_starts():
    """Retry hid the error panel before checking a model exists —
    'Model required' left no error, no Retry, no way back."""
    src = _read(CHAT)
    retry = src[src.index("elements.retryBtn?.addEventListener"):]
    retry = retry[:1600]
    assert "errorState?.classList.add('hidden')" not in retry


def test_error_guidance_not_misdiagnosed_by_loose_substrings():
    """'subscription'/'authentication'/'401'/'quota' anywhere in a
    message blamed the model/key/plan (FIX4 fixed two, left four)."""
    src = _read(CHAT)
    assert "errLow.includes('subscription')" not in src
    assert "errLow.includes('authentication')" not in src
    assert "errLow.includes('quota')" not in src


def test_queue_and_background_labels_truncated():
    """A long queued/background message rendered in full in the
    queue bar — a wall of text over the composer on a phone."""
    src = _read(CHAT)
    assert "label.title" in src
    css = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    queue_css = css[css.index(".chat-queue-item span"):]
    assert "text-overflow:ellipsis" in queue_css[:300] or \
        "text-overflow: ellipsis" in queue_css[:300]


def test_reply_finished_dedupes_by_message_not_content():
    """Two identical replies ('Yes.') — the second got no
    auto-copy/haptic/title pass. Notification AudioContext leaked
    one per reply."""
    src = _read(CHAT)
    assert "last.content === lastFinishedReply" not in src
    assert "ctx.close" in src


def test_more_menu_closes_on_composer_tap_and_repositions_on_resize():
    """Clicking into the message box did not close More (composer-
    row clicks were exempt) — it floated over the reply while
    typing. Rotating/resizing left it positioned for the old size."""
    src = _read(CHAT)
    more = src[src.index("const setMoreOpen"):]
    more = more[:more.index("syncComposerMoreDot = syncMoreDot")]
    assert "messageInput" in more
    assert "resize" in more


def test_budget_resend_only_if_still_latest_turn():
    """The budget dialog could resend an old turn after a newer
    message had already been sent (duplicate, out of order), or
    silently drop it when a queued follow-up drained first."""
    src = _read(CHAT)
    budget = src[src.index("pendingBudgetRefusal?.confirmation_required"):]
    budget = budget[:2000]
    assert "getMessages().at(-1)" in budget


def test_thinking_wait_notes_know_reasoning_arrived():
    """Reasoning streaming for 60 s still got 'Over a minute with
    no reply yet' — the wait notes only watched visible text."""
    src = _read(CHAT)
    assert "sawReasoning" in src


def test_artifact_deltas_coalesce_per_frame():
    """Every artifact delta repainted the whole artifact (innerHTML
    + code enhance) — per-token jank on a weak laptop."""
    src = _read(CHAT)
    upd = src[src.index("const updateStreamArtifact"):]
    upd = upd[:1200]
    assert "requestAnimationFrame" in upd


def test_citations_deduped_in_final_reply():
    src = _read(CHAT)
    cite = src[src.index("citation: (event)"):]
    cite = cite[:900]
    # FIX5 seam: a repeat citation is an update — it replaces the
    # saved copy (no duplicate, no revert to the first excerpt in
    # the final reply).
    assert "citations.findIndex" in cite
    assert "citations[citeAt] = citation" in cite


def test_agent_and_council_replies_spoken_and_clear_stale_failure():
    """Voice-session agent/council replies were never spoken or
    captioned, and a stale failure link/error floated over them."""
    src = _read(CHAT)
    assert src.count("maybeAutoSpeak") >= 3
    assert "showFailedTurn(null)" in src[src.index("if (agentMode)"):]
    assert "showFailedTurn(null)" in src[src.index("if (councilMode)"):]


# --- message_view pins --------------------------------------------------------

def test_tool_elapsed_timer_dies_with_node():
    """A tool that never completed kept a 1 s interval ticking on a
    detached node for the rest of the session (one per stop/switch)."""
    src = _read(MSG)
    tick = src[src.index("const tick = () => {"):]
    tick = tick[:600]
    assert "isConnected" in tick


def test_speak_reads_markdown_not_rendered_code():
    """Speak used article.innerText — code blocks (fences gone in
    rendered text) were read aloud in full instead of omitted."""
    src = _read(MSG)
    speak = src[src.index("const speakBtn"):]
    speak = speak[:900]
    assert "_viewedText" in speak
    assert "article.innerText" not in speak


def test_save_markdown_button_reusable():
    """After one Save the button stayed disabled labelled 'Saved'
    forever — a second save (or saving an edited version) was
    impossible without reopening the chat."""
    src = _read(MSG)
    save = src[src.index("saveBtn?.addEventListener"):]
    save = save[:1600]
    assert save.count("saveBtn.disabled = false") >= 2


def test_version_pager_round_trip_keeps_code_actions():
    """Paging to an earlier version and back restored pre-finalize
    HTML — code document actions, outline and citation links died."""
    src = _read(MSG)
    pager = src[src.index("const versions ="):]
    pager = pager[:2600]
    assert "wireFinalResponse" in pager


def test_avatar_initials_survive_emoji_names():
    src = _read(MSG)
    assert "part[0]" not in src[src.index("function userAvatarHtml"):]
    assert "Array.from" in src[src.index("function userAvatarHtml"):][:600]


def test_edit_editor_says_how_to_save():
    """Enter saves, Shift+Enter breaks the line, Esc cancels —
    nothing on screen said so."""
    src = _read(MSG)
    assert "Shift+Enter" in src[src.index("msg-edit-actions"):][:800]


def test_thinking_cap_keeps_steps_while_expanded():
    """The 30-step cap removed the oldest step while the user was
    expanded and reading it."""
    src = _read(MSG)
    add = src[src.index("export function addThinkingStatus"):]
    add = add[:add.index("export function setThinkingPhase")]
    # P51B87-B: expanded cap is 200 (collapsed 30), with an
    # omitted-steps marker instead of silent removal.
    assert "querySelector('details')?.open ? 200 : 30" in add
    assert "Earlier steps omitted" in add


# --- voice pins ----------------------------------------------------------------

def test_tts_speed_sent_to_server():
    """Speech speed applied only to the browser fallback; the
    server engine (which supports speed) never received it."""
    src = _read(VOICE)
    assert "voiceSpeed" in src[:src.index("browserSpeak")]
    assert "speed" in src[src.index("'/voice/tts'"):][:400]


def test_tts_next_chunk_prefetched_while_playing():
    """Long replies paused between chunks for a full synthesis
    round-trip each time."""
    src = _read(VOICE)
    assert "prefetch" in src.lower()


def test_browser_tts_error_settles_instead_of_stuck_speaking():
    """One chunk erroring could strand the rest: state stayed
    'speaking', Interrupt/barge mic stayed on forever."""
    src = _read(VOICE)
    browser = src[src.index("async function browserSpeak"):]
    browser = browser[:browser.index("export function stopSpeaking")]
    assert "speechSynthesis.cancel()" in browser
    assert "resume" in browser  # Chrome long-utterance pause watchdog


def test_speak_nothing_sayable_is_not_silent():
    src = _read(VOICE)
    speak = src[src.index("export async function speak"):]
    speak = speak[:1200]
    assert "Nothing to read aloud" in speak


def test_stop_all_voice_unsticks_transcribing():
    """Escape/stop during transcription left dictState
    'transcribing' until the STT request returned — mic dead,
    voice-session restart captioned 'Listening…' while deaf."""
    src = _read(VOICE)
    stop = src[src.index("export function stopAllVoice"):]
    stop = stop[:900]
    assert "setDictState('idle')" in stop


def test_dictate_once_while_recording_starts_fresh():
    """Approval yes/no tapped while dictating into the composer
    stopped THAT recording and delivered it to the composer; the
    callback never heard anything."""
    src = _read(VOICE)
    once = src[src.index("export function dictateOnce"):]
    once = once[:1600]  # FIX6: finish-tap branch precedes fresh-listen
    assert "stopRecording(true)" in once


def test_disconnected_dictation_target_never_auto_sends():
    """Dictating into a field that vanished landed in the composer
    AND auto-sent it in a voice session."""
    src = _read(VOICE)
    deliver = src[src.index("function deliverTranscript"):]
    deliver = deliver[:1600]
    assert "targetWasConnected" in deliver or "dictTargetGone" in deliver


def test_clean_for_speech_plain_words():
    """snake_case, bare URLs and table pipes were spoken raw."""
    src = _read(VOICE)
    clean = src[src.index("export function cleanForSpeech"):]
    clean = clean[:2400]  # FIX7: function grew (entities/tasks)
    assert "https?" in clean
    assert "|" in clean


def test_recording_has_a_cap_and_recorder_errors_settle():
    """Recording ran forever (blob grew, STT upload cap eventually
    rejected it); a recorder/track error left state 'recording'."""
    src = _read(VOICE)
    assert "MAX_RECORD" in src
    assert "recorder.onerror" in src


def test_mic_errors_plain_words():
    src = _read(VOICE)
    assert "NotAllowedError" in src
    assert "err?.message || String(err)" not in src[src.index("Microphone unavailable") - 200:
                                                    src.index("Microphone unavailable") + 200]


def test_barge_monitor_covers_tts_fetching():
    """While TTS was fetching (seconds), speaking over Sangam did
    nothing — then the reply started over the user."""
    src = _read(SESSION)
    assert "'fetching'" in src


def test_approval_never_talks_over_reply_or_recording():
    src = _read(SESSION)
    approval = src[src.index("sangam:approval-pending"):]
    assert "isSpeaking()" in approval and "getDictState" in approval


def test_caption_truncates_at_word_boundary():
    src = _read(SESSION)
    note = src[src.index("export function noteVoiceReply"):]
    note = note[:600]
    assert "lastIndexOf(' ', 280)" in note


def test_listen_caption_honest_when_busy():
    src = _read(SESSION)
    listen = src[src.index("export function listenForTurn"):]
    listen = listen[:700]
    assert "transcribing" in listen


def test_auto_speak_never_over_live_dictation():
    src = _read("features/voice/voice.js")
    auto = src[src.index("export function maybeAutoSpeak"):]
    assert "getDictState" in auto[:900]


def test_temporary_stream_error_plain_words():
    src = (BE / "api_routes" / "chat_stream_routes.py").read_text(encoding="utf-8")
    temp = src[src.index("async def temporary_chat_stream"):]
    # G1: temporary chat shares the saved-chat plain-error
    # classifier (401 / no-credits included), not a hand mapping.
    assert "normalize_error(" in temp


def test_mobile_composer_meta_not_own_row():
    """Probe-measured: mobile composer 150px because the meta line
    wrapped above Format. Provider words duplicate the model
    button on phones."""
    css = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert ".composer-meta .composer-provider{display:none}" in css
