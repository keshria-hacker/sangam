"""FIX10-CHAT (fix-and-perfect round 10): chat / voice / Jarvis defects.

No new features. Hunted: instant-command grammar (huge stated times,
filler-only notes, task-less reminders, bracketed arithmetic, undo
politeness), speech cleaning eating maths comparisons, a malformed
frame after message_end, fresh-chat draft loss across New chat /
Temporary, tool-selection past-tense stemming, duplicate your-words,
Ollama context sizing for image turns, chunked-TTS failure floor,
undo datetime offsets, telling-pref junk keys, voice sensitive verbs
and spoken decisions.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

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


# --- instant commands -----------------------------------------------------

def test_instant_huge_stated_time_never_saves_no_time_reminder():
    from backend.instant_commands import parse_instant_command as parse

    # >4-digit amounts slipped past every time pattern and saved a
    # no-time reminder that would never announce.
    for text in ("remind me to call mom in 10000 days",
                 "remind me to call mom in 100000 minutes",
                 "remind me in 10000 days to call mom",
                 "remind me to call mom tomorrow in 10000 days"):
        assert parse(text) is None, text
    # Ordinary stated times still parse.
    plan = parse("remind me to call mom in 2 hours")
    assert plan["due"] == {"kind": "in_minutes", "minutes": 120}


def test_instant_filler_only_note_and_taskless_reminder():
    from backend.instant_commands import parse_instant_command as parse

    for text in ("note that", "note down", "note saying", "note about",
                 "make a note of", "remind me tomorrow", "remind me today"):
        assert parse(text) is None, text
    # Verbatim colon text and real notes/reminders still work.
    assert parse("note: that")["text"] == "that"
    assert parse("note down buy milk")["text"] == "buy milk"
    assert parse("remind me to call tomorrow")["title"] == "call"


def test_instant_bracketed_arithmetic_reaches_calculator():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("calculate (2+3)*4")["expression"] == "(2+3)*4"
    assert parse("what is -(2 + 3)")["command"] == "calculate"
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify([m.isInstantCandidate('calculate (2+3)*4'),
  m.isInstantCandidate('what is -(2+3)')]));
""")
    assert out == [True, True], out
    # 'undo please' must hit the frontend undo intercept, not the
    # backend's honest-nothing answer while a note stays saved.
    js = _read("features/chat/instant_commands.js")
    # FIX26-E2E: undo-last forms added FIX23; pin updated.
    assert "undo( that| it| last| the last one| last action)?" in js
    assert "instantIntentKeys.size >= 64" in js  # bounded session map


# --- speech cleaning --------------------------------------------------------

def test_speech_clean_keeps_maths_comparisons():
    from backend.voice.service import _clean_for_tts

    assert _clean_for_tts("5 < 6 and 7 > 4") == "5 < 6 and 7 > 4"
    assert _clean_for_tts("<b>bold</b> text") == "bold text"
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify([m.cleanForSpeech('5 < 6 and 7 > 4'),
  m.cleanForSpeech('<b>bold</b> text')]));
""")
    assert out == ["5 < 6 and 7 > 4", "bold text"], out


def test_chunked_tts_plain_failure_floor():
    from backend.voice import service

    class Engine:
        name = "fake"

        def __init__(self, replies):
            self.replies = list(replies)

        def synthesize(self, _text, _voice_id=None):
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

    long_text = "First sentence here. Second sentence follows it."
    # Mixed format on a later chunk, empty audio, and a raw engine
    # exception are all plain VoiceErrors (synthesize() parity).
    for replies in ([(b"RIFF....", "audio/wav"), (b"ID3", "audio/mpeg")],
                    [(b"", "audio/wav")],
                    [RuntimeError("engine died")]):
        engine = Engine(replies)
        with patch.object(service, "_tts", return_value=engine), \
                pytest.raises(service.VoiceError):
            service.synthesize_chunked(long_text, max_chars=25)


# --- streaming / Thinking ---------------------------------------------------

def test_malformed_frame_after_message_end_keeps_complete_reply():
    out = _node(STUBS + """
const rc = await import(
  './mainfiles/frontend/js/features/chat/response_controller.js');
const ev = [];
const c = rc.createResponseController({
  textDelta: (t) => ev.push(['text', t]),
  messageEnd: () => ev.push(['end']),
  error: (e) => ev.push(['error', e.message]),
  warning: (w) => ev.push(['warn', w]),
});
const send = (type, extra = {}) => c.handleSSE({ event: 'response_event',
  data: JSON.stringify({ type, ...extra }) });
send('message_start', { sequence: 0, message_id: 'm1' });
send('text_start', { sequence: 1 });
send('text_delta', { sequence: 2, content: 'hello' });
send('text_end', { sequence: 3 });
send('message_end', { sequence: 4 });
c.handleSSE({ event: 'response_event', data: '{not json' });
console.log(JSON.stringify({ ev, terminal: c.terminal }));
""")
    assert ["end"] in out["ev"], out
    assert not [e for e in out["ev"] if e[0] == "error"], out
    assert out["terminal"] is True, out


# --- composer draft / temporary ----------------------------------------------

def test_fresh_chat_draft_survives_new_chat_and_temporary():
    js = _read("features/chat/chat.js")
    block = js[js.index("async function startNewChat("):]
    block = block[:block.index("Initialize chat event listeners")]
    # A fresh (unsaved) chat's draft/queue is remembered, and a
    # restoreDraft:false start keeps the stored draft instead of
    # discarding it; turning Temporary off brings it back.
    assert "rememberComposerDraft();" in block
    assert "discardComposerDraft(null)" not in block
    toggle = js[js.index("async function setTemporaryMode"):]
    toggle = toggle[:toggle.index("runTemporaryGeneration")]
    assert "restoreComposerDraft(null)" in toggle
    # The debounced snapshot must not overwrite the kept draft with
    # the cleared box.
    snap = js[js.index("function snapshotComposerDrafts"):]
    snap = snap[:snap.index("function recoverWorkspaceDrafts")]
    assert "if (currentText || !drafts.has(getActiveChatId()))" in snap


# --- agent tools / undo / telling ---------------------------------------------

def test_tool_selection_past_tense_doubled_letters():
    from backend.agent_runtime.tool_selection import _name_token_bonus

    assert _name_token_bonus("stopped the automation",
                             "stop_automation") >= 0.10 - 1e-9
    assert _name_token_bonus("cancelled the delegation",
                             "cancel_delegation") >= 0.10 - 1e-9
    assert _name_token_bonus("created a note", "create_note") >= 0.10 - 1e-9


def test_undo_parse_dt_converts_offset_to_utc():
    from datetime import datetime

    from backend.undo_journal import _parse_dt

    assert _parse_dt("2026-12-18T10:00:00+05:30") == datetime(
        2026, 12, 18, 4, 30)
    assert _parse_dt("2026-12-18T10:00:00") == datetime(2026, 12, 18, 10)


def test_telling_prefs_junk_source_keys_refuse_plainly():
    from backend.telling import _prefs_from_blob, validate_prefs

    with pytest.raises(ValueError, match="One of those telling choices is not available here"):
        validate_prefs({"sources": {1: True, "x": True}})
    # Corrupt stored prefs salvage instead of crashing the load.
    prefs = _prefs_from_blob({"telling": {"enabled": False,
                                          "sources": {1: True}}})
    assert prefs["enabled"] is False


# --- voice approval / dictation ------------------------------------------------

def test_voice_sensitive_egress_verbs_and_spoken_forms():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for name in ("transfer_funds", "share_document", "export_data",
                 "grant_access", "revokeAccess", "install_extension",
                 "uninstall_app", "restore_backup", "clear_history",
                 "upload_file", "invite_user"):
        assert is_sensitive_tool(name) is True, name
    for name in ("web_search", "create_note", "read_file",
                 "cancel_delegation"):
        assert is_sensitive_tool(name) is False, name
    assert parse_spoken_decision("approve it please") is True
    assert parse_spoken_decision("yes thanks") is True
    assert parse_spoken_decision("cancel that") is False
    assert parse_spoken_decision("yes but no") is None


def test_dictation_duplicate_heard_forms_refused():
    from backend.voice.dictation_cleanup import parse_custom_words

    with pytest.raises(ValueError, match="unique heard"):
        parse_custom_words('{"AI": "x", "ai": "y"}')
    with pytest.raises(ValueError, match="unique heard"):
        parse_custom_words('{" sang hum ": "Sangam", "sang hum": "Other"}')
    assert parse_custom_words('{"sang hum": "Sangam"}') == {
        "sang hum": "Sangam"}


# --- local model warm / context --------------------------------------------------

def test_ollama_num_ctx_counts_images_not_base64():
    from backend.providers.ollama import ollama_num_ctx

    # Image turns sized context from the caption alone before.
    images = [{"type": "image_url",
               "image_url": {"url": "data:image/png;base64,AAAA"}}] * 10
    tier = ollama_num_ctx("fix10vision:7b", [
        {"role": "user", "content": "hi", "content_parts": images}])
    assert tier >= 16384, tier
    # List content must not str() its base64 into a max-tier reload.
    big = "A" * 200_000
    tier = ollama_num_ctx("fix10list:7b", [
        {"role": "user", "content": [
            {"type": "text", "text": "hi"},
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{big}"}}]}])
    assert tier == 4096, tier
    # Plain text sizing is unchanged.
    assert ollama_num_ctx("fix10plain:7b", [
        {"role": "user", "content": "hi"}]) == 4096
