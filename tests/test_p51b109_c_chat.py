"""P51B109-C chat/composer/Thinking/mic pins (probe-verified)."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
INDEX = (FE / "index.html").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
APP = (FE / "js/app.js").read_text(encoding="utf-8")
CTRL = (FE / "js/features/voice/controller.js").read_text(encoding="utf-8")
VOICE = (FE / "js/features/voice/voice.js").read_text(encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def test_mic_toggle_state_from_rest():
    assert 'id="micBtn"' in INDEX
    assert 'aria-pressed="false"' in INDEX.split('id="micBtn"')[1][:400]


def test_dictation_caption_exists_and_is_capped():
    assert 'id="dictCaption"' in INDEX
    assert 'role="status"' in INDEX.split('id="dictCaption"')[1][:200]
    assert ".dict-caption{" in SURFACES
    assert "max-height:4.5em" in SURFACES
    assert ".dict-caption[hidden]{display:none;}" in SURFACES


def test_dictation_caption_hearing_and_states():
    assert "function setDictCaption(text)" in CTRL
    assert "Listening… speak now" in CTRL
    assert "Writing your words…" in CTRL
    assert "Hearing: ${heard.length > 240" in CTRL
    # A voice session keeps its own caption bar; never both.
    assert "!window.__sangamVoiceSession" in CTRL


def test_dictation_timer_resets_each_take():
    assert "if (s === 'recording') timerEl.textContent = '0s';" in CTRL


def test_browser_mic_errors_name_the_fix():
    assert "Microphone permission was refused. Allow the microphone" in CTRL
    assert "No microphone was found, or it is busy in another app" in CTRL
    assert "Voice typing needs a connection and it dropped" in CTRL
    assert "does not support this language in this browser" in CTRL


def test_cancel_dictation_returns_focus_to_mic():
    assert "document.getElementById('micBtn')?.focus({ preventScroll: true });" in VOICE


def test_composer_more_anchors_above_composer_every_width():
    block = CHAT.split("const setMoreOpen = (open) => {", 1)[1][:2600]
    assert "P51B109-C: phones kept the CSS bottom" in block
    # Bottom anchoring is outside the desktop-only left-anchor branch.
    assert block.index("more.style.bottom = composer") < block.index(
        "if (window.innerWidth >= 641)")


def test_boot_reopen_never_hides_typed_words():
    assert "const wordsInBox = elements.messageInput?.value?.trim();" in APP
    assert "if (reopenChat && !wordsInBox)" in APP


def test_design_records_lane_rules():
    assert "dictation shows the words being heard" in DESIGN
    assert "boot never reopens a draft chat over words" in DESIGN
