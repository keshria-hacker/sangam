"""P51B113-C: composer + More panel + mic/Speak states.

Measured at base d0802e031 (1280x900 + 390x844): opening Mode/Tune
at defaults lit the More dot ("some are on" lied), phone recording
pushed Send/Stop off-screen (right 415/459 at 390px), keyboard Stop
dropped focus to <body>, Speak showed Stop with a Speak name/title
and no aria-pressed at rest, the mic tooltip taught "Dictate" while
recording, and a late recognition result resurrected the caption.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
MSG = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(
    encoding="utf-8")
POP = (ROOT / "mainfiles/frontend/js/features/composer/popovers.js").read_text(
    encoding="utf-8")
VOICE = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_more_dot_counts_only_real_opt_ins():
    # The generic selector counted Chat-mode aria-pressed / Tune Auto.
    assert "'input[type=\"checkbox\"]:checked, [aria-pressed=\"true\"]" not in CHAT
    assert "more.querySelector('#modeBtn')?.dataset.mode" in CHAT
    assert "mode !== 'chat'" in CHAT
    assert "dataset.webOn === 'true'" in CHAT
    assert "[data-skip-model-tools]:checked" in CHAT
    assert "[data-agent-plan-first]:checked" in CHAT
    # External mode / one-shot web-search changes re-sync the dot.
    assert "document.addEventListener('sangam:mode-changed', syncMoreDot" in CHAT
    assert "document.addEventListener('sangam:settings-changed', syncMoreDot" in CHAT
    assert "btn.dataset.webOn = String(webOn)" in POP
    # Resetting skip-tools clears its hidden checkbox too.
    assert "skipBox.checked = false" in POP


def test_phone_recording_keeps_send_stop_on_screen():
    assert ".composer-controls:has(>#micBtn.recording)>" in CSS
    assert ":is(.model-selector,#attachBtn,#sourcesBtn," \
        "[data-format-toggle],.composer-meta){display:none}" in CSS
    assert ".composer-controls:has(>#micBtn.recording)>#micBtn" \
        "{margin-inline-start:auto}" in CSS


def test_keyboard_stop_hands_focus_to_box_before_disabling():
    stop = CHAT[CHAT.index("function stopGeneration()"):]
    stop = stop[:stop.index("ac.abort();")]
    assert "document.activeElement === elements.stopBtn" in stop
    assert "elements.messageInput?.focus({ preventScroll: true });" in stop
    assert stop.index("messageInput?.focus") < stop.index(
        "elements.stopBtn.disabled = true")


def test_speak_and_mic_names_follow_live_state():
    assert 'speak-msg-btn" aria-label="Speak: read this message aloud" ' \
        'title="Speak: read this message aloud" aria-pressed="false"' in MSG
    assert "const speakName = active ? 'Stop reading aloud'" in MSG
    assert "speakBtn.setAttribute('aria-label', speakName);" in MSG
    assert "speakBtn.title = speakName;" in MSG
    assert "micBtn.title = s === 'recording'" in VOICE
    assert "'Stop dictation and keep the words'" in VOICE
    assert "micBtn.title = MIC_TITLE;" in VOICE


def test_stale_recognition_result_cannot_resurrect_caption():
    onresult = VOICE[VOICE.index("rec.onresult = (e) => {"):]
    onresult = onresult[:onresult.index("rec.onerror")]
    assert "if (browserRec !== rec) return;" in onresult


def test_design_records_the_rules():
    assert "More dot counts" in DESIGN
    assert "Speak controls stay visible beside Send" in DESIGN
