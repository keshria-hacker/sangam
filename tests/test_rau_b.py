"""RAU-B: beginner journeys, fresh variants (RAT seam base).

Reproduced first on d297cf414:
- Closing-quote wrapping (’value’ / ”value”, the shape a
  phone keyboard / document copy makes when both quotes come
  out as closing quotes) and a bullet with its space lost
  ("•value", PDF copy) still refused or saved as part of the
  value on every beginner surface (login username, forgot/
  reset code, setup/provider key, gateway address, folder,
  one-time code, pair code), page mirrors included, whole-
  label forms too.
- Plain labels a beginner copies were not known labels:
  "member name:" / "account id:" / "sign-in id:" /
  "log-in name:" (login), "password code:" /
  "change password code:" / "reset pin:" / "recovery pin:" /
  "forgotten code:" / "temporary password:" / "unlock code:"
  (reset), "client secret:" (key), "host address:" /
  "base address:" / "connection url:" / "custom url:" /
  "gateway link:" / "proxy url:" / "your server:" (gateway),
  "folder address:" / "selected folder:" /
  "working directory:" / "storage folder:" / "files folder:" /
  "your folder:" (folder, page mirror also missing the
  save/workspace/work/shared/working labels the server
  already takes), "one-time pin:" / "google code:" /
  "two-step code:" / "login pin:" / "sign in code:" /
  "confirm code:" / "verification number:" /
  "security number:" (one-time), "pairing number:" /
  "connection code:" / "qr pin:" / "device pin:" /
  "mobile pin:" / "link pin:" / "app pairing code:" (pair).
- Draft cap: the newest typed draft sitting at the FRONT of
  its list (it replaced the oldest entry) was the entry the
  storage cap evicted, and the save still said yes — the
  newest words were lost silently (RAT-B fixed the singleton
  scopes; the protected entry itself was not protected).
- Settings search dead-ended on "blank screen" /
  "white screen" / "stuck", "send photo" / "send file",
  "excel" / "spreadsheet" / "word document", "diary" and
  "glasses" / "reading glasses" / "earphones" / "hearing".
- Sign-in/reset password boxes carried a private Show/Hide +
  Caps Lock copy instead of the shared helper every other
  secret box uses (drift risk, same blind-typing class).

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse on the cleaned value, a relative folder name is never
widened, caps keep the newest valid draft (never none, never
the newest lost; a lone over-cap draft still refuses
honestly), no secret is stored in a draft or shown back.

Rejected with reasons: "_value_" single-underscore wrapping
(a real username/key/code character — kept in earlier
rounds); "#value" (hashtag/comment shape, not a quote or
bullet copy); "-value" with no space (a flag/negative shape;
the spaced dash bullet already cleans); "value (copy)"
suffix mining (arbitrary trailing words); "student id:" /
"roll number:" username labels (a school id is not a Sangam
username label; member/account/sign-in labels cover the
copy); folder bare trailing marks (legal folder-name
characters, as before).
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
WRAPS = [("’", "’"), ("”", "”")]


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")


def test_username_and_reset_closing_quotes_bullet_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for opener, closer in WRAPS:
        assert clean_username_paste(
            opener + "beginner" + closer) == "beginner"
        assert _clean_reset_code(opener + CODE + closer) == CODE
    assert clean_username_paste("•beginner") == "beginner"
    assert _clean_reset_code("•" + CODE) == CODE
    assert clean_username_paste("’username: beginner’") == "beginner"
    assert _clean_reset_code("”reset code: " + CODE + "”") == CODE
    for shape in ("member name: beginner",
                  "account id: beginner",
                  "sign-in id: beginner",
                  "signin id: beginner",
                  "log-in name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("password code: " + CODE,
                  "change password code: " + CODE,
                  "reset pin: " + CODE,
                  "recovery pin: " + CODE,
                  "forgotten code: " + CODE,
                  "temporary password: " + CODE,
                  "temp password: " + CODE,
                  "unlock code: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code(
        "reset pin: wrong") == "wrong"
    # Page mirrors: closing quotes, bullet, labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("member", "account\\s+id", "sign[-\\s]?in\\s+id"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("password\\s+code", "reset\\s+pin",
                   "temporary\\s+password"):
        assert marker in reset_clean, marker


def test_key_gateway_folder_closing_quotes_bullet_labels():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for opener, closer in WRAPS:
        assert clean(opener + KEY + closer) == KEY
        assert gw(opener + ADDR + closer) == ADDR
        assert clean_folder_path_input(
            opener + "/home/me/docs" + closer) == "/home/me/docs"
    assert clean("•" + KEY) == KEY
    assert gw("•" + ADDR) == ADDR
    assert clean_folder_path_input(
        "•/home/me/docs") == "/home/me/docs"
    for shape in ("client secret: " + KEY,
                  "’api key: " + KEY + "’"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY

    for shape in ("host address: " + ADDR,
                  "host url: " + ADDR,
                  "base address: " + ADDR,
                  "connection url: " + ADDR,
                  "connect url: " + ADDR,
                  "custom url: " + ADDR,
                  "custom endpoint: " + ADDR,
                  "gateway link: " + ADDR,
                  "gateway server: " + ADDR,
                  "proxy url: " + ADDR,
                  "proxy address: " + ADDR,
                  "your server: " + ADDR,
                  "”gateway: " + ADDR + "”"):
        assert gw(shape) == ADDR, shape
    # Refusal still runs on the cleaned value.
    for bad in ("host address: ftp://api.example.com/v1",
                "’ftp://api.example.com/v1’",
                "•ftp://api.example.com/v1"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for shape in ("folder address: /home/me/docs",
                  "selected folder: /home/me/docs",
                  "working directory: /home/me/docs",
                  "storage folder: /home/me/docs",
                  "files folder: /home/me/docs",
                  "your folder: /home/me/docs",
                  "’folder: /home/me/docs’"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened.
    assert clean_folder_path_input("selected folder: docs") == \
        "selected folder: docs"
    assert clean_folder_path_input("•docs") == "•docs"
    # Page mirror: new labels + the server labels it missed.
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"folder\s+address", r"selected\s+folder",
                   r"working\s+directory", r"save\s+folder",
                   r"workspace\s+folder", r"working\s+folder"):
        assert marker in page_clean, marker


def test_one_time_and_pair_closing_quotes_bullet_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(opener + "123456" + closer) == "123456"
        assert clean_pair_code(opener + "123456" + closer) == "123456"
    assert clean_pasted_code("•123456") == "123456"
    assert clean_pair_code("•123456") == "123456"
    for shape in ("one-time pin: 123456",
                  "one time pin: 123456",
                  "google code: 123456",
                  "two-step code: 123456",
                  "two step code: 123456",
                  "login pin: 123456",
                  "sign in code: 123456",
                  "confirm code: 123456",
                  "confirmation pin: 123456",
                  "verification number: 123456",
                  "security number: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("pairing number: 123456",
                  "pair number: 123456",
                  "connection code: 123456",
                  "qr pin: 123456",
                  "device pin: 123456",
                  "mobile pin: 123456",
                  "link pin: 123456",
                  "app pairing code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    # Wrong codes still refuse as themselves, never cleaned away.
    assert clean_pasted_code("login pin: 123457") == "123457"
    assert clean_pair_code("device pin: 123457") == "123457"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    # A 64-char name with its label still fits (clean first).
    name = "b" * 64
    ok = AuthCredentialsIn(
        username="member name: " + name, password="x" * 12)
    assert ok.username == name
    # A near-cap key with its label: cleaned cap holds, and a
    # cleaned over-cap key still refuses in plain words.
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="client secret: " + key).api_key == key
    try:
        ProviderKeyIn(api_key="client secret: " + "k" * 501)
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    script = """
import { searchSettings } from
  './mainfiles/frontend/js/shared/settings_schema.js';
const out = {};
for (const q of ['glasses', 'reading glasses', 'spectacles']) {
  out[q] = searchSettings(q).map((s) => s.key);
}
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    for q in ("glasses", "reading glasses", "spectacles"):
        assert "fontSize" in result[q], result
    # Honest guides, no fake switch, for everyday trouble words.
    for terms in ("blank screen", "white screen", "stuck",
                  "send photo", "send file", "excel",
                  "spreadsheet", "word document", "diary",
                  "earphones", "hearing"):
        assert terms in SETTINGS_PAGE, terms


def test_auth_password_boxes_use_shared_show_hide():
    # Shared helper carries Show/Hide + Caps Lock; no private
    # copy stays behind to drift on sign-in/reset either.
    assert "addPasswordShowHide" in AUTH_JS
    assert "authCapsLock" not in AUTH_JS
    assert "Caps Lock is on" not in AUTH_JS


def test_draft_cap_never_evicts_the_newest_at_the_front():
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
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb';
// Old drafts: A first, B large; pending prompts fill the rest.
m.saveRecoverableDrafts([[A, 'old A ' + 'x'.repeat(1000)],
  [B, 'old B ' + 'y'.repeat(400000)]]);
for (let i = 0; i < 6; i += 1) {
  m.savePendingSubmittedDraft(null, 'pending-' + i,
    'p'.repeat(99000), {}, 'main');
}
// The newest typed draft replaces A, so it sits at the FRONT
// of the list — the cap must evict older words, never these.
const saved = m.saveRecoverableDrafts(
  [[A, 'NEWEST typed ' + 'z'.repeat(99000)],
   [B, 'old B ' + 'y'.repeat(400000)]]);
const drafts = m.readRecoverableDrafts();
console.log(JSON.stringify({ saved,
  ids: drafts.map(([id]) => id),
  newest: drafts.find(([id]) => id === A)?.[1]?.slice(0, 12) || null }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["saved"] is True, result
    assert result["newest"] == "NEWEST typed", result
