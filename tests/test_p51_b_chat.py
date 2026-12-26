"""P51-B: Thinking like ChatGPT/Claude, mic dictation to English
prompt, code/analyze defects. Owner orders 2026-12-20 11:40/11:41."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
VOICE = (ROOT / "mainfiles/frontend/js/features/voice/voice.js").read_text(encoding="utf-8")
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def test_thinking_one_headline_real_steps():
    # No Connecting/Writing headline flip; Thinking from moment one.
    assert "Connecting…" not in VIEW
    assert "connecting: 'Thinking…'" in VIEW
    assert "writing: 'Thinking…'" in VIEW
    assert "Thought for ${took}" in VIEW
    # Live panel starts open; steps timed, active/done, current step
    # named in collapsed headline; settled panel never vanishes.
    assert "displayPref !== 'hide'" in VIEW
    assert "thinking-step-time" in VIEW and "thinking-current" in VIEW
    assert "thinking-step-active" in VIEW and "thinking-step-done" in VIEW
    assert "section.hidden = false" in VIEW
    # Real steps from chat for local + online, tool, reasoning, writing.
    assert "on this computer" in CHAT and "online…" in CHAT
    # P51B7-B: name falls back to id, never "undefined".
    assert "Connected — ${model.name || model.id" in CHAT
    assert "Writing the reply…" in CHAT
    # P51B10-A: plain tool label, not the raw tool name.
    assert "Finished: ${toolActivityLabel" in CHAT and "model is reasoning" in CHAT
    # Backend real activity steps, never invented reasoning.
    assert "Searched the web — found" in STREAM  # P51B2-A honest outcome
    assert "for this reply" in STREAM and "Analyzing step by step" in STREAM
    assert "attached/source" not in STREAM  # RM-A plain step words
    # Premium smooth + transparent + reduced motion.
    assert "thinkingShimmer" in CSS and "thinkingExpand" in CSS
    assert "prefers-reduced-motion" in CSS
    assert ".msg-thinking details{background:transparent" in CSS


def test_mic_always_visible_beside_send():
    mic = INDEX.index('id="micBtn"')
    send = INDEX.index('id="sendBtn"')
    assert mic < send  # deliberate place: right cluster, beside Send
    assert 'class="icon-btn hidden" id="micBtn"' not in INDEX
    assert "micBtn?.classList.add('hidden')" not in VOICE
    assert "always beside Send" in VOICE


def test_dictation_english_prompt_editable_never_autosent():
    # Server lane asks for English translation; browser lane en-IN.
    assert "translate_to_english', 'true'" in CTRL
    assert "'en-IN'" in CTRL
    # Plain dictation never auto-sends (only voice session does).
    deliver = CTRL[CTRL.index("function deliverTranscript"):]
    deliver = deliver[:deliver.index("function setDictState")]
    assert "voiceAutoSend" not in deliver
    assert "__sangamVoiceSession" in deliver
    # No-lane desktop explains plainly instead of hiding/recording.
    assert "Dictation needs a speech engine" in CTRL
    assert "faster-whisper" in CTRL


def test_whisper_translate_task_and_openai_translations():
    engines = (ROOT / "mainfiles/backend/voice/engines.py").read_text(encoding="utf-8")
    assert 'task="translate" if translate_to_english' in engines
    assert 'endpoint = "translations" if translate else "transcriptions"' in engines  # P51 seam: B+C union
    route = (ROOT / "mainfiles/backend/api_routes/voice_routes.py").read_text(encoding="utf-8")
    assert "translate_to_english: bool = Form(default=False)" in route
    assert 'out["english_prompt"] = bool(' in route  # P51B2-A honest claim


def test_replace_second_code_block_not_corrupted():
    from backend.chat_perfection import code_block_languages, replace_code_block
    content = ("A\n```python\nprint(1)\n```\nB\n```js\nlet x=1\n```\n"
               "C\n~~~python\nprint(3)\n~~~\n")
    assert replace_code_block(content, 1, "let y=2") == content.replace(
        "let x=1", "let y=2")
    assert replace_code_block(content, 2, "print(9)") == content.replace(
        "print(3)", "print(9)")
    assert code_block_languages(content) == ["python", "js", "python"]
    nested = "````markdown\n```python\nx\n```\n````\n```js\ny\n```"
    assert code_block_languages(nested) == ["markdown", "js"]
    assert replace_code_block(content, 5, "no") is None
    assert replace_code_block(content, -1, "no") is None


def test_code_ask_school_topics_not_code():
    from backend.providers.ollama import is_code_ask
    for ask in ("explain class 10 maths chapter 1", "function of heart",
                "python kya hai", "what is python"):
        assert not is_code_ask(ask), ask
    for ask in ("write python code for snake game", "snake game banao",
                "explain this code", "calculator banao"):
        assert is_code_ask(ask), ask


def test_analyze_currency_columns_numeric():
    from backend.data_analysis import compute_stats, parse_csv
    dataset = parse_csv('item,price\nPen,₹50\nBook,"₹1,200"\nLoss,(500)\n')
    assert dataset.column_kind("price") == "numeric"
    assert [row["price"] for row in dataset.rows] == [50.0, 1200.0, -500.0]
    stats = compute_stats(dataset)
    assert stats  # numeric stats exist, not empty text column
    # Percent stays explicit-normalize territory, IDs stay text.
    pct = parse_csv("name,score\nA,90%\nB,80%\n")
    assert pct.column_kind("score") == "text"
    ids = parse_csv("code,marks\n007,90\n008,80\n")
    assert ids.column_kind("code") == "text"
