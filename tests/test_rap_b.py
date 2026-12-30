"""RAP-B: beginner journeys, fresh variants (RAO seam base).

Reproduced first on 35ad17781:
- A markdown table row copied from a note/chat ("| Username |
  beginner |", "| API key | sk-… |"), a semicolon label
  ("Username; beginner") and an arrow label ("Username ->
  beginner") were refused or saved as part of the value on
  every beginner surface: login/reset, setup key, gateway,
  folder, one-time and pair codes. A spreadsheet tab label,
  "Sign in as …", "Your code is …", "Paste this key: …",
  "Gateway URL: …" / "My server is …", "Folder is …" /
  "Use this folder: …" / "open /path" / "cd /path && ls" and
  "Enter code …" with pair-grouped digits ("12 34 56") on the
  pair box were the same paste shape.
- Server raw length caps defeated the paste cleaning: a
  64-character username with its "Username: " label (74) and a
  labelled one-time/pair code over 32 characters were refused
  by the schema before any cleaner ran, in plain-less
  validation words.
- Interrupted-reply drafts had no cap on save: a dozen large
  ones filled the snapshot and the newest save silently
  refused, keeping only the oldest.
- Settings search dead-ended on "change email", "new phone",
  "forgot pin" and "data saver".

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse in plain words, a relative folder name is never
widened, and caps keep the newest valid drafts, never none.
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


def test_username_and_reset_table_arrow_paste():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for shape in ("| Username | beginner |", "| beginner |",
                  "Username; beginner", "Username -> beginner",
                  "username => beginner", "Username\tbeginner",
                  "Sign in as beginner", "Login as beginner",
                  "'beginner',"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("| Reset code | " + CODE + " |",
                  "| " + CODE + " |",
                  "Reset code; " + CODE,
                  "Reset code -> " + CODE,
                  "Your code is " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("Reset code -> wrong") == "wrong"
    # Page mirrors: table/arrow/sign-in-as/your-code shapes.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    assert "\\|" in user_clean and "->" in user_clean
    assert "sign" in user_clean
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    assert "\\|" in reset_clean and "->" in reset_clean
    assert "your" in reset_clean


def test_setup_key_gateway_folder_table_arrow_paste():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for shape in ("| API key | " + KEY + " |", "| " + KEY + " |",
                  "API key; " + KEY, "API key -> " + KEY,
                  "Paste this key: " + KEY,
                  "Use this key: " + KEY):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY

    for shape in ("| Base URL | " + ADDR + " |",
                  "| " + ADDR + " |",
                  "Base URL; " + ADDR, "Base URL -> " + ADDR,
                  "Gateway URL: " + ADDR,
                  "API address: " + ADDR,
                  "Use this address: " + ADDR,
                  "Server address is " + ADDR,
                  "My server is " + ADDR):
        assert gw(shape) == ADDR, shape
    try:
        gw("| Base URL | ftp://api.example.com/v1 |")
    except ValueError as exc:
        # Plain words: say what it should start with.
        assert "http://" in str(exc), exc
    else:
        raise AssertionError("ftp gateway table paste was accepted")

    for shape in ("| Folder | /home/me/docs |",
                  "| /home/me/docs |",
                  "Folder; /home/me/docs",
                  "Folder -> /home/me/docs",
                  "Folder is /home/me/docs",
                  "Directory is /home/me/docs",
                  "Use this folder: /home/me/docs",
                  "open /home/me/docs",
                  "cd /home/me/docs && ls"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened by the new shapes.
    assert clean_folder_path_input("| docs |") == "| docs |"
    assert clean_folder_path_input("open docs") == "open docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    assert "\\|" in page_clean and "->" in page_clean
    assert "open" in page_clean


def test_one_time_and_pair_code_table_arrow_paste():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for fn in (clean_pasted_code, clean_pair_code):
        for shape in ("| Code | 123456 |", "| 123456 |",
                      "Code; 123456", "Code -> 123456",
                      "Enter code 123456",
                      "Enter this code: 123456",
                      "12 34 56", "1 2 3 4 5 6",
                      "code: 12 34 56"):
            assert fn(shape) == "123456", (fn.__name__, shape)
        assert fn("Code -> 123457") == "123457"
        assert fn("12 34 57") == "123457"


def test_labelled_paste_not_refused_by_server_caps():
    from backend.api_routes.account_security_routes import TotpDisableIn, TotpVerifyIn
    from backend.api_routes.devices_routes import PairingPresentIn
    from backend.schemas import AuthCredentialsIn, ForgotPasswordIn

    long_name = "a" * 64
    creds = AuthCredentialsIn(
        username="| Username | " + long_name + " |",
        password="Password123",
        totp_code="Enter this verification code: 123456")
    assert creds.username == long_name
    assert ForgotPasswordIn(
        username="Username: " + long_name).username.endswith(long_name)
    assert TotpVerifyIn(
        code="Enter this verification code: 123456").code
    assert TotpDisableIn(
        password="Password123",
        code="Enter this verification code: 123456").code
    assert PairingPresentIn(
        code="Your pairing code is 123456").code
    # A genuinely over-long username still refuses, plainly.
    try:
        AuthCredentialsIn(username="b" * 65, password="Password123")
    except ValueError as exc:
        assert "letters" in str(exc), exc
    else:
        raise AssertionError("65-character username was accepted")


def test_settings_search_fresh_beginner_words():
    for terms in ("change email", "new phone second phone",
                  "forgot pin", "data saver"):
        assert terms in SETTINGS_PAGE, terms


def test_interrupted_draft_cap_keeps_newest():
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
  const chatId = i.toString(16).padStart(12, 'a');
  saves.push(m.saveInterruptedReply(chatId, {
    prompt: 'prompt ' + i, partial: big + i,
    modelId: 'local', baseLength: 0,
    recovery: {content: 'prompt ' + i}, tabId: 'main'}));
}
const newest = m.readInterruptedReply(
  (11).toString(16).padStart(12, 'a'), 'main');
const oldest = m.readInterruptedReply(
  (0).toString(16).padStart(12, 'a'), 'main');
console.log(JSON.stringify({
  saves, newest: newest?.prompt || null,
  oldest: oldest?.prompt || null}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert all(result["saves"]), result
    assert result["newest"] == "prompt 11", result
    assert result["oldest"] is None, result
