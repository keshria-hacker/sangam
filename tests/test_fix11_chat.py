"""FIX11-CHAT (fix-and-perfect round 11): chat / voice / Jarvis defects.

No new features. Hunted: instant stated times in spelled-out /
month-first / recurring / compound forms, candidate-vs-backend
grammar parity (incl. the Temporary block), voice sensitive verbs
and spoken decisions, dictation abbreviations, speech-cleaning
underscores/URLs/headings, tool-selection irregular verbs, tiny
local-model intent verb forms, night-pref junk keys, cross-tab
draft opt-out, stale dictation target, temporary-chat attachments
silently dropped, and named SSE notices landing in reply text.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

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

def test_instant_stated_times_never_save_no_time_or_wrong_time():
    from backend.instant_commands import parse_instant_command as parse

    # Month-first, recurring, incomplete and compound stated
    # times saved a no-time reminder (never announces) or fired
    # at a time buried in the title. (FIX22-E2E: spelled-out
    # times are now honoured exactly — see test_fix22_e2e.py —
    # so they left this refusal list.)
    for text in (
            # P51B87-B: "at 5 in the evening tomorrow" is
            # honoured exactly now (tomorrow 17:00).
            "remind me to call mom on Dec 12",
            "remind me to call mom on December 12th",
            "remind me to take medicine each day",
            "remind me to take medicine every 2 days",
            "remind me to take medicine twice a day",
            "remind me to call mom in 2",
            "remind me to call mom next day",
            "remind me to call mom the day after tomorrow",
            "remind me to submit by 5 pm tomorrow",
            "remind me to call mom this evening at 5 pm"):
        assert parse(text) is None, text
    # Ordinary forms still parse with their stated time.
    plan = parse("remind me to call mom tomorrow at 5 pm")
    assert plan["due"] == {"kind": "day_at", "day": "tomorrow",
                           "hour": 17, "minute": 0}
    assert parse("remind me to call mom")["due"] == {"kind": "none"}


def test_instant_note_filler_that_is_not_saved():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("note down that buy milk")["text"] == "buy milk"
    assert parse("take a note of that buy milk")["text"] == "buy milk"
    assert parse("make a note saying that buy milk")["text"] == "buy milk"
    # Verbatim colon text and demonstrative "that" survive.
    assert parse("note: that")["text"] == "that"
    assert parse("note about that cat")["text"] == "that cat"


def test_instant_candidate_matches_backend_grammar():
    # Backend accepted these; the frontend candidate check never
    # sent them, so they fell to the model (or nothing offline).
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
const s = await import('./mainfiles/frontend/js/features/chat/surface_actions.js');
console.log(JSON.stringify([
  m.isInstantCandidate('time is it'), m.isInstantCandidate('today is it'),
  m.isInstantCandidate('the date is it'), m.isInstantCandidate('today please'),
  m.isInstantCandidate('please sangam undo'),
  m.isInstantCandidate('please sangam, note: buy milk'),
  Boolean(s.parseOpenIntent('please sangam open settings')),
  m.isInstantCandidate('explain gravity')]));
""")
    assert out == [True, True, True, True, True, True, True, False], out
    from backend.capability_manifest import parse_open_intent

    assert parse_open_intent("please sangam open settings")["pure"]
    # The Temporary block must recognise the same prefix, or the
    # newly-candidate note would save outside a temporary chat.
    js = _read("features/chat/chat.js")
    block = js[js.index("temporaryMode && text && !files.length"):]
    assert "(?:please\\s+)?(?:hey\\s+)?(?:sangam[,!\\s]+)?" in block[:600]


# --- voice approval / dictation / speech -----------------------------------

def test_voice_sensitive_verbs_and_spoken_forms():
    from backend.voice.session import is_sensitive_tool, parse_spoken_decision

    for name in ("disable_automation", "deactivate_account", "drop_table",
                 "truncate_table", "overwrite_file", "deploy_app",
                 "merge_branch", "commit_changes", "reset_settings",
                 "kill_process", "terminate_session", "shutdown_computer",
                 "email_user", "message_user", "notify_user"):
        assert is_sensitive_tool(name) is True, name
    for name in ("web_search", "create_note", "read_file", "write_file",
                 "cancel_delegation"):
        assert is_sensitive_tool(name) is False, name
    for text in ("yes thank you", "do it please", "ok thanks",
                 "confirm it", "sure please"):
        assert parse_spoken_decision(text) is True, text
    for text in ("no thank you", "deny it please", "cancel it please",
                 "don't approve", "do not approve"):
        assert parse_spoken_decision(text) is False, text
    assert parse_spoken_decision("yes but no") is None


def test_dictation_abbreviation_is_not_pronoun_i():
    from backend.voice.dictation_cleanup import clean_dictation

    assert clean_dictation("hello i.e. this is fine")["text"] == \
        "Hello i.e. this is fine"
    assert clean_dictation("i am here. i said so")["text"] == \
        "I am here. I said so"


def test_speech_clean_underscores_urls_and_headings():
    from backend.voice.service import _clean_for_tts

    cases = [
        ("a_b_c", "a b c"),
        ("see https://example.com/path. Next", "see link. Next"),
        ("visit www.example.com. Next", "visit link. Next"),
        ("##Title here", "Title here"),
        ("> quoted\n>> nested", "quoted nested"),
    ]
    for raw, expected in cases:
        assert _clean_for_tts(raw) == expected, raw
    out = _node(STUBS + """
const m = await import('./mainfiles/frontend/js/features/voice/controller.js');
console.log(JSON.stringify(['a_b_c', 'see https://example.com/path. Next',
  'visit www.example.com. Next', '##Title here', '> quoted\\n>> nested']
  .map((t) => m.cleanForSpeech(t))));
""")
    assert out == [expected for _raw, expected in cases], out


def test_dictation_cancel_clears_stale_target():
    js = _read("features/voice/controller.js")
    stop = js[js.index("export function stopRecording"):]
    stop = stop[:stop.index("async function sendForTranscription")]
    # Discarding (cancel button) left dictTarget set, so the next
    # plain mic dictation landed in the old field, not the composer.
    assert stop.count("dictTarget = null") >= 2, stop
    err = js[js.index("recorder.onerror"):]
    assert "dictTarget = null" in err[:700]


# --- agent tools / local model / night ---------------------------------------

def test_tool_selection_irregular_and_ied_verbs():
    from backend.agent_runtime.tool_selection import _name_token_bonus

    for query, name in (("copied the file", "copy_file"),
                        ("sent an email", "send_email"),
                        ("wrote a note", "write_note"),
                        ("made a note", "make_note"),
                        ("built the app", "build_app"),
                        ("ran the workflow", "run_workflow"),
                        ("using the calculator", "use_calculator"),
                        ("used the calculator", "use_calculator"),
                        ("studies the data", "study_data")):
        assert _name_token_bonus(query, name) >= 0.10 - 1e-9, (query, name)


def test_tiny_local_plain_chat_verb_forms_keep_tools():
    from backend.providers.ollama import tiny_local_plain_chat

    for prompt in ("booking a flight to Delhi", "reminding me at 5",
                   "scheduling a meeting", "searching the web",
                   "is it raining today", "who won the match"):
        assert tiny_local_plain_chat("qwen2.5:0.5b", prompt) is False, prompt
    assert tiny_local_plain_chat("qwen2.5:0.5b", "hi") is True
    assert tiny_local_plain_chat("qwen2.5:0.5b", "explain gravity") is True


def test_night_prefs_junk_keys_refuse_plainly():
    from backend.night import _prefs_from_blob, validate_prefs

    with pytest.raises(ValueError, match="not recognised"):
        validate_prefs({1: True, "x": True})
    # Corrupt stored caps still fail closed instead of crashing.
    prefs = _prefs_from_blob({"night": {1: True, "x": True}})
    assert prefs["enabled"] is False
    assert prefs["max_budget_usd_per_night"] == 0.0


# --- draft / temporary / streaming --------------------------------------------

def test_draft_opt_out_in_another_tab_stops_this_tab_saving():
    out = _node("""
const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;
let storageHandler = null;
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' },
  addEventListener: (name, fn) => { if (name === 'storage') storageHandler = fn; } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({}), getElementById: () => null,
  querySelector: () => null };
const m = await import('./mainfiles/frontend/js/features/chat/draft_recovery.js');
m.initDraftRecovery('abhishek');
const before = m.getDraftRecoveryPreference().enabled;
const savedBefore = m.saveRecoverableDrafts([[null, 'hello draft']]);
// Another tab opts out: preference flips and the snapshot is removed.
const prefKey = [...store.keys()].find((k) => k.endsWith(':preference'));
const snapKey = [...store.keys()].find((k) => !k.endsWith(':preference'));
storageHandler({ key: prefKey, newValue: 'disabled' });
storageHandler({ key: snapKey, newValue: null });
const savedAfter = m.saveRecoverableDrafts([[null, 'must not persist']]);
console.log(JSON.stringify({ before, savedBefore, savedAfter,
  enabledAfter: m.getDraftRecoveryPreference().enabled,
  snapshotKeys: [...store.keys()].filter((k) => !k.endsWith(':preference')) }));
""")
    assert out["before"] is True and out["savedBefore"] is True, out
    # This tab must not resurrect recoverable text after opt-out.
    assert out["savedAfter"] is False, out
    assert out["enabledAfter"] is False, out


def test_temporary_chat_attachments_refused_not_dropped():
    import asyncio
    from types import SimpleNamespace

    from backend.api_routes.chat_stream_routes import (
        TemporaryChatIn,
        temporary_chat_stream,
    )
    from fastapi import HTTPException

    payload = TemporaryChatIn(model="mock::smoke-test", messages=[{
        "role": "user", "content": "what is in this image?",
        "parts": [{"type": "image",
                   "data": "data:image/png;base64,AAAA"}]}])
    with pytest.raises(HTTPException) as caught:
        asyncio.run(temporary_chat_stream(
            payload, request=None, db=None,
            current_user=SimpleNamespace(id="u1")))
    assert caught.value.status_code == 422
    assert "text-only" in caught.value.detail


def test_named_sse_notice_never_lands_in_reply_text():
    out = _node(STUBS + """
const rc = await import(
  './mainfiles/frontend/js/features/chat/response_controller.js');
const ev = [];
const c = rc.createResponseController({
  textDelta: (t) => ev.push(['text', t]),
  messageEnd: () => ev.push(['end']),
  error: (e) => ev.push(['error', e.message]),
});
c.handleSSE({ event: 'message', data: 'hello' });
c.handleSSE({ event: 'citation_grounding', data: '{"passed":false}' });
c.handleSSE({ event: 'output_validation', data: '{"valid":false}' });
c.handleSSE({ event: 'message', data: '[DONE]' });
console.log(JSON.stringify(ev));
""")
    assert out == [["text", "hello"], ["end"]], out
