"""RAQ-B: beginner journeys, fresh variants (RAP seam base).

Reproduced first on 89401ba96:
- Chat/note wrapping still refused or saved as part of the
  value on every beginner surface: strikethrough/spoiler/
  highlight wrapping, CJK corner brackets, smart single
  quotes, ▶/⇒/»/›/◦/▪ bullets, "(value)." / "[value],"
  sentence wrapping, and trailing ; : ? sentence marks.
- Plain labels a beginner copies were not known labels:
  "name:"/"account name:"/"login name:"/"userid:",
  "recovery code:"/"reset token:", "OpenAI key:"/
  "provider key:"/"auth token is", "server url:"/"link:"/
  "api base:"/"endpoint is", "workspace:"/"project
  folder:"/"folder location:", "verification:"/
  "security code:"/"totp:"/"2fa code:", and on the pair
  box "pair:"/"device code:"/"phone code:".
- The provider-key server cap (500 raw) defeated cleaning:
  a near-cap key pasted as "Authorization: Bearer …" was
  refused by the schema, in validation words, before the
  cleaner ran. Same for a gateway key field with no cap
  discipline on the cleaned value.
- Pending submitted drafts had no cap on save: a snapshot
  full of large pending prompts silently refused the
  newest save, keeping only the oldest (RAP-B fixed the
  same shape for interrupted replies).
- Settings search dead-ended on "locked out", "lost
  phone", "new laptop" and "sign out everywhere".
- Caps Lock hint existed only on sign-in; the Settings
  change/delete/2FA password boxes (shared helper +
  profile section) stayed silent while capitals typed.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences
still refuse, a relative folder name is never widened,
caps keep the newest valid draft, never none, and no
secret is stored in a draft or shown back.

Rejected with reasons: JSON {"value": …} / markdown-link
value mining (arbitrary containers — a known secret field
already extracts, an unknown "value" field must not);
folder trailing "."/";"/":"/"?" bare (legal folder-name
characters on Linux — only bracket+punct wrapping comes
off); key trailing ":" (can be part of a credential);
gateway trailing ":" (legal in a path); code sentence
"123456 (expires soon)" / "Your code: 123456. Do not
share." (mining a code out of a sentence — the anchored
label shapes already cover the copy a beginner makes);
username "beginner (username)" suffix label (ambiguous
with a real parenthesised note; prefix labels cover it).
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
SETTINGS_PAGE = _read("features/settings/settings_page.js")
TOGGLE_JS = _read("shared/password_toggle.js")
PROFILE_JS = _read("features/settings/preferences_section.js")


def _wrapped(value: str) -> list[str]:
    return ["~~" + value + "~~", "||" + value + "||",
            "==" + value + "==", "「" + value + "」",
            "『" + value + "』", "〈" + value + "〉",
            "‘" + value + "’", "▶ " + value, "⇒ " + value,
            "» " + value, "› " + value, "◦ " + value,
            "▪ " + value, "(" + value + ").",
            "[" + value + "],"]


def test_username_and_reset_fresh_wrapping_and_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for shape in _wrapped("beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    for shape in ("name: beginner", "account name: beginner",
                  "login name is beginner",
                  "sign-in name: beginner",
                  "userid: beginner", "user-id: beginner",
                  "profile name: beginner",
                  "full name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"

    for shape in _wrapped(CODE):
        assert _clean_reset_code(shape) == CODE, shape
    for shape in ("recovery code: " + CODE,
                  "reset token: " + CODE,
                  "token: " + CODE,
                  "one-time reset code: " + CODE,
                  CODE + "?", CODE + ";", CODE + ":"):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("recovery code: wrong") == "wrong"
    # Page mirrors: spoiler/CJK/bullet/label shapes.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("||", "「", "▶", "user-?id"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("||", "「", "▶", "recovery"):
        assert marker in reset_clean, marker


def test_setup_key_gateway_folder_fresh_wrapping_and_labels():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for shape in _wrapped(KEY):
        assert clean(shape) == KEY, shape
    for shape in ("OpenAI key: " + KEY, "Groq key: " + KEY,
                  "provider key: " + KEY,
                  "auth token is " + KEY, KEY + "?"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY

    for shape in _wrapped(ADDR):
        assert gw(shape) == ADDR, shape
    for shape in ("server url: " + ADDR, "link: " + ADDR,
                  "api link: " + ADDR, "api base: " + ADDR,
                  "base: " + ADDR,
                  "openai base url: " + ADDR,
                  "endpoint is " + ADDR,
                  "gateway is " + ADDR,
                  "address is " + ADDR, ADDR + "!"):
        assert gw(shape) == ADDR, shape
    try:
        gw("link: ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http://" in str(exc), exc
    else:
        raise AssertionError("ftp gateway label paste was accepted")

    for shape in _wrapped("/home/me/docs"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    for shape in ("workspace: /home/me/docs",
                  "project folder: /home/me/docs",
                  "chosen folder: /home/me/docs",
                  "folder location: /home/me/docs",
                  "location is /home/me/docs"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened by the new shapes.
    assert clean_folder_path_input("workspace: docs") == \
        "workspace: docs"
    assert clean_folder_path_input("~~docs~~") == "~~docs~~"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in ("||", "「", "▶", "workspace"):
        assert marker in page_clean, marker


def test_one_time_and_pair_code_fresh_wrapping_and_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for shape in _wrapped("123456"):
        assert clean_pasted_code(shape) == "123456", shape
        assert clean_pair_code(shape) == "123456", shape
    for shape in ("verification: 123456",
                  "auth code: 123456",
                  "security code: 123456",
                  "login code: 123456", "totp: 123456",
                  "2fa code: 123456", "mfa code: 123456",
                  "123456;", "123456:"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("pair: 123456", "pairing: 123456",
                  "device code: 123456",
                  "phone code: 123456",
                  "connect code: 123456",
                  "123456;", "123456:"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("security code: 123457") == "123457"
    assert clean_pair_code("phone code: 123457") == "123457"


def test_labelled_key_not_refused_by_server_caps():
    from backend.api_routes.gateway_routes import GatewayConfigIn
    from backend.schemas import ProviderKeyIn, ProviderKeyPatchIn

    long_key = "sk-" + "a" * 487
    assert len(long_key) == 490
    pasted = "Authorization: Bearer " + long_key
    assert ProviderKeyIn(api_key=pasted).api_key == long_key
    assert ProviderKeyPatchIn(api_key=pasted).api_key == long_key
    assert GatewayConfigIn(
        endpoint=ADDR, api_key=pasted).api_key == long_key
    # A genuinely over-long cleaned key still refuses, plainly,
    # and the refusal never echoes the secret back.
    try:
        ProviderKeyIn(api_key="sk-" + "b" * 600)
    except ValueError as exc:
        # The API handler strips submitted values from error
        # bodies (main.py); the message itself must be plain
        # and carry no secret.
        msg = exc.errors()[0]["msg"]
        assert "key" in msg.lower(), msg
        assert "bbbb" not in msg, msg
    else:
        raise AssertionError("over-long key was accepted")


def test_settings_search_fresh_beginner_words():
    for terms in ("locked out", "lost phone", "new laptop",
                  "sign out everywhere"):
        assert terms in SETTINGS_PAGE, terms


def test_caps_lock_hint_on_settings_password_boxes():
    # Shared helper (2FA, notification secrets, email, …) says
    # it plainly; RAT-B: the profile change/delete boxes use
    # that same helper instead of a private copy.
    assert "Caps Lock is on" in TOGGLE_JS
    assert "getModifierState" in TOGGLE_JS
    assert "addPasswordShowHide" in PROFILE_JS


def test_pending_draft_cap_keeps_newest():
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
const big = 'x'.repeat(90000);
const saves = [];
for (let i = 0; i < 12; i += 1) {
  saves.push(m.savePendingSubmittedDraft(
    null, 'pending-' + String(i).padStart(4, '0'),
    'prompt ' + i + ' ' + big, {}, 'main'));
}
const newest = m.readPendingSubmittedDraft(
  null, 'pending-0011');
const oldest = m.readPendingSubmittedDraft(
  null, 'pending-0000');
console.log(JSON.stringify({
  saves, newest: newest?.text?.slice(0, 9) || null,
  oldest: oldest?.text?.slice(0, 9) || null}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert all(result["saves"]), result
    assert result["newest"] == "prompt 11", result
    assert result["oldest"] is None, result
