"""RAS-B: beginner journeys, fresh variants (RAR seam base).

Reproduced first on 4440ebd1a:
- Single-guillemet wrapping (‹value›) and an en/em-dash list
  bullet ("– value" / "— value") still refused or saved as
  part of the value on every beginner surface (login username,
  forgot/reset code, setup/provider key, gateway address,
  folder, one-time code, pair code), page mirrors included.
- Wrapped-plus-sentence pastes ('"value".', "'value',",
  "**value**.", "`value`,") and a spaced sentence mark
  ("value ." / "value ,") still broke the gateway, folder
  and code cleaners (username/reset/key already took them).
- Plain labels a beginner copies were not known labels:
  "email/username:" / "signed in as", "recovery:" / "reset:"
  / "forgot password code:", "openai api key:" (setup),
  "connect to" / "api server:" / "ollama url:" (gateway),
  "documents:" / "home folder:" (folder), "authenticator
  code:" / "confirmation code:" (one-time), "qr code:" /
  "pair phone:" (pair).
- Draft cap was per-kind: a snapshot full of large pending
  prompts silently refused the newest typed draft (and the
  mirror shapes for pending/interrupted) — the newest words
  were the ones lost, breaking never-lose-the-prompt.
- Settings search dead-ended on "chain of thought" /
  "thoughts" beside Show thinking (reasoning already worked).
- Caps Lock hint missing on the setup key box and the
  Settings provider/gateway key boxes (their own Show/Hide
  copies never grew it); keys are case-sensitive, so capitals
  typed silently and the save only said "not right".

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse, a relative folder name is never widened, caps keep
the newest valid draft (never none, never the newest lost),
no secret is stored in a draft or shown back, and the
thinking toggle stays a 44px coarse target that ellipsises
instead of overflowing at 390px.

Rejected with reasons: "_value_" single-underscore wrapping
(a real username/key/code character — RAR judge kept it);
folder bare/spaced trailing "."/"," (legal folder-name
characters — only wrapped-plus-sentence comes off); folder
"in /path" / "at /path" (sentence mining; labelled shapes
cover the copy a beginner makes); gateway "use <addr>" bare
verb (arbitrary sentence; "connect to" is the known label).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"
KEY = "sk-" + "a1b2c3d4e5f6g7h8"
CODE = "AbC-123_xYz"
ADDR = "http://localhost:8080/v1"


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETUP_JS = _read("features/setup/setup.js")
SECTIONS_JS = _read("features/settings/sections.js")
STYLE_CSS = (_ROOT / "mainfiles/frontend/css/style.css") \
    .read_text(encoding="utf-8")


def _fresh_wrapped(value: str) -> list[str]:
    return ["‹" + value + "›", "– " + value, "— " + value]


def _sentence_wrapped(value: str) -> list[str]:
    return ['"' + value + '".', "'" + value + "',",
            "**" + value + "**.", "`" + value + "`,"]


def test_username_and_reset_fresh_wrapping_and_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for shape in _fresh_wrapped("beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    for shape in ("email/username: beginner",
                  "username/email: beginner",
                  "email or username: beginner",
                  "signed in as beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste("‹username: beginner›") == "beginner"
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    # Single underscore is a real username character (RAR).
    assert clean_username_paste("_beginner_") == "_beginner_"

    for shape in _fresh_wrapped(CODE):
        assert _clean_reset_code(shape) == CODE, shape
    for shape in ("recovery: " + CODE, "reset: " + CODE,
                  "forgot password code: " + CODE,
                  "reset password code: " + CODE,
                  "recovery token: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("recovery: wrong") == "wrong"
    # Page mirrors: guillemet/dash-bullet/label shapes.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("‹", "–", "email", "sign(?:"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("‹", "–", "forgot", "recovery"):
        assert marker in reset_clean, marker


def test_setup_key_gateway_folder_fresh_wrapping_and_labels():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for shape in _fresh_wrapped(KEY):
        assert clean(shape) == KEY, shape
    for shape in ("openai api key: " + KEY,
                  "anthropic api key is " + KEY):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY

    for shape in _fresh_wrapped(ADDR) + _sentence_wrapped(ADDR):
        assert gw(shape) == ADDR, shape
    for shape in ("connect to " + ADDR, "api server: " + ADDR,
                  "model server: " + ADDR,
                  "local server: " + ADDR,
                  "ollama address: " + ADDR,
                  "ollama url: " + ADDR,
                  ADDR + " .", ADDR + " ,"):
        assert gw(shape) == ADDR, shape
    assert gw("‹gateway: " + ADDR + "›") == ADDR
    assert gw("– connect to " + ADDR) == ADDR
    try:
        gw("connect to ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http://" in str(exc), exc
    else:
        raise AssertionError("ftp gateway label paste was accepted")

    for shape in _fresh_wrapped("/home/me/docs") \
            + _sentence_wrapped("/home/me/docs"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    for shape in ("documents: /home/me/docs",
                  "home folder: /home/me/docs",
                  "docs folder: /home/me/docs",
                  "my docs: /home/me/docs"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    assert clean_folder_path_input(
        "‹folder: /home/me/docs›") == "/home/me/docs"
    assert clean_folder_path_input(
        "— documents: /home/me/docs") == "/home/me/docs"
    # A relative name is never widened; bare trailing marks stay.
    assert clean_folder_path_input("documents: docs") == \
        "documents: docs"
    assert clean_folder_path_input("‹docs›") == "‹docs›"
    assert clean_folder_path_input("/home/me/docs .") == \
        "/home/me/docs ."
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in ("‹", "–", "documents"):
        assert marker in page_clean, marker


def test_one_time_and_pair_code_fresh_wrapping_and_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for shape in _fresh_wrapped("123456") \
            + _sentence_wrapped("123456"):
        assert clean_pasted_code(shape) == "123456", shape
        assert clean_pair_code(shape) == "123456", shape
    for shape in ("authenticator code: 123456",
                  "confirmation code: 123456",
                  "verify code: 123456",
                  "app code: 123456",
                  "6 digit code: 123456",
                  "123456 .", "123456 ,"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("qr code: 123456", "scan code: 123456",
                  "pair phone: 123456",
                  "phone pairing code: 123456",
                  "123456 .", "123456 ,"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("‹code: 123456›") == "123456"
    assert clean_pasted_code(
        "authenticator code: 123457") == "123457"
    assert clean_pair_code("qr code: 123457") == "123457"


def test_settings_search_thinking_plain_words():
    script = """
import { searchSettings } from
  './mainfiles/frontend/js/shared/settings_schema.js';
const out = {};
for (const q of ['chain of thought', 'thoughts',
    'hide thoughts', 'reasoning']) {
  out[q] = searchSettings(q).map((s) => s.key);
}
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    for query, keys in result.items():
        assert "showThinking" in keys, (query, keys)


def test_thinking_toggle_desktop_and_390px():
    # Desktop: quiet inline toggle; coarse/390px: 44px target,
    # current step ellipsises (min-width:0) instead of pushing
    # the row wider than the phone.
    assert ".msg-thinking summary.msg-phase-status{max-width:100%;}" \
        in STYLE_CSS
    assert ".thinking-current{" in STYLE_CSS
    assert "min-width:0;}" in STYLE_CSS.split(
        ".thinking-current{")[1].split("}")[0] + "}"
    assert any(
        ".msg-thinking summary.msg-phase-status{min-height:44px;}"
        in block for block in
        STYLE_CSS.split("@media (pointer:coarse){")[1:])


def test_caps_lock_hint_on_setup_and_key_boxes():
    # Setup + Settings provider/gateway key boxes use the shared
    # Show/Hide helper, which carries the Caps Lock hint; no
    # private copy without it stays behind.
    assert "addPasswordShowHide" in SETUP_JS
    assert "function addKeyShowHide" not in SETUP_JS
    assert "function addKeyShowHide" not in SECTIONS_JS
    assert SECTIONS_JS.count("addPasswordShowHide(") >= 4


def test_draft_cap_cross_kind_keeps_newest():
    script = """
globalThis.localStorage = {_:{}, getItem(k){return this._[k] ?? null},
  setItem(k,v){this._[k]=v}, removeItem(k){delete this._[k]}};
globalThis.sessionStorage = {getItem:()=>null, removeItem:()=>{}};
globalThis.document = new EventTarget();
globalThis.window = globalThis;
globalThis.location = {hostname:'localhost', port:'8000',
  protocol:'http:', origin:'http://localhost:8000'};
const m = await import(
  './mainfiles/frontend/js/features/chat/draft_recovery.js');
m.initDraftRecovery('beginner');
const big = 'x'.repeat(99000);
const mid = 'y'.repeat(50000);
// Fill the snapshot with large pending prompts first.
for (let i = 0; i < 12; i += 1) {
  m.savePendingSubmittedDraft(null,
    'pending-' + String(i).padStart(4, '0'),
    'prompt ' + i + ' ' + big, {}, 'main');
}
// The newest typed draft must still save (oldest pending goes).
const draftSaved = m.saveRecoverableDrafts(
  [[null, 'newest typed draft ' + mid]]);
const drafts = m.readRecoverableDrafts();
// And a newest pending prompt must save over large drafts.
const manyDrafts = [];
for (let i = 0; i < 12; i += 1) {
  manyDrafts.push([String(i).padStart(12, 'a'),
    'draft ' + i + ' ' + big]);
}
m.saveRecoverableDrafts(manyDrafts);
const pendingSaved = m.savePendingSubmittedDraft(
  null, 'pending-newest', 'newest pending prompt ' + mid, {}, 'main');
const pending = m.readPendingSubmittedDraft(
  null, 'pending-newest');
// And a newest interrupted reply over a full snapshot.
const interruptedSaved = m.saveInterruptedReply(null, {
  prompt: 'newest interrupted prompt', partial: 'part' + mid,
  modelId: 'm', baseLength: 0, tabId: 'main',
  recovery: { content: 'newest interrupted prompt' }});
const interrupted = m.readInterruptedReply(null, 'main');
console.log(JSON.stringify({ draftSaved,
  draft: drafts[0]?.[1] || null, pendingSaved,
  pending: pending?.text || null, interruptedSaved,
  interrupted: interrupted?.prompt || null }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["draftSaved"] is True, result
    assert result["draft"].startswith("newest typed draft"), result
    assert result["pendingSaved"] is True, result
    assert result["pending"].startswith("newest pending prompt"), result
    assert result["interruptedSaved"] is True, result
    assert result["interrupted"] == \
        "newest interrupted prompt", result
