"""RAV-B: beginner journeys, fresh variants (RAU seam base).

Reproduced first on 48a5ad9d4:
- Opening-quote wrapping (‘value‘ / “value“, the mirror of
  RAU-B's closing-quote pair — a document/phone copy where
  both quotes come out as opening quotes) still refused or
  saved as part of the value on every beginner surface
  (login username, forgot/reset code, setup/provider key,
  gateway address, folder, one-time code, pair code), page
  mirrors included, whole-label forms too.
- Plain labels a beginner copies were not known labels:
  "login username:" / "account username:" / "member id:" /
  "profile id:" / "customer name:" / "owner name:" (login),
  "reset password pin:" / "forgot password pin:" /
  "change password pin:" / "new password pin:" /
  "account recovery code:" / "recovery password:" (reset),
  "app secret:" / "private token:" (key), "model url:" /
  "llm url:" / "openai endpoint:" / "api host:" /
  "server host:" / "remote server:" / "home server:" /
  "chat server:" (gateway), "project directory:" /
  "main folder:" / "download(s) folder:" /
  "desktop folder:" / "backup folder:" /
  "pictures folder:" (folder, page mirror too),
  "authenticator pin:" / "app pin:" / "sms pin:" /
  "email pin:" / "2fa pin:" / "mfa pin:" / "otp pin:" /
  "two factor pin:" (one-time), "phone pairing pin:" /
  "connect pin:" / "scan pin:" / "qr number:" /
  "pairing otp:" / "device otp:" / "phone otp:" /
  "connect device code:" (pair).
- Draft read-back cap: a stored snapshot whose newest typed
  draft sits at the FRONT of its list (version meta says it
  is newest — the RAU-B save shape, read back after reload)
  lost exactly those words to the read-back size cap, which
  evicted from the front without looking at versions.
- Settings search dead-ended on certificate words
  (caste/income/birth/character certificate), admission /
  scholarship / online form, rent agreement / affidavit,
  bank statement / passbook / cheque, courier / post
  office, birthday wishes / wedding invitation.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse on the cleaned value, a relative folder name is never
widened, cleaning runs before caps, the draft cap keeps the
newest words (never none), no secret is stored in a draft
or shown back, every password box keeps the shared
Show/Hide + Caps Lock helper.

Rejected with reasons: prime wrapping (′value′) — a maths/
measurement mark, not a quote copy shape beginners paste;
"private key:" as a key label (a cryptographic private key
is not a provider API key; "private token:" covers the
copy); "root folder:" (names the whole-computer root the
folder refusal must keep naming); "student id:" stays
rejected from RAU-B.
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
WRAPS = [("‘", "‘"), ("“", "“")]


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")


def test_username_and_reset_opening_quotes_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for opener, closer in WRAPS:
        assert clean_username_paste(
            opener + "beginner" + closer) == "beginner"
        assert _clean_reset_code(opener + CODE + closer) == CODE
    assert clean_username_paste(
        "‘username: beginner‘") == "beginner"
    assert _clean_reset_code(
        "“reset code: " + CODE + "“") == CODE
    for shape in ("login username: beginner",
                  "account username: beginner",
                  "member id: beginner",
                  "profile id: beginner",
                  "customer name: beginner",
                  "owner name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("reset password pin: " + CODE,
                  "forgot password pin: " + CODE,
                  "change password pin: " + CODE,
                  "new password pin: " + CODE,
                  "account recovery code: " + CODE,
                  "recovery password: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code(
        "reset password pin: wrong") == "wrong"
    # Page mirrors: opening quotes + the new labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("login\\s+username", "member\\s+id",
                   "profile\\s+id", "‘"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("reset\\s+password\\s+pin",
                   "account\\s+recovery\\s+code",
                   "‘", "‘"):
        assert marker in reset_clean, marker


def test_key_gateway_folder_opening_quotes_labels():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for opener, closer in WRAPS:
        assert clean(opener + KEY + closer) == KEY
        assert gw(opener + ADDR + closer) == ADDR
        assert clean_folder_path_input(
            opener + "/home/me/docs" + closer) == "/home/me/docs"
    for shape in ("app secret: " + KEY,
                  "private token: " + KEY,
                  "‘api key: " + KEY + "‘"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY
    # A cryptographic private key is not a provider key label.
    assert clean("private key: " + KEY) != KEY

    for shape in ("model url: " + ADDR,
                  "llm url: " + ADDR,
                  "openai endpoint: " + ADDR,
                  "api host: " + ADDR,
                  "server host: " + ADDR,
                  "remote server: " + ADDR,
                  "home server: " + ADDR,
                  "chat server: " + ADDR,
                  "“gateway: " + ADDR + "“"):
        assert gw(shape) == ADDR, shape
    # Refusal still runs on the cleaned value.
    for bad in ("model url: ftp://api.example.com/v1",
                "‘ftp://api.example.com/v1‘"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for shape in ("project directory: /home/me/docs",
                  "main folder: /home/me/docs",
                  "download folder: /home/me/docs",
                  "downloads folder: /home/me/docs",
                  "desktop folder: /home/me/docs",
                  "backup folder: /home/me/docs",
                  "pictures folder: /home/me/docs",
                  "‘folder: /home/me/docs‘"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened.
    assert clean_folder_path_input("main folder: docs") == \
        "main folder: docs"
    # Page mirror: new labels + opening-quote whole label.
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"project\s+directory", r"main\s+folder",
                   r"downloads?\s+folder", r"backup\s+folder",
                   "‘"):
        assert marker in page_clean, marker


def test_one_time_and_pair_opening_quotes_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(opener + "123456" + closer) == "123456"
        assert clean_pair_code(opener + "123456" + closer) == "123456"
    assert clean_pasted_code("‘otp pin: 123456‘") == "123456"
    for shape in ("authenticator pin: 123456",
                  "app pin: 123456",
                  "sms pin: 123456",
                  "email pin: 123456",
                  "2fa pin: 123456",
                  "mfa pin: 123456",
                  "otp pin: 123456",
                  "two factor pin: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("phone pairing pin: 123456",
                  "connect pin: 123456",
                  "scan pin: 123456",
                  "qr number: 123456",
                  "pairing otp: 123456",
                  "device otp: 123456",
                  "phone otp: 123456",
                  "connect device code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    # Wrong codes still refuse as themselves, never cleaned away.
    assert clean_pasted_code("otp pin: 123457") == "123457"
    assert clean_pair_code("connect pin: 123457") == "123457"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    # A 64-char name with its label still fits (clean first).
    name = "b" * 64
    ok = AuthCredentialsIn(
        username="login username: " + name, password="x" * 12)
    assert ok.username == name
    # A near-cap key with its label: cleaned cap holds, and a
    # cleaned over-cap key still refuses in plain words.
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="app secret: " + key).api_key == key
    try:
        ProviderKeyIn(api_key="app secret: " + "k" * 501)
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    for terms in ("caste certificate", "income certificate",
                  "birth certificate", "character certificate",
                  "admission", "scholarship", "online form",
                  "rent agreement", "affidavit",
                  "bank statement", "passbook", "cheque",
                  "courier", "post office",
                  "birthday wishes", "wedding invitation"):
        assert terms in SETTINGS_PAGE, terms


def test_every_password_box_uses_shared_show_hide():
    # Every frontend file that renders a password box wires
    # the shared Show/Hide + Caps Lock helper — no blind box
    # and no private copy to drift.
    offenders = []
    for path in sorted(_JS.rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        if ('type="password"' in text or "type: 'password'" in text) \
                and "addPasswordShowHide" not in text:
            offenders.append(path.relative_to(_JS).as_posix())
    assert offenders == [], offenders
    toggle = _read("shared/password_toggle.js")
    assert "Caps Lock is on" in toggle
    for box in ("authPassword", "authConfirmPassword",
                "authResetPassword", "authResetConfirm"):
        assert box in AUTH_JS, box


def test_draft_readback_cap_never_evicts_the_newest():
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
// A stored snapshot (another tab / the RAU-B save shape):
// the newest typed draft sits at the FRONT of its list and
// the version meta says so; old large drafts fill the rest
// past the read-back cap. Reload must keep the newest words.
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb',
  C = 'cccccccccccc';
const snapshot = { version: 1,
  drafts: [[A, 'NEWEST typed ' + 'z'.repeat(99000)],
           [B, 'old B ' + 'y'.repeat(450000)],
           [C, 'old C ' + 'x'.repeat(450000)]],
  draftVersions: [['main', B, 1000, 'w1'],
                  ['main', C, 2000, 'w1'],
                  ['main', A, 3000, 'w1']] };
const key = 'sangam:chat-drafts:'
  + encodeURIComponent('/api')
  + ':beginner';
localStorage.setItem(key, JSON.stringify(snapshot));
m.initDraftRecovery('beginner');
const drafts = m.readRecoverableDrafts();
console.log(JSON.stringify({
  ids: drafts.map(([id]) => id),
  newest: drafts.find(([id]) => id === A)?.[1]?.slice(0, 12) || null }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["newest"] == "NEWEST typed", result
    assert result["ids"], result  # never none
