"""RAO-B: beginner journeys, fresh variants (RAN seam base).

Reproduced first on 4c31cbe0d:
- Paste shapes from a chat/note/phone keyboard still refused or
  saved wrapping as part of the value: a fullwidth colon label,
  an en/em dash label, a markdown heading, a checkbox line, an
  italic/underscore label, guillemet/CJK-bracket wrapping, a
  trailing ellipsis (or CJK full stop on an address), an emoji
  bullet, and for a folder "My folder is ..." / "folder path:".
- The pair-code box capped at 24 chars, so pasting
  "verification code: 123456" (25) silently dropped the last
  digit; the username box capped at 64, so a labelled paste of
  a long username truncated the name itself.
- Back from forgot-password then tapping Forgot again overwrote
  the corrected username typed on the forgot form.
- Draft recovery: a stored snapshot over the storage cap read
  back as ZERO drafts, and pending/workspace lists sliced
  before filtering, so invalid newest entries pushed valid
  older typed prompts out.
- Settings search dead-ended on "no money", "without
  internet", "change username" and "forgot username".

Invariants: cleaning only undoes the paste shape; wrong
keys/codes and non-http gateways still refuse, arbitrary
sentences are never mined, a relative folder name is never
widened, and caps keep the newest valid drafts, never none.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"
CHECK = "- [ ] "
KEY = "sk-" + "a1b2c3d4e5f6g7h8"
CODE = "AbC-123_xYz"


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
PAIR_JS = _read("features/auth/pair.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")
INDEX = (_ROOT / "mainfiles/frontend/index.html").read_text(
    encoding="utf-8")


def test_username_and_reset_fresh_paste():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for shape in ("Username：beginner", "username – beginner",
                  "username — beginner", "## beginner",
                  CHECK + "beginner", "👤 beginner",
                  "*Username:* beginner", "__Username:__ beginner",
                  "«beginner»", "【beginner】", "beginner…",
                  "__beginner__"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("Reset code：" + CODE, "reset code – " + CODE,
                  "## " + CODE, CHECK + CODE, "🔑 " + CODE,
                  "*Reset code:* " + CODE, "«" + CODE + "»",
                  "【" + CODE + "】", CODE + "…", "__" + CODE + "__"):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("Reset code：wrong") == "wrong"
    for marker in ("：", "–", "—", "«", "【", "…"):
        assert marker in AUTH_JS, marker


def test_setup_key_gateway_folder_fresh_paste():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for shape in ("API key：" + KEY, "api key – " + KEY,
                  "## " + KEY, CHECK + KEY, "🔑 " + KEY,
                  "*API key:* " + KEY, "«" + KEY + "»",
                  "【" + KEY + "】", KEY + "…"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY

    addr = "http://localhost:8080/v1"
    for shape in ("Base URL：" + addr, "base url – " + addr,
                  "## " + addr, CHECK + addr, "🔗 " + addr,
                  "*Base URL:* " + addr, "«" + addr + "»",
                  "【" + addr + "】", addr + "…", addr + "。"):
        assert gw(shape) == addr, shape
    try:
        gw("Base URL：ftp://api.example.com/v1")
    except ValueError:
        pass
    else:
        raise AssertionError("ftp gateway label paste was accepted")

    for shape in ("Folder：/home/me/docs",
                  "folder – /home/me/docs", "## /home/me/docs",
                  CHECK + "/home/me/docs", "📁 /home/me/docs",
                  "*Folder:* /home/me/docs", "«/home/me/docs»",
                  "【/home/me/docs】",
                  "My folder is /home/me/docs",
                  "folder path: /home/me/docs",
                  "__/home/me/docs__"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    assert clean_folder_path_input(CHECK + "docs") == CHECK + "docs"
    assert clean_folder_path_input("📁 docs") == "📁 docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in ("：", "–", "«", "【"):
        assert marker in page_clean, marker


def test_one_time_and_pair_code_fresh_paste():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for fn in (clean_pasted_code, clean_pair_code):
        for shape in ("code – 123456", "code — 123456",
                      "## 123456", CHECK + "123456",
                      "🔢 123456", "*Code:* 123456",
                      "__123456__", "«123456»", "【123456】",
                      "123456…"):
            assert fn(shape) == "123456", (fn.__name__, shape)
        assert fn("code – 123457") == "123457"


def test_labelled_paste_not_truncated_by_input_caps():
    pair_cap = int(re.search(
        r'id="pairCode"[^>]*maxlength="(\d+)"', PAIR_JS).group(1))
    assert pair_cap >= len("Your pairing code is 123456"), pair_cap
    user_cap = int(re.search(
        r'id="authUsername"[^>]*maxlength="(\d+)"', INDEX).group(1))
    assert user_cap >= 64 + len("Username: "), user_cap


def test_forgot_back_keeps_typed_username():
    handler = AUTH_JS.split("authForgotBtn?.addEventListener")[1] \
        .split("authForgotBack")[0]
    assert "authForgotUsername.value.trim()" in handler


def test_settings_search_fresh_beginner_words():
    for terms in ("no money", "without internet",
                  "change username", "forgot username"):
        assert terms in SETTINGS_PAGE, terms


def test_draft_caps_keep_newest_valid():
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
m.saveRecoverableDrafts([[null, 'seed']]);
const key = Object.keys(localStorage._).find(
  k => k.includes('chat-drafts') && !k.includes('preference'));
const big = 'x'.repeat(40000);
const drafts = Array.from({length:32}, (_,i) =>
  [i.toString(16).padStart(12,'a'), big + i]);
localStorage.setItem(key, JSON.stringify({version:1, drafts}));
const overCap = m.readRecoverableDrafts();
const pending = [[null, 'pending-1', 'keep me', {}, 'main'],
  ...Array.from({length:64}, () => ['bad'])];
localStorage.setItem(key, JSON.stringify(
  {version:1, drafts:[], pending}));
const keptPending = m.readPendingSubmittedDraft(null);
const workspaces = [['chat-workspace-1', null,
    [['a'.repeat(12), 'workspace words']]],
  ...Array.from({length:64}, () => ['bad'])];
localStorage.setItem(key, JSON.stringify(
  {version:1, drafts:[], workspaces}));
const keptWs = m.readWorkspaceDrafts('chat-workspace-1', null);
console.log(JSON.stringify({
  overCap: overCap.length,
  overCapLast: overCap.at(-1)?.[1]?.slice(-2),
  pending: keptPending?.text || null,
  ws: keptWs[0]?.[1] || null}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["overCap"] > 0, result
    assert result["overCapLast"] == "31", result
    assert result["pending"] == "keep me", result
    assert result["ws"] == "workspace words", result
