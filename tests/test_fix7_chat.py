"""FIX7-CHAT (fix-and-perfect round 7): chat/voice defect hunt.

No new features. Node behaviour tests where the module is pure
enough (response controller, SSE parser, composer formatter,
markdown preprocessing, speech cleaning/chunking), Python tests
for routing/dictation/approval/heartbeat, static pins for the
frontend races (FIX2-FIX6 style).
"""
from __future__ import annotations

import asyncio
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


CHAT = "features/chat/chat.js"
MSG = "features/chat/message_view.js"
VOICE = "features/voice/controller.js"
SESSION = "features/voice/session.js"
RC = "./mainfiles/frontend/js/features/chat/response_controller.js"


def _rc(events_js, handlers_extra=""):
    return _node(f"""
import {{ createResponseController }} from '{RC}';
const seen = [];
const c = createResponseController({{
  textDelta: (t) => seen.push(['text', t]),
  reasoningDelta: (t) => seen.push(['reasoning', t]),
  toolStart: () => seen.push(['toolStart']),
  toolInputDelta: (t) => seen.push(['tool', t.content]),
  toolEnd: () => seen.push(['toolEnd']),
  toolResult: () => seen.push(['toolResult']),
  citation: () => seen.push(['citation']),
  error: (e) => seen.push(['error', e.code || e.message]),
  messageEnd: () => seen.push(['end']),
  warning: () => {{}},
  {handlers_extra}
}});
let seq = 0;
const ev = (type, extra = {{}}) => c.handleSSE({{event: 'response_event',
  data: JSON.stringify({{type, sequence: seq++, ...extra}})}});
{events_js}
console.log(JSON.stringify({{seen, finalized: c.isFinalized}}));
""")


# --- streaming order / background tab -------------------------------------

def test_tool_and_citation_do_not_overtake_buffered_text():
    """Buffered text (2nd token on) was still in the rAF buffer when
    tool_start/citation arrived, so the tool card/citation rendered
    BEFORE the words that preceded them."""
    out = _rc("""
ev('message_start'); ev('text_start');
ev('text_delta', {content: 'First '});
ev('text_delta', {content: 'words '});
ev('tool_start', {metadata: {tool_call_id: 't1', name: 'web_search'}});
ev('citation', {metadata: {title: 'Source'}});
""")
    kinds = [row[0] for row in out["seen"]]
    assert kinds.index("toolStart") > 1, out
    assert out["seen"][1] == ["text", "words "], out
    assert kinds.index("citation") > kinds.index("toolStart"), out


def test_tool_end_flushes_text_before_tool_result_order():
    out = _rc("""
ev('message_start'); ev('text_start');
ev('text_delta', {content: 'A'});
ev('text_delta', {content: 'B'});
ev('tool_start', {metadata: {tool_call_id: 't1'}});
ev('tool_input_delta', {content: '{"q":1}'});
ev('tool_end');
ev('tool_result', {metadata: {tool_call_id: 't1'}, content: 'ok'});
""")
    assert out["seen"] == [["text", "A"], ["text", "B"], ["toolStart"],
                           ["tool", '{"q":1}'], ["toolEnd"],
                           ["toolResult"]], out


def test_buffered_delta_flushes_without_animation_frame():
    """rAF never fires in a hidden tab: buffered tokens sat unrendered
    until the tab was shown again (batchWindowMs was accepted but
    never used). A timer fallback must flush them."""
    out = _node(f"""
globalThis.requestAnimationFrame = () => 999;
globalThis.cancelAnimationFrame = () => {{}};
import {{ createResponseController }} from '{RC}';
const seen = [];
const c = createResponseController({{
  textDelta: (t) => seen.push(t), warning: () => {{}},
}}, {{ batchWindowMs: 20 }});
let seq = 0;
const ev = (type, extra = {{}}) => c.handleSSE({{event: 'response_event',
  data: JSON.stringify({{type, sequence: seq++, ...extra}})}});
ev('message_start'); ev('text_start');
ev('text_delta', {{content: 'one '}});
ev('text_delta', {{content: 'two'}});
await new Promise((r) => setTimeout(r, 120));
console.log(JSON.stringify(seen));
""")
    assert out == ["one ", "two"], out


def test_sse_parser_bom_multiline_and_comment_tail():
    """A BOM before the first frame turned it into a legacy message
    (raw JSON in the reply); a multi-line data value lost its leading
    empty line; a heartbeat comment cut off at stream end was
    reported as a stream error after a complete reply."""
    out = _node("""
globalThis.localStorage = { getItem: () => null };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
const { parseSSE } = await import('./mainfiles/frontend/js/shared/http.js');
async function collect(text) {
  const bytes = new TextEncoder().encode(text);
  const stream = new ReadableStream({
    start(c) { c.enqueue(bytes); c.close(); },
  });
  const frames = [];
  for await (const f of parseSSE(stream)) frames.push(f);
  return frames;
}
console.log(JSON.stringify({
  bom: await collect('\\uFEFFevent: chat_id\\ndata: abc123\\n\\n'),
  multi: await collect('event: note\\ndata:\\ndata: second\\n\\n'),
  tail: await collect('data: [DONE]\\n\\n: heartbeat 12'),
}));
""")
    assert out["bom"] == [{"event": "chat_id", "data": "abc123"}], out
    assert out["multi"] == [{"event": "note", "data": "\nsecond"}], out
    assert out["tail"] == [{"event": "message", "data": "[DONE]"}], out


def test_trailing_plain_error_after_saved_reply_is_ignored():
    """The plain-text error copy (or a cut-off heartbeat turned into
    an error frame) arriving after [DONE] removed a saved reply and
    showed 'No reply' until reload."""
    src = _read(CHAT)
    block = src[src.index("if (event === 'error') {",
                          src.index("for await (const { event, data } of parseSSE(stream, { acceptFinalFrame: true }))")):]
    block = block[:block.index("continue;")]
    assert "replySaved" in block and "terminal" in block, block


def test_temporary_token_non_string_never_enters_reply():
    src = _read(CHAT)
    block = src[src.index("runTemporaryGeneration"):]
    block = block[:block.index("} else if (event === 'error')")]
    assert "typeof parsed.text === 'string'" in block or \
        "typeof token.text === 'string'" in block, block


def test_chat_paint_has_timer_fallback_for_hidden_tab():
    """The reply paint itself is rAF-only, so even flushed tokens did
    not paint in a hidden tab until it was shown."""
    src = _read(CHAT)
    assert "streamPaintTimer" in src or "paintFallback" in src


# --- composer menus / format / ghost ---------------------------------------

def test_slash_and_trigger_menus_cannot_delete_draft_on_stale_caret():
    """Menu open, click to the end of a longer draft, press Enter:
    runCommand sliced from the stale token start to the new caret
    and deleted everything between. Same in @/#/$/: triggers."""
    slash = _read("features/composer/slash.js")
    run = slash[slash.index("async function runCommand"):]
    run = run[:run.index("textarea.addEventListener('input'")]
    assert "tokenStart" in run and ("selectionStart" in run)
    assert "close()" in run.split("const value")[0] or "stale" in run.lower(), run
    trig = _read("features/composer/triggers.js")
    replace = trig[trig.index("function replaceToken"):]
    replace = replace[:replace.index("function run(")]
    assert "matchTrigger" in replace or "stale" in replace.lower(), replace


def test_slash_menu_accepts_capitalised_query():
    """/Image closed the menu (query regex was lowercase-only) while
    every other trigger accepts capitals."""
    slash = _read("features/composer/slash.js")
    assert "[a-zA-Z0-9-]" in slash


def test_format_toolbar_toggles_instead_of_stacking():
    """Bold on already-bold text made ****x****; Heading on a heading
    made '## ## x'; a selected URL became the link LABEL with a
    placeholder href."""
    out = _node("""
const { applyFormat } = await import(
  './mainfiles/frontend/js/features/composer/format_toolbar.js');
console.log(JSON.stringify({
  boldOff: applyFormat('**word**', 2, 6, 'bold'),
  boldSel: applyFormat('**word**', 0, 8, 'bold'),
  headingOff: applyFormat('## Title', 3, 8, 'heading'),
  listOff: applyFormat('- one\\n- two', 0, 11, 'list'),
  quoteOff: applyFormat('> quoted', 2, 8, 'quote'),
  numberedOff: applyFormat('1. one\\n2. two', 0, 13, 'numbered'),
  linkUrl: applyFormat('see https://example.com/x end', 4, 25, 'link'),
}));
""")
    assert out["boldOff"]["text"] == "word", out
    assert out["boldSel"]["text"] == "word", out
    assert out["headingOff"]["text"] == "Title", out
    assert out["listOff"]["text"] == "one\ntwo", out
    assert out["quoteOff"]["text"] == "quoted", out
    assert out["numberedOff"]["text"] == "one\ntwo", out
    assert out["linkUrl"]["text"] == \
        "see [link text](https://example.com/x) end", out


def test_ghost_completion_respects_setting_and_scroll():
    """Turning autocomplete off while a request was in flight still
    showed the ghost; a scrolled long draft showed it offset from
    the caret line."""
    src = _read("features/composer/ghost.js")
    assert src.count("promptAutocomplete") >= 2, src
    assert "scrollTop" in src


# --- attachments / paste ----------------------------------------------------

def test_large_paste_not_lost_when_attachment_refused():
    """Large paste-as-file preventDefaulted, then the attachment was
    refused (10 files already / duplicate) — the pasted words were
    gone and the toast still said 'attached'."""
    src = _read(CHAT)
    paste = src[src.index("addEventListener('paste'"):]
    paste = paste[:paste.index("addEventListener('keydown'")]
    assert "handleFileSelection([file])" in paste
    assert paste.index("handleFileSelection") < paste.index("preventDefault") \
        or "accepted" in paste, paste


def test_upload_without_file_id_is_a_failure_not_silent_drop():
    """An image upload validates its id; a file upload did not — a
    response without file_id marked the chip done and Send silently
    sent the message without the file."""
    src = _read(CHAT)
    block = src[src.index("const endpoint = placeholder.isImage"):]
    block = block[:block.index("renderFileChips();", block.index("previewText"))]
    assert "data.file_id" in block and \
        ("!/^[a-f0-9]{12}$/.test(data.file_id" in block
         or "typeof data.file_id" in block), block


def test_same_name_size_different_file_is_not_a_duplicate():
    """Duplicate detection was name+size only: a different file with
    the same name and byte size was silently skipped as 'already
    attached'."""
    src = _read(CHAT)
    assert "lastModified" in src[src.index("function handleFileSelection"):
                                 src.index("async function transcribeAttachment")]


def test_image_compression_keeps_name_type_and_sane_width():
    """Compressed JPEG bytes were uploaded under the .png name, and a
    negative imageMaxWidth setting reached canvas.width."""
    src = _read(CHAT)
    block = src[src.index("imageCompression"):]
    block = block[:block.index("const endpoint")]
    assert "Math.max" in block and "uploadFile.name" in block or \
        "form.append('file', uploadFile, uploadFile.name" in src, block


# --- markdown / speech text --------------------------------------------------

def test_currency_with_words_is_not_maths():
    out = _node("""
globalThis.marked = { parse: (s) => s };
globalThis.DOMPurify = { sanitize: (s) => s };
const md = await import('./mainfiles/frontend/js/shared/markdown.js');
console.log(JSON.stringify({
  each: md.parseMarkdown('It is $5 each, $10 for two.'),
  maths: md.parseMarkdown('Area $5x + 3$ units.'),
}));
""")
    assert "math-inline" not in out["each"], out
    assert "math-inline" in out["maths"], out


def test_mermaid_crlf_uppercase_and_tilde_fences():
    out = _node("""
globalThis.marked = { parse: (s) => s };
globalThis.DOMPurify = { sanitize: (s) => s };
const md = await import('./mainfiles/frontend/js/shared/markdown.js');
console.log(JSON.stringify({
  crlf: md.parseMarkdown('```mermaid\\r\\ngraph TD\\r\\n```'),
  upper: md.parseMarkdown('```Mermaid\\ngraph TD\\n```'),
  tilde: md.parseMarkdown('~~~mermaid\\ngraph TD\\n~~~'),
}));
""")
    for key in ("crlf", "upper", "tilde"):
        assert "mermaid-diagram" in out[key], out


def test_footnotes_render_during_streaming_too():
    """Streaming used plain marked.parse, so footnotes showed raw
    [^1] until the final render swapped them — layout jump."""
    src = _read("shared/markdown.js")
    block = src[src.index("export function renderMarkdownStream"):]
    block = block[:block.index("SG-0086 Markdown images")]
    assert "parseWithFootnotes" in block, block


def test_clean_for_speech_entities_tasks_and_rules():
    out = _node("""
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {} };
const v = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify({
  entity: v.cleanForSpeech('Fish &amp; chips &lt;3 &quot;yes&quot;'),
  task: v.cleanForSpeech('- [ ] buy milk\\n- [x] done thing'),
  rule: v.cleanForSpeech('Before\\n\\n---\\n\\nAfter'),
  footnote: v.cleanForSpeech('Claim.[^1] More.\\n\\n[^1]: The source'),
  www: v.cleanForSpeech('See www.example.com/page now'),
}));
""")
    assert "&amp;" not in out["entity"] and "&" in out["entity"], out
    assert "[" not in out["task"] and "buy milk" in out["task"], out
    assert "---" not in out["rule"], out
    assert "[^1]" not in out["footnote"], out
    assert "www.example" not in out["www"], out


def test_split_speech_chunks_never_splits_surrogate_or_loops():
    out = _node("""
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {} };
const v = await import('./mainfiles/frontend/js/features/voice/controller.js');
const chunks = v.splitSpeechChunks('a'.repeat(9) + '\\u{1F600}' + 'b'.repeat(9), 10);
console.log(JSON.stringify({ chunks,
  joined: chunks.join('').replace(/\\s/g, '') }));
""")
    for chunk in out["chunks"]:
        assert not (0xD800 <= ord(chunk[-1]) <= 0xDBFF), out
        assert not (0xDC00 <= ord(chunk[0]) <= 0xDFFF), out
    assert out["joined"].count("😀") == 1, out


# --- voice -------------------------------------------------------------------

def test_stale_browser_recognition_error_cannot_kill_new_dictation():
    """rec.onerror was unguarded (onend was guarded): aborting one
    browser dictation and starting another let the old error event
    idle the new session, clear its callback, or deliver the old
    words to the new approval."""
    src = _read(VOICE)
    block = src[src.index("rec.onerror"):]
    block = block[:block.index("rec.onend")]
    assert "browserRec !== rec" in block, block


def test_stale_recorder_error_cannot_kill_new_recording():
    src = _read(VOICE)
    block = src[src.index("recorder.onerror"):]
    block = block[:block.index("recorder.start()")]
    assert "recorder !==" in block or "currentRecorder" in block, block


def test_speak_code_only_does_not_stop_current_speech():
    """speak() stopped whatever was playing BEFORE checking the new
    text had anything speakable."""
    src = _read(VOICE)
    block = src[src.index("export async function speak"):]
    block = block[:block.index("const fetchChunk")]
    assert block.index("const chunks") < block.rindex("stopSpeaking()"), block


def test_audio_playback_failure_is_plain_not_silent():
    """audio.play() rejecting (autoplay policy) or a decode error
    ended read-aloud silently — state idle, no words, user tapping
    again with no idea why."""
    src = _read(VOICE)
    block = src[src.index("const url = URL.createObjectURL"):]
    block = block[:block.index("} catch (err)")]
    assert "showToast" in block, block


def test_browser_speech_rate_is_clamped_like_server():
    src = _read(VOICE)
    block = src[src.index("async function browserSpeak"):]
    block = block[:block.index("setSpeechState('speaking'")]
    assert "Math.min(2" in block and "Math.max(0.5" in block, block


def test_barge_monitor_failure_releases_microphone():
    """AudioContext construction throwing left the barge mic stream
    open with no monitor and no retry."""
    src = _read(SESSION)
    block = src[src.index("async function startBargeMonitor"):]
    block = block[:block.index("function stopBargeMonitor")]
    assert "stopBargeMonitor" in block.split("AudioContext", 1)[1], block


def test_thinking_step_trimming_is_honest():
    """Steps past the cap vanished silently; expanding Thinking on a
    long run showed only the tail with no sign anything was cut."""
    src = _read(MSG)
    block = src[src.index("export function addThinkingStatus"):]
    block = block[:block.index("export function setThinkingPhase")]
    assert "omitted" in block.lower(), block


def test_workspace_picker_keeps_pinned_models_first():
    """The workspace picker sorted pinned models first, then
    appendModelChoices re-read getModels() unsorted and threw the
    order away."""
    src = _read("features/models/models.js")
    assert "appendModelChoices(list, search.value" in src
    block = src[src.index("function appendModelChoices"):]
    block = block[:block.index("function navigateModelChoices")]
    assert "choices" in block or "models =" in block.split("\n")[0], block


# --- backend: dictation / approval / routing / heartbeat ---------------------

def test_dictation_cleanup_custom_word_backslash_and_cpp():
    """A written form containing \\1 crashed re.sub (500, transcript
    lost); a heard form like C++ never matched its \\b boundaries."""
    from backend.voice.dictation_cleanup import clean_dictation
    out = clean_dictation("path is home", custom_words={"home": r"C:\1\docs"})
    assert r"C:\1\docs" in out["text"], out
    out = clean_dictation("I like C++ a lot",
                          custom_words={"C++": "C plus plus"})
    assert "C plus plus" in out["text"], out


def test_stt_custom_words_validated_before_transcription():
    """Bad your-words JSON was parsed AFTER transcription (and usage
    recording): 422 and the transcript was thrown away."""
    src = (ROOT / "mainfiles/backend/api_routes/voice_routes.py").read_text(
        encoding="utf-8")
    block = src[src.index("async def speech_to_text"):]
    block = block[:block.index("async def create_voice_note")]
    # STT now goes through transcribe_dictation (English-translate
    # capable); your-words still parse before any transcription.
    assert block.index("parse_custom_words") < block.index("transcribe_dictation("), block


def test_sensitive_tool_name_normalised():
    from backend.voice.session import is_sensitive_tool
    assert is_sensitive_tool("Delete_Note")
    assert is_sensitive_tool("mcp.delete_file")
    assert is_sensitive_tool(" send_email ")
    assert not is_sensitive_tool("web_search")


def test_routing_ignores_impossible_numbers():
    """NaN/negative latency sorted as fastest; NaN price passed the
    cost cap; a negative context / blind votes skewed ranking."""
    from backend.model_routing import select_model
    decision = select_model(
        [{"id": "nan-lat", "context_window": 1000},
         {"id": "neg-lat", "context_window": 1000},
         {"id": "real", "context_window": 1000}],
        {"nan-lat": {"avg_duration_ms": math.nan, "runs": 3},
         "neg-lat": {"avg_duration_ms": -50, "runs": 3},
         "real": {"avg_duration_ms": 900, "runs": 3}},
        prefer="latency")
    assert decision["model_id"] == "real", decision
    decision = select_model(
        [{"id": "nan-price", "input_price_per_token_usd": math.nan,
          "output_price_per_token_usd": 0.0},
         {"id": "priced", "input_price_per_token_usd": 0.001,
          "output_price_per_token_usd": 0.001}],
        {}, prefer="cost", max_cost_usd=0.0001)
    assert decision["model_id"] != "nan-price" or \
        decision["estimated_cost_usd"] is None, decision
    assert all(row["avg_duration_ms"] is None or
               row["avg_duration_ms"] >= 0 for row in decision["scores"])


def test_idle_heartbeat_close_waits_for_pending_provider():
    """Closing the wrapper cancelled the pending __anext__ but did
    not await it before aclose() — aclose raced a running generator
    ('already running') and the provider could keep generating."""
    from backend.api_routes.chat_stream_routes import _with_idle_heartbeat

    events = []

    async def provider():
        try:
            yield "first"
            await asyncio.sleep(30)
            yield "never"
        finally:
            await asyncio.sleep(0.02)
            events.append("provider-closed")

    async def run():
        gen = _with_idle_heartbeat(provider(), interval=0.05,
                                   idle_timeout=5)
        assert await gen.__anext__() == (False, "first")
        await gen.aclose()
        return events

    assert asyncio.run(run()) == ["provider-closed"]
