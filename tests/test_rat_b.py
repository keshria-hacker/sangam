"""RAT-B: beginner journeys, fresh variants (RAS seam base).

Integrates the formerly blocked ral-b/rar-b beginner scope fresh
on the current tree (owner approved 2026-12-28). Reproduced
first on 557d3361d:
- Low-9 quote wrapping (,,value`` / ,value') copied from a
  European document/chat still refused or saved as part of the
  value on every beginner surface (login username, forgot/reset
  code, setup/provider key, gateway address, folder, one-time
  code, pair code), page mirrors included, whole-label forms too.
- Plain labels a beginner copies were not known labels:
  "screen name:" / "display name:" / "registered as" (login),
  "forgotten password code:" / "account reset code:" /
  "new password code:" (reset), "api secret:" /
  "paste your api key:" (key), "local address:" / "ai server:" /
  "backend url:" / "provider url:" / "server link:" (gateway),
  "project path:" / "documents folder:" / "my documents:" /
  "data folder:" (folder), "google authenticator code:" /
  "auth app code:" / "security pin:" / "temporary code:" /
  "enter the code:" (one-time), "pairing pin:" / "phone pin:" /
  "link code:" / "mobile code:" (pair).
- Draft cap: ten workspace scopes each holding ONE large draft
  blocked the newest typed draft entirely (only multi-entry
  kinds could evict) — the newest words were the ones lost.
- Settings search dead-ended on "eyesight", "color blind"
  (American spelling; "colour blind" worked), "hinglish",
  "male voice" / "female voice", "listen to replies", "talk".
- Change/delete password boxes carried a private Show/Hide +
  Caps Lock copy instead of the shared helper every other
  secret box uses (drift risk, same blind-typing class).
- The server username refusal never named the 3-64 length the
  page names, so a too-short name read as a charset problem.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse on the cleaned value, a relative folder name is never
widened, caps keep the newest valid draft (never none, never
the newest lost; a lone over-cap draft still refuses honestly),
no secret is stored in a draft or shown back.

Rejected with reasons: exotic bracket wrapping (math/CJK
ornamental brackets are not a beginner copy shape; low quotes
are); gateway/folder "go to <value>" bare verbs (arbitrary
sentence mining; labelled shapes cover the copy a beginner
makes); "line numbers" settings synonym to Wrap long code
lines (would promise a switch Sangam does not have).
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
LOW = [("„", "“"), ("‚", "‘")]


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
PREF_JS = _read("features/settings/preferences_section.js")


def test_username_and_reset_low_quotes_and_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for opener, closer in LOW:
        assert clean_username_paste(
            opener + "beginner" + closer) == "beginner"
        assert _clean_reset_code(opener + CODE + closer) == CODE
    assert clean_username_paste("„username: beginner“") == "beginner"
    assert _clean_reset_code("„reset code: " + CODE + "“") == CODE
    for shape in ("screen name: beginner",
                  "display name: beginner",
                  "registered as beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("forgotten password code: " + CODE,
                  "account reset code: " + CODE,
                  "new password code: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code(
        "forgotten password code: wrong") == "wrong"
    # Page mirrors: low quotes + labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("„", "screen", "display", "registered"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("\\u201e", "forgotten", "account"):
        assert marker in reset_clean, marker


def test_key_gateway_folder_low_quotes_and_labels():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for opener, closer in LOW:
        assert clean(opener + KEY + closer) == KEY
        assert gw(opener + ADDR + closer) == ADDR
        assert clean_folder_path_input(
            opener + "/home/me/docs" + closer) == "/home/me/docs"
    for shape in ("api secret: " + KEY,
                  "paste your api key: " + KEY,
                  "„api key: " + KEY + "“"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY

    for shape in ("local address: " + ADDR,
                  "local url: " + ADDR,
                  "ai server: " + ADDR,
                  "ai address: " + ADDR,
                  "backend url: " + ADDR,
                  "backend address: " + ADDR,
                  "provider url: " + ADDR,
                  "openai url: " + ADDR,
                  "server link: " + ADDR,
                  "„gateway: " + ADDR + "“"):
        assert gw(shape) == ADDR, shape
    # Refusal still runs on the cleaned value.
    try:
        gw("ai server: ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http://" in str(exc), exc
    else:
        raise AssertionError("ftp gateway label paste was accepted")
    try:
        gw("„ftp://api.example.com/v1“")
    except ValueError as exc:
        assert "http://" in str(exc), exc
    else:
        raise AssertionError("ftp low-quote paste was accepted")

    for shape in ("project path: /home/me/docs",
                  "documents folder: /home/me/docs",
                  "my documents: /home/me/docs",
                  "data folder: /home/me/docs",
                  "local folder: /home/me/docs",
                  "directory path: /home/me/docs",
                  "„folder: /home/me/docs“"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened.
    assert clean_folder_path_input("project path: docs") == \
        "project path: docs"
    # Low quotes unwrap like straight quotes; the relative
    # name itself is still relative (refusal runs on it).
    assert clean_folder_path_input("„docs“") == "docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in ("„", "project", r"documents\s+folder"):
        assert marker in page_clean, marker


def test_one_time_and_pair_low_quotes_and_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in LOW:
        assert clean_pasted_code(opener + "123456" + closer) == "123456"
        assert clean_pair_code(opener + "123456" + closer) == "123456"
    for shape in ("google authenticator code: 123456",
                  "auth app code: 123456",
                  "security pin: 123456",
                  "temporary code: 123456",
                  "enter the code: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("pairing pin: 123456",
                  "phone pin: 123456",
                  "link code: 123456",
                  "mobile code: 123456",
                  "connect phone code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    # Wrong codes still refuse as themselves, never cleaned away.
    assert clean_pasted_code("security pin: 123457") == "123457"
    assert clean_pair_code("pairing pin: 123457") == "123457"


def test_username_error_names_length_and_charset():
    from backend.schemas import AuthCredentialsIn
    from pydantic import ValidationError

    for bad in ("ab", "a" * 65, "has space"):
        try:
            AuthCredentialsIn(username=bad, password="x" * 12)
        except ValidationError as exc:
            message = str(exc)
            assert "3" in message and "64" in message, message
            assert "letters" in message, message
        else:
            raise AssertionError(f"{bad!r} was accepted")
    # Clean-before-cap: a 64-char name with its label still fits.
    name = "b" * 64
    ok = AuthCredentialsIn(
        username="screen name: " + name, password="x" * 12)
    assert ok.username == name


def test_settings_search_plain_words():
    script = """
import { searchSettings } from
  './mainfiles/frontend/js/shared/settings_schema.js';
const out = {};
for (const q of ['eyesight', 'color blind', 'hinglish',
    'male voice', 'female voice', 'listen to replies',
    'talk']) {
  out[q] = searchSettings(q).map((s) => s.key);
}
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert "fontSize" in result["eyesight"], result
    assert "colourVision" in result["color blind"], result
    assert any(k in result["hinglish"]
               for k in ("language", "replyLanguage")), result
    assert "voiceId" in result["male voice"], result
    assert "voiceId" in result["female voice"], result
    assert any(k in result["listen to replies"]
               for k in ("voiceId", "voiceAutoSpeak")), result
    assert result["talk"], result


def test_change_password_boxes_use_shared_show_hide():
    # Shared helper carries Show/Hide + Caps Lock; no private
    # copy stays behind to drift.
    assert "addPasswordShowHide" in PREF_JS
    assert "auth-pw-toggle" not in PREF_JS
    assert "Caps Lock is on" not in PREF_JS


def test_draft_cap_singleton_workspaces_keep_newest():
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
// Ten workspace scopes, ONE large draft each.
for (let i = 1; i <= 10; i += 1) {
  m.saveRecoverableDrafts([[null, 'ws draft ' + i + ' ' + big]],
    { tabId: 'chat-workspace-' + i, chatId: null });
}
// The newest typed draft must still save (oldest scope goes).
const draftSaved = m.saveRecoverableDrafts(
  [[null, 'newest typed draft ' + mid]]);
const drafts = m.readRecoverableDrafts();
const oldestKept = m.readWorkspaceDrafts(
  'chat-workspace-1', null).length;
const newestWsKept = m.readWorkspaceDrafts(
  'chat-workspace-10', null).length;
// Mirror: a newest workspace draft over a full snapshot.
const wsSaved = m.saveRecoverableDrafts(
  [[null, 'newest workspace draft ' + mid]],
  { tabId: 'chat-workspace-11', chatId: null });
const wsDrafts = m.readWorkspaceDrafts('chat-workspace-11', null);
console.log(JSON.stringify({ draftSaved,
  draft: drafts[0]?.[1] || null, oldestKept, newestWsKept,
  wsSaved, ws: wsDrafts[0]?.[1] || null }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["draftSaved"] is True, result
    assert result["draft"].startswith("newest typed draft"), result
    assert result["oldestKept"] == 0, result
    assert result["newestWsKept"] == 1, result
    assert result["wsSaved"] is True, result
    assert result["ws"].startswith("newest workspace draft"), result
