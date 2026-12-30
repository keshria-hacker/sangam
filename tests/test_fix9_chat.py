"""FIX9-CHAT (fix-and-perfect round 9): chat / voice defects.

No new features. Hunted: local-model warm-up/size/plain-chat routing,
provider stream terminal/tool frames, SSE framing, circuit-breaker
probe cancellation, fallback routing numbers, voice-approval spelling,
spoken decisions, speech cleaning (currency), dictation cleanup,
response-controller tool blocks, ghost completion dismissal, recorder
races, barge-in cleanup, browser TTS failure, chat search word cap.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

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
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""


# --- local model: warm-up must recognise the ids Sangam itself saves ----

def test_saved_default_ollama_plain_id_warms():
    from backend.providers.ollama import saved_default_ollama_model

    # Model ids in the catalogue are ollama::<name> (and legacy
    # ollama:<name>); only ollama::ollama/<name> warmed before, so a
    # saved default chosen from those rows paid the full cold load.
    assert saved_default_ollama_model(
        '{"defaultModel": "ollama::qwen2.5:0.5b"}') == "qwen2.5:0.5b"
    assert saved_default_ollama_model(
        '{"defaultModel": "ollama:qwen2.5:0.5b"}') == "qwen2.5:0.5b"
    assert saved_default_ollama_model(
        '{"defaultModel": "ollama::ollama/qwen2.5:0.5b"}') == "qwen2.5:0.5b"
    assert saved_default_ollama_model(
        '{"defaultModel": "openai::gpt-5"}') is None
    js = _read("features/models/models.js")
    assert "ollama(?:::|\\/|:)" in js, js[js.find("const local"):][:300]


def test_preload_without_running_loop_does_not_poison_cooldown():
    from backend.providers import ollama

    ollama._preload_tasks.clear()
    ollama._preload_last.clear()
    # Called from a sync context (no running loop): nothing was
    # scheduled, so the 60 s cooldown must not block the next,
    # real trigger.
    assert ollama.schedule_ollama_preload("q:0.5b") is False
    assert "q:0.5b" not in ollama._preload_last

    async def run():
        with patch.object(ollama, "preload_ollama_model",
                          AsyncMock(return_value=True)):
            assert ollama.schedule_ollama_preload("q:0.5b") is True
            await asyncio.sleep(0.05)
        ollama._preload_tasks.clear()
        ollama._preload_last.clear()

    asyncio.run(run())


def test_ollama_size_from_tag_and_tiny_plain_live_questions():
    from backend.providers.ollama import ollama_model_size_b, tiny_local_plain_chat

    # A custom name mentioning 1b with a :latest tag is not proven
    # tiny — stripping its tools / capping its reply was wrong.
    assert ollama_model_size_b("my-1b-model:latest") is None
    assert ollama_model_size_b("ollama::my-1b-model:latest") is None
    # The tag's first size is the model: a 1.5b distill of a 7b
    # teacher is tiny; a 30b MoE with 3b active is not.
    assert ollama_model_size_b("deepseek-r1:1.5b-distill-qwen-7b") == 1.5
    assert ollama_model_size_b("qwen3:30b-a3b") == 30.0
    assert ollama_model_size_b("qwen2.5:0.5b") == 0.5
    assert ollama_model_size_b("smollm2-360m-instruct") == 0.36
    # Live-information questions need the tool loop (web search),
    # even from a tiny model; plain chat still skips it.
    for prompt in ("what is the weather today", "latest news please",
                   "what is the bitcoin price", "football score please",
                   "current headlines"):
        assert tiny_local_plain_chat("qwen2.5:0.5b", prompt) is False, prompt
    assert tiny_local_plain_chat("qwen2.5:0.5b", "hi, how are you") is True


# --- provider streaming --------------------------------------------------

def test_ollama_terminal_chunk_and_malformed_tool_calls():
    from backend.providers import ollama

    lines = [
        json.dumps({"message": {"content": "Hi"}, "done": False}),
        json.dumps({"message": {"tool_calls": [
            {"id": 7, "function": {"name": "create_note",
                                   "arguments": {"title": "x"}}},
            {"function": {"name": None, "arguments": "{}"}},
            {"function": {"name": "search", "arguments": ["q"]}},
        ]}, "done": False}),
        # Terminal frame with no finish reason / usage / content:
        # it must still be yielded as terminal, not dropped.
        json.dumps({"message": {}, "done": True,
                    "prompt_eval_count": True, "eval_count": -3}),
    ]

    class _Response:
        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            for line in lines:
                yield (line + "\n").encode()

    class _Stream:
        async def __aenter__(self):
            return _Response()

        async def __aexit__(self, *args):
            return False

    class _Client:
        def stream(self, *_args, **_kwargs):
            return _Stream()

    class _ClientCtx:
        async def __aenter__(self):
            return _Client()

        async def __aexit__(self, *args):
            return False

    async def run():
        provider = ollama.OllamaProvider.__new__(ollama.OllamaProvider)
        with patch.object(ollama, "probe_ollama", AsyncMock(return_value=True)), \
                patch.object(ollama, "_try_start_ollama",
                          AsyncMock(return_value=False)), \
                patch.object(ollama, "async_client",
                             lambda **_kwargs: _ClientCtx()):
            return [chunk async for chunk in provider.stream_completion(
                "ollama::qwen2.5:0.5b", [{"role": "user", "content": "hi"}])]

    chunks = asyncio.run(run())
    assert chunks[-1].terminal is True, chunks
    assert chunks[-1].usage is None, chunks[-1]  # bool/negative counts
    calls = [c for chunk in chunks for c in (chunk.tool_calls or [])]
    assert [c["function"]["name"] for c in calls] == ["create_note", "search"]
    assert all(isinstance(c["id"], str) and c["id"] for c in calls)
    assert all(isinstance(c["function"]["arguments"], str) for c in calls)
    # Malformed image parts must not crash native-message building.
    native = ollama._native_messages([{
        "role": "user", "content": "look",
        "content_parts": [
            {"type": "image_url", "image_url": {"url": 42}},
            {"type": "image_url", "image_url": "nope"},
            {"type": "image_url",
             "image_url": {"url": "data:image/png;base64,AAAA"}},
        ]}])
    assert native[0]["images"] == ["AAAA"]


def test_sse_bom_and_done_whitespace_and_litellm_shapes():
    import httpx
    from backend.providers.base import iter_json_sse, parse_litellm_stream_chunk

    async def run():
        body = ('\ufeffdata: {"a": 1}\n\n'
                'data: [DONE] \n\n'
                'data: {"a": 2}\n\n')
        response = httpx.Response(200, content=body.encode())
        return [frame async for frame in iter_json_sse(response)]

    assert asyncio.run(run()) == [{"a": 1}]

    # Non-string delta text / a string tool_calls must never enter
    # the reply as objects or per-character tool calls.
    chunk = SimpleNamespace(
        choices=[SimpleNamespace(
            delta=SimpleNamespace(content=[{"type": "text", "text": "hi"}],
                                  reasoning_content=42,
                                  tool_calls="create_note",
                                  citations=None, artifacts=None),
            finish_reason=None)],
        usage=None)
    assert parse_litellm_stream_chunk(chunk) is None
    chunk.choices[0].delta.content = "hi"
    chunk.choices[0].delta.reasoning_content = None
    parsed = parse_litellm_stream_chunk(chunk)
    assert parsed.text == "hi" and parsed.tool_calls is None
    # choices that is not a list must not crash.
    assert parse_litellm_stream_chunk(
        SimpleNamespace(choices={"0": {}}, usage=None)) is None


def test_circuit_half_open_probe_cancelled_does_not_wedge_provider():
    from backend.providers.fallback_chain import FallbackChain

    async def run():
        chain = FallbackChain()
        chain.configure(["ollama"])
        breaker = chain.breakers.get("ollama")
        breaker.failure_threshold = 1
        breaker.cooldown_seconds = 0.0

        async def fail():
            raise RuntimeError("down")

        with contextlib.suppress(RuntimeError):
            await chain.execute(fail, "ollama")
        assert breaker.state.value == "open"

        async def hang():
            await asyncio.sleep(60)

        # The half-open probe is cancelled (user pressed Stop):
        # the provider must not stay half-open with a probe
        # "in flight" forever, refusing every later message.
        task = asyncio.create_task(chain.execute(hang, "ollama"))
        await asyncio.sleep(0.05)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        async def ok():
            return "fine"

        assert await chain.execute(ok, "ollama") == "fine"

    asyncio.run(run())


def test_choose_provider_non_finite_numbers_and_bad_round_robin():
    from backend.providers.fallback_chain import choose_provider

    nan, inf = float("nan"), float("inf")
    # NaN cost is unknown cost, never "lowest known cost (nan)".
    pid, why = choose_provider(
        ["a", "b"], "cost-optimized",
        {"a": {"cost_per_1k": nan}, "b": {"cost_per_1k": 5}})
    assert pid == "b" and "nan" not in why["reason"]
    pid, _ = choose_provider(
        ["a", "b"], "cost-optimized",
        {"a": {"cost_per_1k": -inf}, "b": {"cost_per_1k": 0}})
    assert pid == "b"
    # NaN quota remaining is not healthy capacity.
    pid, _ = choose_provider(
        ["a", "b"], "priority",
        {"a": {"quota": {"remaining": nan, "limit": 10}},
         "b": {"quota": {"remaining": 5, "limit": 10}}})
    assert pid == "b"
    for strategy in ("headroom", "quota-weighted"):
        pid, why = choose_provider(
            ["a", "b"], strategy,
            {"a": {"quota": {"remaining": nan, "limit": 10}},
             "b": {"quota": {"remaining": 5, "limit": 10}}})
        assert pid == "b" and "nan" not in why["reason"], strategy
    # A corrupt round-robin index restarts the rotation, not crashes.
    for bad in ("x", nan, inf, None, True):
        state = {"index": bad}
        pid, _ = choose_provider(["a", "b"], "round-robin", {},
                                 round_robin_state=state)
        assert pid == "a", bad


# --- voice approval / spoken decisions -----------------------------------

def test_sensitive_tool_camel_case_spellings():
    from backend.voice.session import is_sensitive_tool

    for name in ("deleteFile", "sendEmail", "runShell", "executeCode",
                 "fileDelete", "emailSend", "removeNote", "publishPost",
                 "chargeCard", "gitPush", "enableAutomation",
                 "mcp.deleteFile", "server/deleteNote"):
        assert is_sensitive_tool(name) is True, name
    for name in ("create_note", "read_file", "search_web", "listNotes"):
        assert is_sensitive_tool(name) is False, name


def test_spoken_decision_curly_apostrophe_and_clear_forms():
    from backend.voice.session import parse_spoken_decision

    assert parse_spoken_decision("don’t") is False
    assert parse_spoken_decision("don’t do it") is False
    assert parse_spoken_decision("yeah please") is True
    assert parse_spoken_decision("yep please") is True
    assert parse_spoken_decision("ok go ahead") is True
    assert parse_spoken_decision("approve that") is True
    assert parse_spoken_decision("reject it") is False
    assert parse_spoken_decision("no way") is False
    # Hedged / mixed still decides nothing.
    assert parse_spoken_decision("yes but wait") is None
    assert parse_spoken_decision("maybe yes") is None


# --- speech cleaning / dictation -----------------------------------------

def test_clean_for_speech_currency_and_mailto_both_sides():
    from backend.voice.service import _clean_for_tts

    for text, kept in (
        ("It costs $5 and $10 total", ("$5", "$10")),
        ("Price is $5. Tax is $1.", ("$5", "$1")),
        ("Mail <mailto:hi@example.com> please", ("hi@example.com",)),
    ):
        cleaned = _clean_for_tts(text)
        for piece in kept:
            assert piece in cleaned, (text, cleaned)
    assert _clean_for_tts("Formula $x+1$ done") == "Formula x+1 done"

    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify([
  m.cleanForSpeech('It costs $5 and $10 total'),
  m.cleanForSpeech('Price is $5. Tax is $1.'),
  m.cleanForSpeech('Mail <mailto:hi@example.com> please'),
  m.cleanForSpeech('Formula $x+1$ done'),
]));
""")
    assert "$5" in out[0] and "$10" in out[0], out
    assert "$5" in out[1] and "$1" in out[1], out
    assert "hi@example.com" in out[2], out
    assert out[3] == "Formula x+1 done", out


def test_dictation_uh_huh_and_acronym_sentence():
    from backend.voice.dictation_cleanup import clean_dictation

    # "uh huh" (no hyphen, as STT writes it) is an answer.
    assert clean_dictation("uh huh yes")["text"].lower().startswith("uh huh")
    assert clean_dictation("mm hmm ok")["text"].lower().startswith("mm hmm")
    # An acronym ending a sentence still ends it.
    assert clean_dictation("U.S.A. is big. it is")["text"] == \
        "U.S.A. is big. It is"
    # A quoted sentence start is capitalised.
    assert "“World”" in clean_dictation(
        "hello period open quote world close quote")["text"]


def test_tts_stt_engine_bad_returns_are_plain_voice_errors():
    from backend.voice import service

    class _Tts:
        name = "fake"

        def synthesize(self, _text, _voice_id, speed=None):
            assert speed is None or speed > 0
            return b"", "audio/wav"

    class _Stt:
        name = "fake"

        def transcribe(self, _audio, _filename):
            return {"text": "hi"}

    with patch.object(service, "_tts", return_value=_Tts()):
        try:
            service.synthesize("hello", speed=float("nan"))
            raise AssertionError("empty audio accepted")
        except service.VoiceError:
            pass
    with patch.object(service, "_stt", return_value=_Stt()):
        try:
            service.transcribe(b"audio", "a.webm")
            raise AssertionError("non-string transcript accepted")
        except service.VoiceError:
            pass


# --- response controller / Thinking tool blocks --------------------------

def test_response_controller_tool_block_integrity():
    out = _node(STUBS + """
const rc = await import(
  './mainfiles/frontend/js/features/chat/response_controller.js');
const ev = [];
const c = rc.createResponseController({
  textDelta: (t) => ev.push(['text', t]),
  toolStart: (e) => ev.push(['toolStart', e.metadata?.tool_call_id]),
  toolInputDelta: (e) => ev.push(['toolInput', e.toolId, e.content]),
  warning: (w) => ev.push(['warn', w]),
});
const send = (type, extra = {}) => c.handleSSE({ event: 'response_event',
  data: JSON.stringify({ type, ...extra }) });
send('message_start', { sequence: 0, message_id: 'm1' });
send('tool_start', { sequence: 1, metadata: { tool_call_id: 't1' } });
send('tool_start', { sequence: 2, metadata: { tool_call_id: 't1' } });
send('tool_input_delta', { sequence: 3,
  metadata: { tool_call_id: 'OTHER', arguments: '{"x":1}' } });
send('tool_input_delta', { sequence: 4, content: '{"y":2}' });
c.flush();
// Malformed frames never crash the stream loop or enter the reply.
let crashed = false;
try { c.handleSSE(null); c.handleSSE({ event: 'message', data: { x: 1 } }); }
catch { crashed = true; }
console.log(JSON.stringify({ ev, crashed }));
""")
    starts = [e for e in out["ev"] if e[0] == "toolStart"]
    assert starts == [["toolStart", "t1"]], out  # no duplicate Thinking step
    inputs = [e for e in out["ev"] if e[0] == "toolInput"]
    assert inputs == [["toolInput", "t1", '{"y":2}']], out
    assert out["crashed"] is False, out
    assert not [e for e in out["ev"] if e[0] == "text"], out


# --- composer ghost / recorder / barge / browser TTS ---------------------

def test_ghost_escape_blur_and_abort_cancel_pending_timer():
    js = _read("features/composer/ghost.js")
    # clear() must also cancel the pending request timer and stale
    # any in-flight request — Escape/blur before the ghost appeared
    # used to let it pop up anyway 650 ms later.
    clear_body = js[js.find("function clear()"):][:400]
    assert "clearTimeout(timer)" in clear_body, clear_body
    assert "seq += 1" in clear_body, clear_body
    # Escape dismisses even while the ghost is still pending.
    keydown = js[js.find("addEventListener('keydown'"):][:600]
    assert "e.key === 'Escape'" in keydown.split("if (!ghost")[0] or \
        "timer" in keydown.split("Tab")[0], keydown


def test_recorder_stale_events_and_start_failure_release_mic():
    js = _read("features/voice/controller.js")
    # A discarded recorder's late data/stop must not contaminate or
    # steal the recording that replaced it.
    assert "if (recorder !== currentRecorder) return;" in js.split(
        "ondataavailable")[1][:200]
    assert "if (recorder !== currentRecorder) return;" in js.split(
        "recorder.onstop")[1][:200]
    # Constructor/start throwing after getUserMedia must stop the
    # stream tracks (mic left on with no recorder).
    catch_body = js[js.find("} catch (err) {", js.find("dictStarting = true")):][:700]
    assert "getTracks" in catch_body and ".stop()" in catch_body, catch_body
    # Safari records mp4: the upload filename must match the blob,
    # and a non-string STT reply must never be inserted as
    # "[object Object]" (and auto-sent).
    assert "dictation.webm" not in js
    assert "typeof text !== 'string'" in js or \
        'typeof text !== "string"' in js


def test_barge_monitor_undefined_close_resume_and_caption_surrogate():
    js = _read("features/voice/session.js")
    # ctx.close()/resume() return undefined in some browsers;
    # .catch on undefined crashed barge-in before it fired.
    assert "ctx.close().catch" not in js
    assert "ctx.resume?.().catch" not in js
    assert "__ctx?.close?.().catch" not in js
    # Analyser failure must stop the interval + mic, not throw
    # every 100 ms forever.
    interval = js[js.find("bargeTimer = window.setInterval"):][:700]
    assert "try" in interval and "stopBargeMonitor" in interval, interval
    # Caption truncation must not split a surrogate pair.
    assert "0xD800" in js or "charCodeAt" in js.split("noteVoiceReply")[1][:600]


def test_browser_tts_throw_cancels_queue_and_watchdog():
    js = _read("features/voice/controller.js")
    body = js[js.find("async function browserSpeak"):js.find("export function stopSpeaking")]
    # If speak()/utterance construction throws mid-queue, queued
    # utterances and the resume watchdog must not live on after
    # the state went idle.
    queue_catch = body[body.find("window.speechSynthesis.speak(utter);"):]
    assert "speechSynthesis.cancel" in queue_catch, queue_catch
    assert "settle(true)" in queue_catch, queue_catch


# --- chat search ----------------------------------------------------------

def test_chat_search_all_words_and_empty_quotes():
    from backend.api_routes.common import chat_text_matches

    # Words past the eighth were silently ignored (false hits).
    clause = str(chat_text_matches(
        "one two three four five six seven eight nine ten"))
    assert clause.count("messages.content") == 10, clause
    # An empty quoted search must not match every chat: it falls
    # back to the literal quotes, which match almost nothing.
    empty = str(chat_text_matches('""'))
    assert "messages.content" in empty, empty
    params = chat_text_matches('""').compile().params
    assert all(v.strip("%") for v in params.values()), params
