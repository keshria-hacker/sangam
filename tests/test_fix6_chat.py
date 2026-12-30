"""FIX6-CHAT (fix-and-perfect round 6): chat/voice/composer defects.

No new features. Node behaviour tests for the response controller,
multi-tab draft recovery (two module instances = two browser tabs
sharing one localStorage), speech cleaning and markdown maths
preprocessing; static pins for the frontend races (FIX2-FIX5 style).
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
VOICE_JS = "features/voice/voice.js"
DRAFT = "features/chat/draft_recovery.js"
RC = "./mainfiles/frontend/js/features/chat/response_controller.js"


def _rc(events_js):
    return _node(f"""
import {{ createResponseController }} from '{RC}';
const seen = [];
const c = createResponseController({{
  textDelta: (t) => seen.push(['text', t]),
  reasoningDelta: (t) => seen.push(['reasoning', t]),
  toolInputDelta: (t) => seen.push(['tool', t.content]),
  error: (e) => seen.push(['error', e.code || e.message]),
  messageEnd: () => seen.push(['end']),
  warning: () => {{}},
}});
const ev = (type, extra = {{}}) => c.handleSSE({{event: 'response_event',
  data: JSON.stringify({{type, ...extra}})}});
{events_js}
console.log(JSON.stringify({{seen, finalized: c.isFinalized}}));
""")


# --- multi-tab draft recovery ---------------------------------------------
# Two imports of the same module (query-suffixed) are two browser tabs:
# separate module state, one shared localStorage.

_DRAFT_HARNESS = """
const store = new Map();
const listeners = [];
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
globalThis.sessionStorage = globalThis.localStorage;
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' },
  addEventListener: (type, fn) => listeners.push([type, fn]) };
const events = [];
globalThis.document = { dispatchEvent: (e) => events.push(e) };
globalThis.CustomEvent = class { constructor(type, init) {
  this.type = type; this.detail = init?.detail; } };
const A = await import('./mainfiles/frontend/js/features/chat/draft_recovery.js?tab=a');
const B = await import('./mainfiles/frontend/js/features/chat/draft_recovery.js?tab=b');
A.initDraftRecovery('abhi'); B.initDraftRecovery('abhi');
const stored = () => {
  const key = [...store.keys()].find((k) => k.includes('chat-drafts')
    && !k.endsWith(':preference'));
  return JSON.parse(store.get(key));
};
"""


def test_other_tab_draft_survives_stale_tab_snapshot():
    """Tab B opened before tab A typed a draft for chat 1; B typing in
    chat 2 saved its whole in-memory list and erased A's draft."""
    out = _node(_DRAFT_HARNESS + """
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'draft from A']]);
B.saveRecoverableDrafts([['bbbbbbbbbbbb', 'draft from B']]);
console.log(JSON.stringify(stored().drafts));
""")
    assert ["aaaaaaaaaaaa", "draft from A"] in out, out
    assert ["bbbbbbbbbbbb", "draft from B"] in out, out


def test_stale_tab_does_not_overwrite_newer_same_chat_draft():
    """Both tabs hold chat 1; A edits it, then B snapshots (its copy is
    unchanged) because B typed in another chat. B's stale copy must
    not revert A's newer words."""
    out = _node(_DRAFT_HARNESS + """
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'version one']]);
const C = await import('./mainfiles/frontend/js/features/chat/draft_recovery.js?tab=c');
C.initDraftRecovery('abhi');
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'version two from A']]);
C.saveRecoverableDrafts([['aaaaaaaaaaaa', 'version one'],
  ['bbbbbbbbbbbb', 'other chat']]);
console.log(JSON.stringify(stored().drafts));
""")
    assert ["aaaaaaaaaaaa", "version two from A"] in out, out
    assert ["bbbbbbbbbbbb", "other chat"] in out, out


def test_same_chat_conflict_keeps_both_tabs_words():
    """Both tabs edit the same chat draft between snapshots: neither
    tab's words are silently lost."""
    out = _node(_DRAFT_HARNESS + """
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'base']]);
const C = await import('./mainfiles/frontend/js/features/chat/draft_recovery.js?tab=c');
C.initDraftRecovery('abhi');
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'words from A']]);
C.saveRecoverableDrafts([['aaaaaaaaaaaa', 'words from C']]);
console.log(JSON.stringify(stored().drafts));
""")
    text = {d[0]: d[1] for d in out}["aaaaaaaaaaaa"]
    assert "words from A" in text and "words from C" in text, out


def test_deleted_draft_is_not_resurrected_by_stale_tab():
    """A sends/clears chat 1's draft; stale tab B snapshots its old
    copy unchanged — the sent words must not come back as a draft."""
    out = _node(_DRAFT_HARNESS + """
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'sent words']]);
const C = await import('./mainfiles/frontend/js/features/chat/draft_recovery.js?tab=c');
C.initDraftRecovery('abhi');
A.saveRecoverableDrafts([]);
C.saveRecoverableDrafts([['aaaaaaaaaaaa', 'sent words'],
  ['bbbbbbbbbbbb', 'keep me']]);
console.log(JSON.stringify(stored().drafts));
""")
    assert ["aaaaaaaaaaaa", "sent words"] not in out, out
    assert ["bbbbbbbbbbbb", "keep me"] in out, out


def test_workspace_drafts_for_different_chats_do_not_clobber():
    """Two browser tabs both have workspace chat-workspace-1 open on
    different chats; the second save erased the first tab's drafts."""
    out = _node(_DRAFT_HARNESS + """
A.saveRecoverableDrafts([['aaaaaaaaaaaa', 'ws draft A']],
  { tabId: 'chat-workspace-1', chatId: 'aaaaaaaaaaaa' });
B.saveRecoverableDrafts([['bbbbbbbbbbbb', 'ws draft B']],
  { tabId: 'chat-workspace-1', chatId: 'bbbbbbbbbbbb' });
console.log(JSON.stringify({
  a: A.readWorkspaceDrafts('chat-workspace-1', 'aaaaaaaaaaaa'),
  b: B.readWorkspaceDrafts('chat-workspace-1', 'bbbbbbbbbbbb'),
}));
""")
    assert out["a"] and out["a"][0][1] == "ws draft A", out
    assert out["b"] and out["b"][0][1] == "ws draft B", out


def test_pending_submitted_draft_of_other_tab_is_kept():
    """Two tabs send in the same chat; the second pending save deleted
    the first tab's held prompt (its only copy until success)."""
    out = _node(_DRAFT_HARNESS + """
A.savePendingSubmittedDraft('aaaaaaaaaaaa', 'pending-a1', 'prompt A', {}, 'main');
B.savePendingSubmittedDraft('aaaaaaaaaaaa', 'pending-b1', 'prompt B', {}, 'main');
console.log(JSON.stringify(stored().pending.map((p) => p[2])));
""")
    assert "prompt A" in out and "prompt B" in out, out


def test_draft_storage_event_refreshes_other_tab():
    """A draft typed in another browser tab reaches this tab without a
    reload (storage event -> drafts-restored), and init does not
    rewrite (clobber) the shared snapshot."""
    src = _read(DRAFT)
    assert "addEventListener('storage'" in src
    assert "FIX6-CHAT" in src
    chat = _read(CHAT)
    # The restored handler must replace stale entries, keeping files.
    assert "files: composerDrafts.get(id)?.files || []" in chat


# --- streaming / response controller ---------------------------------------

def test_interleaved_reasoning_and_text_keep_arrival_order():
    """Buffered reasoning was overtaken by the first text token's
    immediate emit, and flush emitted text before reasoning whatever
    the arrival order — Thinking/Writing showed out of order."""
    out = _rc("""
ev('message_start', {sequence: 1});
ev('reasoning_start', {sequence: 2});
ev('reasoning_delta', {sequence: 3, content: 'think1 '});
ev('reasoning_delta', {sequence: 4, content: 'think2'});
ev('text_start', {sequence: 5});
ev('text_delta', {sequence: 6, content: 'answer'});
ev('text_end', {sequence: 7});
ev('reasoning_end', {sequence: 8});
ev('message_end', {sequence: 9});
""")
    kinds = [k for k, *_ in out["seen"]]
    assert kinds.index("reasoning") < kinds.index("text"), out
    reasoning = "".join(t for k, t in (x for x in out["seen"] if len(x) > 1) if k == "reasoning")
    assert reasoning == "think1 think2", out


def test_error_before_message_start_is_not_swallowed():
    """A provider error arriving before message_start was dropped, so
    the reply died later as a generic incomplete stream instead of
    showing the provider's plain reason."""
    out = _rc("""
ev('error', {sequence: 1, error: {message: 'model not downloaded'}});
""")
    assert ["error", "model not downloaded"] in out["seen"], out


def test_non_string_delta_never_enters_reply():
    """A buggy provider sending object/number delta content put
    '[object Object]' (or a crash) into the reply text."""
    out = _rc("""
ev('message_start', {sequence: 1});
ev('text_start', {sequence: 2});
ev('text_delta', {sequence: 3, content: {bad: true}});
ev('text_delta', {sequence: 4, content: 42});
ev('text_delta', {sequence: 5, content: 'real'});
ev('text_end', {sequence: 6});
ev('message_end', {sequence: 7});
""")
    text = "".join(t for k, t in (x for x in out["seen"] if len(x) > 1) if k == "text")
    assert text == "real", out


def test_flush_finalizes_and_late_events_are_ignored():
    """flush() on text_end marked the controller finalized mid-stream;
    and after a real flush (abort) late events still emitted."""
    out = _rc("""
ev('message_start', {sequence: 1});
ev('text_start', {sequence: 2});
ev('text_delta', {sequence: 3, content: 'one'});
ev('text_delta', {sequence: 4, content: ' two'});
ev('text_end', {sequence: 5});
seen.push(['midFinalized', c.isFinalized]);
c.flush();
ev('text_start', {sequence: 6});
ev('text_delta', {sequence: 7, content: 'late'});
""")
    assert ["midFinalized", False] in out["seen"], out
    assert out["finalized"] is True, out
    assert "late" not in "".join(t for k, t in (x for x in out["seen"] if len(x) > 1) if k == "text"), out


# --- IME / composer ---------------------------------------------------------

def test_ime_escape_and_candidate_enter_are_not_commands():
    chat = _read(CHAT)
    # Composer Escape must not stop a reply while cancelling an IME
    # composition; slash/trigger menus must honour keyCode 229 like
    # the composer does; format shortcuts must not rewrite the
    # textarea mid-composition.
    assert "e.key === 'Escape' && !e.isComposing && e.keyCode !== 229" in chat
    for rel in ("features/composer/slash.js", "features/composer/triggers.js"):
        assert "e.isComposing || e.keyCode === 229" in _read(rel), rel
    assert "event.isComposing || event.keyCode === 229" in _read(
        "features/composer/format_toolbar.js")


def test_voice_escape_ignores_ime_dialog_and_edit():
    """Global Escape killed the voice session even when it meant
    'cancel IME candidate', 'close this dialog' or 'cancel edit'."""
    src = _read(VOICE_JS)
    assert "!e.isComposing && e.keyCode !== 229" in src
    assert "closest?.('dialog, .msg-edit-textarea')" in src
    assert "e.repeat" in src  # held Ctrl+Shift+Space toggled repeatedly


def test_queued_upload_send_can_be_cancelled_with_escape():
    """Send while an upload runs queues for up to 3 minutes; Escape
    did nothing (not generating yet) and re-clicking Send was
    silently swallowed — the only escape was editing the draft."""
    chat = _read(CHAT)
    assert "sendAttempt++" in chat
    assert "Queued send cancelled" in chat


def test_spec_and_pure_open_do_not_run_mid_generation_or_drop_files():
    """/spec and pure 'open X tab' ran during a streaming reply
    (instant commands queue) and cleared the text while attachments
    stayed behind for the next message."""
    chat = _read(CHAT)
    # FIX8-CHAT: the temporary-chat guard mentions /spec first;
    # the routing block itself follows the P3-51 comment.
    spec_at = chat.index("/^\\/spec", chat.index("P3-51: a message starting"))
    spec_block = chat[spec_at:spec_at + 900]
    assert "getIsGenerating()" in spec_block
    # queueFollowUp gained an options arg; /spec queues without
    # clearing the composer (attachments/draft stay put).
    assert "queueFollowUp(text, { clearComposer: false })" in spec_block


def test_attachment_uploads_parallel_and_duplicates_skipped():
    """Ten attachments uploaded one round-trip at a time; picking the
    same file twice uploaded and sent it twice."""
    chat = _read(CHAT)
    assert "Promise.all(pending.map" in chat
    assert "already attached" in chat.lower()


def test_paste_threshold_is_clamped():
    """A paste-threshold setting of 0/negative turned every paste
    into a file attachment."""
    chat = _read(CHAT)
    assert "Math.max(500" in chat


# --- regenerate / edit -------------------------------------------------------

def test_regenerate_validates_before_removing_reply():
    """Regenerating an unsaved/interrupted reply removed it from the
    transcript, then runGeneration could refuse (image model gone,
    reply format unsupported) — the reply was simply gone."""
    chat = _read(CHAT)
    regen = chat[chat.index("function regenerate("):]
    regen = regen[:regen.index("function restoreAudioDraft")]
    assert regen.index("supportsComposerImages") < regen.index(
        "setMessages(messages.slice(0, -1))")


def test_edit_preserves_exact_text():
    """Saving an edit trimmed intentional leading/trailing whitespace
    (indented code) and treated an unchanged padded message as
    changed, branching it."""
    src = _read(MSG)
    assert "const text = ta.value;" in src
    assert "if (!text.trim())" in src


# --- markdown / speech text ---------------------------------------------------

def test_currency_is_not_maths_and_tilde_fence_is_code():
    """'$5 and $10' rendered as KaTeX maths; maths inside ~~~ fences
    was preprocessed as if it were prose."""
    out = _node("""
globalThis.marked = { parse: (s) => s };
globalThis.DOMPurify = { sanitize: (s) => s };
const md = await import('./mainfiles/frontend/js/shared/markdown.js');
console.log(JSON.stringify({
  currency: md.parseMarkdown('It costs $5 and $10 total.'),
  maths: md.parseMarkdown('Euler $e^{i\\\\pi}+1=0$ done.'),
  tilde: md.parseMarkdown('~~~\\n$x$ code\\n~~~'),
}));
""")
    assert "math-inline" not in out["currency"], out
    assert "math-inline" in out["maths"], out
    assert "math-inline" not in out["tilde"], out


def test_stream_paint_preserves_table_and_code_scroll():
    """Each streamed token replaced the growing table/code node, so a
    reader who had scrolled it sideways was yanked back to the start
    on every paint."""
    src = _read("shared/markdown.js")
    assert "scrollLeft" in src[src.index("export function updateStreamMarkdown"):
                               src.index("function describeScrollableCode")]


def test_clean_for_speech_unclosed_fence_html_and_markers():
    """An unclosed code fence (stopped/truncated reply) was read
    aloud in full, as were HTML tags, quote and list markers."""
    out = _node("""
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {} };
const v = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify({
  unclosed: v.cleanForSpeech('Here:\\n```python\\nprint(1)\\nsecret_code()'),
  html: v.cleanForSpeech('<p>Hello <b>world</b></p>'),
  markers: v.cleanForSpeech('> quoted line\\n- first item\\n1. numbered'),
}));
""")
    assert "secret" not in out["unclosed"], out
    assert "<" not in out["html"] and "Hello world" in out["html"], out
    assert ">" not in out["markers"] and "-" not in out["markers"], out


# --- voice --------------------------------------------------------------------

def test_voice_approval_second_tap_finishes_recording():
    """'Tap Answer by voice again when finished' discarded the
    recording and started listening again — voice approval could
    never finish from its own button. Dictating into a field while
    already recording also retargeted the words to the new field,
    and dictateOnce during transcription silently did nothing."""
    src = _read(VOICE)
    assert "dictCallback" in src[src.index("export function dictateOnce"):
                                src.index("export function dictateIntoFocused")]
    once = src[src.index("export function dictateOnce"):
               src.index("export function dictateIntoFocused")]
    assert "stopRecording(false)" in once
    assert "still transcribing" in once.lower()
    into = src[src.index("export function dictateIntoFocused"):
               src.index("function insertDictated")]
    assert into.index("dictState") < into.index("dictTarget =")


def test_barge_in_grace_restarts_each_reply():
    """speakingSince kept the first reply's start time, so the 700 ms
    grace was already expired while the next reply was still being
    fetched — tail audio/noise could barge in instantly."""
    src = _read(SESSION)
    assert "speakingSince = 0;" in src


def test_approval_announcement_never_says_undefined():
    src = _read(SESSION)
    assert "label || 'a request'" in src


# --- errors / mobile / local model ---------------------------------------------

def test_local_model_plain_instructions_survive_error_guidance():
    """Frontend guidance replaced Ollama's exact next step ('ollama
    pull …', 'start the Ollama app') with generic subscription /
    check-your-internet words, and showed the same text again under
    Details."""
    chat = _read(CHAT)
    assert "ollama pull" in chat or "not downloaded in Ollama" in chat
    assert "guidance !== streamErrorMessage" in chat


def test_mobile_keyboard_resizes_layout():
    html = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
    assert "interactive-widget=resizes-content" in html


def test_local_model_warm_latch_expires():
    """The warm-on-select latch never expired in a page session, but
    Ollama unloads after keep-alive — reselecting the same model
    after half an hour did not warm it again."""
    src = _read("features/models/models.js")
    assert "lastWarmedAt" in src
