"""RAN-B: beginner journeys beyond RAK-B/RAM-F (fresh probe, RAM seam).

Reproduced first on 0c402bce9:
- The reset page stripped every space before sending, turning
  "Reset code: X" into "Resetcode:X" — destroying the label shape
  the server cleans, so an exact code refused. The forgot page
  blocked a pasted "Username: beginner" / "@beginner" outright,
  and the sign-in page refused "@beginner" / "beginner!" /
  "login id: beginner" shapes the server accepts.
- Setup paste from a chat/note: a bold label ("**API key:** …"),
  a dash label ("API key - …"), a bullet line ("• …") and a
  sentence "!" glued to a key saved the wrapping as part of the
  key; "Base URL: …" / "Server: …" / "Ollama: …", list lines and
  a trailing " # local" comment refused a gateway address.
- Folder grant: list lines, "Your folder is …" and an env line
  ("FOLDER_PATH=…") were "not found", and the page never mirrored
  the server's cd/label cleaning, so those pastes died on the
  page as a "short name" and never reached the server.
- One-time/pair codes: "verification code: …", "OTP: …" (pair),
  wrapped "(123456)" (pair), fullwidth digits (pair), a dash
  label and a sentence "!" refused an exact code.
- Settings search dead-ended on "sign up" / "create account",
  "hotspot", "guest" and "scam" / "fraud".
- Draft recovery: a stored snapshot with more than 32 drafts
  read back as ZERO drafts (every typed prompt lost), and saving
  33 drafts saved nothing at all.

Invariants: cleaning only undoes the paste shape — wrong keys,
codes and non-http gateways still refuse; only known label/list
shapes come off, arbitrary text is never mined; a draft cap keeps
the newest drafts, never none.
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


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")

KEY = "sk-" + "a1b2c3d4e5f6g7h8"


def test_reset_forgot_username_page_mirrors_server():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    code = "AbC-123_xYz"
    for shape in ("**Reset code:** {c}", "reset code - {c}",
                  "- {c}", "• {c}", "{c}!", "1. {c}"):
        assert _clean_reset_code(shape.format(c=code)) == code, shape
    assert _clean_reset_code("Reset code: wrong!") == "wrong"
    # The page must clean the label BEFORE removing spaces, or it
    # sends "Resetcode:X" which no server shape matches.
    page_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    assert "reset" in page_clean.lower()
    # Username fresh shapes, server and page alike.
    for shape in ("username - beginner", "User name - beginner",
                  "- beginner", "• beginner", "1. beginner",
                  "**Username:** beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste("user-name") == "user-name"
    # Sign-in page mirrors @ / ! / login-id shapes the server takes.
    cleaner = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    assert "login" in cleaner and "@" in cleaner and "!" in cleaner
    assert "cleanUsernamePaste(elements.authUsername.value)" in AUTH_JS
    # Forgot page cleans the same paste instead of blocking it.
    forgot = AUTH_JS.split("authForgotSubmit?.addEventListener")[1] \
        .split("authForgotError.classList.add")[0]
    assert "cleanUsernamePaste" in forgot


def test_setup_key_and_gateway_fresh_paste():
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for shape in ("**API key:** {k}", "- **API key:** `{k}`",
                  "API key - {k}", "key - {k}", "• {k}",
                  "→ {k}", "{k}!", "key: {k}!"):
        assert clean(shape.format(k=KEY)) == KEY, shape
    assert clean(f"the answer is {KEY} today") != KEY

    for shape in ("Base URL: http://localhost:8080/v1",
                  "Server: http://localhost:8080/v1",
                  "Ollama: http://localhost:11434",
                  "Your gateway is http://localhost:8080/v1",
                  "- http://localhost:8080/v1",
                  "1. http://localhost:8080/v1",
                  "• http://localhost:8080/v1",
                  "http://localhost:8080/v1 # local"):
        expected = ("http://localhost:11434" if "11434" in shape
                    else "http://localhost:8080/v1")
        assert gw(shape) == expected, shape
    try:
        gw("Base URL: ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http" in str(exc) or "address" in str(exc)
    else:
        raise AssertionError("ftp gateway label paste was accepted")


def test_folder_grant_fresh_paste_and_page_mirror():
    from backend.folder_grants import clean_folder_path_input as clean

    for shape, expected in (
            ("- /home/me/docs", "/home/me/docs"),
            ("1. /home/me/docs", "/home/me/docs"),
            ("• /home/me/docs", "/home/me/docs"),
            ("Your folder is /home/me/docs", "/home/me/docs"),
            ("FOLDER_PATH=/home/me/docs", "/home/me/docs"),
            ("folder_path = /home/me/docs", "/home/me/docs")):
        assert clean(shape) == expected, shape
    # A relative name is never widened by list/env stripping.
    assert clean("- docs") == "- docs"
    assert clean("FOLDER_PATH=docs") == "FOLDER_PATH=docs"
    # The page mirrors cd/label/list cleaning, or the paste dies
    # on the page and never reaches the server that cleans it.
    page_clean = FOLDER_JS.split("export function cleanFolderPathInput")[1] \
        .split("export function sameFolderPath")[0]
    assert "cd" in page_clean
    assert "folder" in page_clean.lower()


def test_one_time_and_pair_code_fresh_paste():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for shape in ("verification code: 123456",
                  "Verification code is 123456",
                  "code - 123456", "- 123456", "123456!"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("OTP: 123456", "otp is 123456",
                  "verification code: 123456", "(123456)",
                  "[123456]", "**123456**", "`123456`",
                  "code - 123456", "123456!", "１２３４５６"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pair_code("OTP: 123457") == "123457"
    assert clean_pasted_code("verification code: 123457") == "123457"


def test_settings_search_fresh_beginner_words():
    # Each query's words must sit in one guide's terms, not merely
    # somewhere on the page.
    for terms in ("sign up signup create account register",
                  "hotspot tethering",
                  "guest",
                  "scam fraud phishing"):
        assert terms in SETTINGS_PAGE, terms


def test_draft_snapshot_over_cap_keeps_newest():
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
const drafts = Array.from({length:33}, (_,i) =>
  [i.toString(16).padStart(12,'a'), 'draft '+i]);
const saved = m.saveRecoverableDrafts(drafts);
const afterSave = m.readRecoverableDrafts();
const key = Object.keys(localStorage._).find(
  k => k.includes('chat-drafts') && !k.includes('preference'));
localStorage.setItem(key, JSON.stringify({version:1, drafts}));
const afterReload = m.readRecoverableDrafts();
console.log(JSON.stringify({saved,
  afterSave: afterSave.length,
  afterSaveLast: afterSave.at(-1)?.[1],
  afterReload: afterReload.length,
  afterReloadLast: afterReload.at(-1)?.[1]}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result == {"saved": True, "afterSave": 32,
                      "afterSaveLast": "draft 32",
                      "afterReload": 32,
                      "afterReloadLast": "draft 32"}, result
