"""FIX8-CHAT (fix-and-perfect round 8, hunt A): chat/voice/Jarvis.

No new features. Customer journeys probed for defects rounds 1-7
missed: stated reminder times silently dropped, natural Jarvis
phrasings falling to the model, temporary-chat writes, Tune ignored
in temporary chat, continue losing tool selection, maths injected
into link URLs/code, speech cleaning gaps (frontend + server),
dictation cascade, voice-approval sensitive-name spellings, tool
selection NaN, VAD truncation, multi-word chat search.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _node(script):
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, capture_output=True, text=True, timeout=60, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


STUBS = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {} };
"""


# --- instant reminders: stated time must never silently vanish ----------

def test_reminder_stated_times_fall_through_not_no_time():
    from backend.instant_commands import parse_instant_command as parse

    for text in (
        "remind me to call mom at 5",
        "remind me at 5 to call mom",
        "remind me to call mom at noon",
        "remind me to call mom tomorrow at midnight",
        "remind me to call mom this evening",
        "remind me to pay rent every day at 9 am",
        "remind me to take medicine daily",
        # FIX23-E2E: "in half an hour" is now honoured exactly.
        "remind me to call mom in a few minutes",
        "remind me to submit the form by Friday",
        "remind me to call mom on 25 December",
        "remind me to call mom before 5 pm",
        "remind me to call mom around 5 pm",
        "remind me to wake up at 6 in the morning",
        "remind me to call mom after lunch",
    ):
        assert parse(text) is None, text
    # Words that merely mention a time stay plain reminders.
    assert parse("remind me to call the 5 pm train driver")["due"] == {
        "kind": "none"}
    assert parse("remind me to book tickets for the Friday movie")
    # Honoured times still parse.
    assert parse("remind me to call mom at 5 pm")["due"]["kind"] == "next_at"
    assert parse("remind me to call mom in 2 hours")["due"]["kind"] == (
        "in_minutes")
    # FIX26-E2E: next-<weekday> honoured since FIX24; pin updated.
    assert parse("remind me to call mom next Monday")["due"] == {
        "kind": "weekday_at", "weekday": 0, "hour": 9, "minute": 0}


def test_instant_natural_please_now_and_can_you():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("time please")["command"] == "time"
    assert parse("what time is it now")["command"] == "time"
    assert parse("can you tell me the time")["command"] == "time"
    assert parse("tell me the time please")["command"] == "time"
    assert parse("what's the date today")["command"] == "date"
    assert parse("stop please")["command"] == "stop"
    assert parse("undo please")["command"] == "undo"
    assert parse("what needs me please")["command"] == "what_needs_me"
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify(['time please', 'what time is it now',
  'stop please', 'undo please', 'what needs me please',
  'can you tell me the time'].map((t) => m.isInstantCandidate(t))));
""")
    assert out == [True] * 6, out


def test_note_filler_words_not_saved_as_text():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("note down buy milk")["text"] == "buy milk"
    assert parse("make a note of buy milk")["text"] == "buy milk"
    assert parse("take note of buy milk")["text"] == "buy milk"
    # Verbatim after a colon stays verbatim.
    assert parse("note: down the road")["text"] == "down the road"


def test_calculate_negative_and_times_sign():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("calculate -5 + 3")["expression"] == "-5 + 3"
    plan = parse("what is 2 x 3")
    assert plan and plan["command"] == "calculate", plan
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify([m.isInstantCandidate('calculate -5 + 3'),
  m.isInstantCandidate('what is 2 x 3')]));
""")
    assert out == [True, True], out


def test_timer_label_plain_hours():
    import asyncio

    from backend.instant_commands import run_instant_command

    class _Db:
        def add(self, _obj):
            pass

        async def flush(self):
            pass

        async def execute(self, _stmt):
            # FIX22-E2E: instant creates journal since FIX19;
            # the prune DELETE needs execute on the fake.
            return None

    # 90-minute timer: label must not read "5400 seconds".
    msg = asyncio.run(run_instant_command(
        _Db(), user_id="u1", text="set a timer for 90 minutes"))["message"]
    assert "5400" not in msg and "1 hour" in msg, msg


# --- Jarvis open surface: natural phrasings ------------------------------

def test_open_intent_natural_phrasings_backend_and_frontend():
    from backend.capability_manifest import parse_open_intent as parse

    for text, surface in (
        ("can you open image tab", "create.image"),
        ("could you open the image tab please", "create.image"),
        ("open image tab?", "create.image"),
        ("hey sangam open image tab", "create.image"),
        ("sangam, please open image tab", "create.image"),
        ("open the image tab now", "create.image"),
        ("switch to image tab", "create.image"),
        ("open calendar please now", "work.calendar"),
    ):
        plan = parse(text)
        assert plan and plan["surface_id"] == surface and plan["pure"], (
            text, plan)
    compound = parse("open image tab & create a cat")
    assert compound and not compound["pure"] and "cat" in compound["rest"]
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/chat/surface_actions.js');
console.log(JSON.stringify(['can you open image tab?', 'hey sangam open image',
  'open image now', 'switch to image tab',
  'open image tab & create a cat'].map((t) => m.parseOpenIntent(t))));
""")
    assert [row["surfaceId"] for row in out] == ["create.image"] * 5, out
    assert out[-1]["pure"] is False, out


# --- temporary chat -------------------------------------------------------

def test_temporary_chat_never_writes_via_instant_or_spec():
    src = _read("features/chat/chat.js")
    block = src[src.index("async function handleSendInner"):]
    block = block[:block.index("const recording =")]
    # The instant/spec/open pre-routing must refuse plainly in
    # temporary mode instead of saving a note/reminder/spec.
    assert "temporaryMode" in block.split("isInstantCandidate")[0], block[:2000]
    assert "Temporary chat is not saved" in block, block[:2000]


def test_temporary_chat_sends_tune_temperature_and_limit():
    src = _read("features/chat/chat.js")
    block = src[src.index("async function runTemporaryGeneration"):]
    block = block[:block.index("stopBackgroundPoll")]
    assert "temperature" in block and "max_tokens" in block, block


def test_continue_restores_tool_selection_and_reply_media():
    src = _read("features/chat/chat.js")
    block = src[src.index("function continueResponse"):]
    block = block[:block.index("Core generation logic")]
    assert "tool_names" in block, block
    assert "reply_media" in block, block


# --- markdown maths --------------------------------------------------------

def test_maths_not_injected_into_links_code_or_long_fences():
    out = _node("""
globalThis.marked = { parse: (s) => s };
globalThis.DOMPurify = { sanitize: (s) => s };
const md = await import('./mainfiles/frontend/js/shared/markdown.js');
console.log(JSON.stringify({
  link: md.parseMarkdown('[price](https://e.com/$a$b) and $x$'),
  indented: md.parseMarkdown('Para\\n\\n    code $x$ here\\n\\nAfter $y$'),
  four: md.parseMarkdown('````\\n```\\n$x$\\n```\\n````'),
  mermaidInfo: md.parseMarkdown('```mermaid title=Flow\\ngraph TD\\n```'),
  triple: md.parseMarkdown('$$$y$$$'),
}));
""")
    assert "https://e.com/$a$b" in out["link"], out
    assert out["link"].count("math-inline") == 1, out
    assert out["indented"].count("math-inline") == 1, out
    assert "math-inline" not in out["four"], out
    assert "mermaid-diagram" in out["mermaidInfo"], out
    assert out["triple"].count("math-") == 1, out


# --- speech cleaning -------------------------------------------------------

def test_clean_for_speech_reference_links_tables_entities():
    out = _node(STUBS + """
const v = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify({
  ref: v.cleanForSpeech('See [docs][1].\\n\\n[1]: https://x.y'),
  table: v.cleanForSpeech('A | B\\n--- | ---\\n1 | 2'),
  entity: v.cleanForSpeech('Wait &mdash; done &copy; 2026 &#8212; ok'),
  setext: v.cleanForSpeech('Title\\n=====\\n\\nbody'),
  paren: v.cleanForSpeech('[link](https://e.com/a_(b)) end'),
  maths: v.cleanForSpeech('Area $x^2$ and $$y$$ done'),
}));
""")
    assert "[1]" not in out["ref"] and "docs" in out["ref"], out
    assert "---" not in out["table"], out
    assert "&mdash;" not in out["entity"] and "&copy;" not in out["entity"], out
    assert "=====" not in out["setext"], out
    assert out["paren"] == "link end", out
    assert "$" not in out["maths"], out


def test_server_tts_cleaning_matches_frontend_floor():
    from backend.voice.service import _clean_for_tts

    assert _clean_for_tts("```python\ncode\n(no close)") == "[code omitted]"
    assert "https://" not in _clean_for_tts("See https://example.com/a_b now")
    assert "[1]" not in _clean_for_tts("See [docs][1].\n\n[1]: https://x.y")
    assert "---" not in _clean_for_tts("A | B\n--- | ---\n1 | 2")
    assert "&mdash;" not in _clean_for_tts("Wait &mdash; done")
    assert "[^1]" not in _clean_for_tts("Claim.[^1]\n\n[^1]: source")
    assert ">" not in _clean_for_tts("> quoted words")
    assert "snake_case" not in _clean_for_tts("the snake_case name")


# --- dictation -------------------------------------------------------------

def test_dictation_custom_words_do_not_cascade():
    from backend.voice.dictation_cleanup import clean_dictation

    out = clean_dictation(
        "automation is ready",
        custom_words={"automation": "ai workflow",
                      "ai": "artificial intelligence"})
    assert out["text"] == "Ai workflow is ready", out


def test_dictation_filler_quotes_abbreviation_pronoun():
    from backend.voice.dictation_cleanup import clean_dictation

    assert clean_dictation("uh-huh that works")["text"] == "Uh-huh that works"
    out = clean_dictation("say open quote sangam close quote period done")
    assert "“sangam”" in out["text"], out
    out = clean_dictation("use e.g. the red one period i will go")
    assert "the red one" in out["text"] and "The red" not in out["text"], out
    assert "I will go" in out["text"], out
    out = clean_dictation("i think i am ready")
    assert out["text"] == "I think I am ready", out


# --- voice approval ---------------------------------------------------------

def test_sensitive_tool_name_spellings():
    from backend.voice.session import is_sensitive_tool

    for name in ("server__delete_file", "file_delete", "remove_note",
                 "email_send", "delete-file", "mcp:delete_file",
                 "run_shell", "enable_automation", "charge_card",
                 "message_send", "publish", "delete", "git_push",
                 "erase_backup", "wipe_disk"):
        assert is_sensitive_tool(name), name
    for name in ("create_note", "read_file", "web_search",
                 "calculate_arithmetic", "open_surface"):
        assert not is_sensitive_tool(name), name


def test_spoken_decision_clear_variants():
    from backend.voice.session import parse_spoken_decision

    for text in ("please approve", "approve please", "yes do it",
                 "okay yes", "allow please", "go ahead please"):
        assert parse_spoken_decision(text) is True, text
    for text in ("no don't", "don't do it", "never mind", "no please"):
        assert parse_spoken_decision(text) is False, text
    # Hedged/mixed still decides nothing.
    assert parse_spoken_decision("yes but wait") is None
    assert parse_spoken_decision("maybe") is None


# --- tool selection -----------------------------------------------------------

def test_tool_selection_non_finite_scores_never_narrow():
    from backend.agent_runtime.tool_selection import select_tools

    cands = [{"name": f"tool_{i}", "description": f"d{i}"}
             for i in range(8)]

    def nan_embed(texts):
        return [[float("nan")]] + [[1.0]] * (len(texts) - 1)

    out = select_tools("hello", cands, max_tools=3, embed_fn=nan_embed)
    assert all(math.isfinite(v) for v in out["scores"].values()), out
    json.dumps(out["scores"], allow_nan=False)  # must be real JSON


def test_tool_selection_verb_forms_force_exact_tool():
    from backend.agent_runtime.tool_selection import select_tools

    cands = [{"name": "create_automation", "description": "x"}] + [
        {"name": f"tool_{i}", "description": f"d{i}"} for i in range(8)]

    def embed(texts):
        # Every other tool embeds closer than create_automation, so
        # only the exact-name force can save it.
        return [[1.0, 0.0], [0.0, 1.0]] + [[1.0, 0.0]] * (len(texts) - 2)

    out = select_tools("creating a daily automation", cands,
                       max_tools=3, embed_fn=embed)
    assert "create_automation" in out["selected"], out


# --- VAD ----------------------------------------------------------------------

def test_vad_truncated_and_bad_frame_plain_errors():
    import io
    import wave

    import pytest
    from backend.voice.vad import detect_voice_activity

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(3)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x10\x00" * 100)
    with pytest.raises(ValueError, match="(?i)truncated|incomplete|readable"):
        detect_voice_activity(buf.getvalue()[:-5])
    with pytest.raises(ValueError):
        detect_voice_activity(buf.getvalue(), frame_ms=0)


# --- barge monitor --------------------------------------------------------------

def test_barge_monitor_source_failure_releases_mic():
    src = _read("features/voice/session.js")
    block = src[src.index("async function startBargeMonitor"):]
    block = block[:block.index("function stopBargeMonitor")]
    assert "createMediaStreamSource" in block
    # The source/analyser setup must be inside a guard that releases
    # the microphone stream on failure, like the AudioContext ctor.
    setup = block[block.index("createMediaStreamSource") - 400:]
    assert "try {" in setup and "catch" in setup, setup
    assert "stopBargeMonitor" in setup, setup


# --- chat search ------------------------------------------------------------------

def test_chat_search_multi_word_matches_across_messages():
    from backend.api_routes.common import chat_text_matches

    clause = str(chat_text_matches("cat budget"))
    # Both words must match (AND), each in title or any message.
    assert clause.count("messages.content") == 2, clause
    assert " AND " in clause, clause
    quoted = str(chat_text_matches('"cat budget"'))
    assert quoted.count("messages.content") == 1, quoted
