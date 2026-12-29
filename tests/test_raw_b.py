"""RAW-B: beginner journeys, fresh variants beyond RAV-B.

Reproduced first on 1039259a4:
- Reversed guillemets (»value« / ›value‹, the German/Danish
  document copy), mixed smart/straight quotes (‘value" /
  “value' — autocorrect fixed one side only) and low quotes
  on both sides (‚value‚ / „value„) still refused or saved
  as part of the value on every beginner surface (login
  username, forgot/reset code, setup/provider key, gateway
  address, folder, one-time code, pair code), page mirrors
  and whole-label forms included. The gateway even kept a
  trailing ‘ inside the saved address for "value‘.
- Plain labels a beginner copies were not known labels:
  "user login:" / "login handle:" / "profile username:" /
  "person name:" / "account holder:" / "registered name:" /
  "login user:" (login), "forgot pin:" / "reset otp:" /
  "recovery otp:" / "unlock pin:" / "temporary pin:" /
  "forgotten pin:" (reset), "personal token:" /
  "access secret:" (key), "inference url:" / "ai url:" /
  "model endpoint:" / "llm endpoint:" /
  "provider endpoint:" / "gateway host:" / "ollama host:"
  (gateway), "code/app/sangam/user/personal/music/videos
  folder:" (folder, page mirror too), "login otp:" /
  "sign in pin:" / "two step pin:" / "google pin:" /
  "auth pin:" / "confirm pin:" / "mobile otp:" /
  "phone verification code:" (one-time), "linking pin:" /
  "mobile pairing pin:" / "sangam code:" / "pair otp:" /
  "link otp:" (pair).
- Draft never lost: the write-cap eviction picked the FIRST
  unprotected draft as its candidate — when the newest typed
  draft sits at the front (the RAU-B save shape) and an
  unrelated save (pending prompt) pushed the snapshot over
  the cap, it evicted exactly those newest words while an
  older large draft sat behind it. The version-meta cap
  also sliced the last 128, dropping a newest-at-front
  version row, so the read-back cap then read the newest
  draft as the oldest and evicted it.
- Settings search dead-ended on hotel booking, passport
  renewal, resume maker, calorie / blood pressure /
  medicine reminder, weather forecast, cricket score,
  recharge plan.
- Show/Hide moved the caret: checking a password in the
  middle and pressing Show/Hide dropped the caret/selection
  (focus() alone), so the next typed letter landed at the
  end and silently changed the password.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse on the cleaned value, a relative folder name is
never widened, cleaning runs before caps, the draft caps
keep the newest words (never none), no secret is stored in
a draft or shown back, every password box keeps the shared
Show/Hide + Caps Lock helper.

Rejected with reasons: "computer folder:" / "pc folder:"
(names the whole computer the folder refusal must keep
naming, like RAV-B's "root folder:"); "computer code:" /
"pc code:" as pair labels (names the machine, not the
pairing code — "sangam code:" covers the copy); prime
wrapping stays rejected from RAV-B.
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
# RAW-B fresh wraps: reversed guillemets, mixed smart/straight,
# low quotes on both sides.
WRAPS = [("»", "«"), ("›", "‹"), ("‘", '"'), ('"', "‘"),
         ("“", "'"), ("'", "”"), ("‚", "‚"), ("„", "„")]


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")
TOGGLE_JS = _read("shared/password_toggle.js")


def test_username_and_reset_fresh_wraps_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for opener, closer in WRAPS:
        assert clean_username_paste(
            opener + "beginner" + closer) == "beginner", opener
        assert _clean_reset_code(opener + CODE + closer) == CODE, opener
    assert clean_username_paste("»username: beginner«") == "beginner"
    assert _clean_reset_code("›reset code: " + CODE + "‹") == CODE
    for shape in ("user login: beginner",
                  "login handle: beginner",
                  "profile username: beginner",
                  "person name: beginner",
                  "account holder: beginner",
                  "registered name: beginner",
                  "login user: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("forgot pin: " + CODE,
                  "reset otp: " + CODE,
                  "recovery otp: " + CODE,
                  "unlock pin: " + CODE,
                  "temporary pin: " + CODE,
                  "forgotten pin: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("forgot pin: wrong") == "wrong"
    # Page mirrors: fresh wraps + the new labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("user\\s+login", "login\\s+handle",
                   "profile\\s+username", "»", "‚"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("forgot\\s+pin", "reset\\s+otp",
                   "recovery\\s+otp", "»", "‚"):
        assert marker in reset_clean, marker


def test_key_gateway_folder_fresh_wraps_labels():
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    for opener, closer in WRAPS:
        assert clean(opener + KEY + closer) == KEY, opener
        assert gw(opener + ADDR + closer) == ADDR, opener
        assert clean_folder_path_input(
            opener + "/home/me/docs" + closer) == "/home/me/docs", opener
    for shape in ("personal token: " + KEY,
                  "access secret: " + KEY,
                  "»api key: " + KEY + "«"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY
    assert clean("private key: " + KEY) != KEY

    for shape in ("inference url: " + ADDR,
                  "ai url: " + ADDR,
                  "model endpoint: " + ADDR,
                  "llm endpoint: " + ADDR,
                  "provider endpoint: " + ADDR,
                  "gateway host: " + ADDR,
                  "ollama host: " + ADDR,
                  "›gateway: " + ADDR + "‹"):
        assert gw(shape) == ADDR, shape
    for bad in ("inference url: ftp://api.example.com/v1",
                "»ftp://api.example.com/v1«"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for shape in ("code folder: /home/me/docs",
                  "app folder: /home/me/docs",
                  "sangam folder: /home/me/docs",
                  "user folder: /home/me/docs",
                  "personal folder: /home/me/docs",
                  "music folder: /home/me/docs",
                  "videos folder: /home/me/docs",
                  "»folder: /home/me/docs«"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened; whole-computer labels
    # stay refused as themselves.
    assert clean_folder_path_input("code folder: docs") == \
        "code folder: docs"
    assert clean_folder_path_input(
        "computer folder: /home/me/docs") != "/home/me/docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"code\s+folder", r"sangam\s+folder",
                   r"music\s+folder", "»"):
        assert marker in page_clean, marker
    assert "‚" in FOLDER_JS  # RAW_WRAPS beside QUOTE_PAIRS


def test_one_time_and_pair_fresh_wraps_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(
            opener + "123456" + closer) == "123456", opener
        assert clean_pair_code(
            opener + "123456" + closer) == "123456", opener
    assert clean_pasted_code("»login otp: 123456«") == "123456"
    assert clean_pair_code("›linking pin: 123456‹") == "123456"
    for shape in ("login otp: 123456",
                  "sign in pin: 123456",
                  "two step pin: 123456",
                  "google pin: 123456",
                  "auth pin: 123456",
                  "confirm pin: 123456",
                  "mobile otp: 123456",
                  "phone verification code: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("linking pin: 123456",
                  "mobile pairing pin: 123456",
                  "sangam code: 123456",
                  "pair otp: 123456",
                  "link otp: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("login otp: 123457") == "123457"
    assert clean_pair_code("linking pin: 123457") == "123457"
    assert clean_pair_code("computer code: 123456") != "123456"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    name = "b" * 64
    ok = AuthCredentialsIn(
        username="»profile username: " + name + "«",
        password="x" * 12)
    assert ok.username == name
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="personal token: " + key).api_key == key
    try:
        ProviderKeyIn(api_key="personal token: " + "k" * 501)
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    for terms in ("hotel booking", "passport renewal",
                  "resume maker", "calorie", "blood pressure",
                  "medicine reminder", "weather forecast",
                  "cricket score", "recharge plan"):
        assert terms in SETTINGS_PAGE, terms


def test_every_password_box_uses_shared_show_hide():
    offenders = []
    for path in sorted(_JS.rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        if ('type="password"' in text or "type: 'password'" in text) \
                and "addPasswordShowHide" not in text:
            offenders.append(path.relative_to(_JS).as_posix())
    assert offenders == [], offenders
    assert "Caps Lock is on" in TOGGLE_JS
    # RAW-B: Show/Hide keeps the caret/selection where the
    # beginner was checking, never drops it to the end.
    assert "selectionStart" in TOGGLE_JS
    assert "setSelectionRange" in TOGGLE_JS
    for box in ("authPassword", "authConfirmPassword",
                "authResetPassword", "authResetConfirm"):
        assert box in AUTH_JS, box


def _node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


_DRAFT_PRELUDE = """
globalThis.localStorage = {_:{}, getItem(k){return this._[k] ?? null},
  setItem(k,v){this._[k]=v}, removeItem(k){delete this._[k]}};
globalThis.sessionStorage = {getItem:()=>null, removeItem:()=>{}};
globalThis.document = new EventTarget();
globalThis.window = globalThis;
globalThis.location = {hostname:'localhost', port:'8000',
  protocol:'http:', origin:'http://localhost:8000'};
const m = await import(
  './mainfiles/frontend/js/features/chat/draft_recovery.js');
const key = 'sangam:chat-drafts:'
  + encodeURIComponent('/api') + ':beginner';
"""


def test_draft_write_cap_never_evicts_the_newest_at_front():
    # Newest typed draft at the FRONT, older large drafts
    # behind it; an unrelated pending save pushes the
    # snapshot over the write cap. The oldest words go,
    # never the newest-at-front ones.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb',
  C = 'cccccccccccc';
const snapshot = { version: 1,
  drafts: [[A, 'NEWEST typed ' + 'z'.repeat(299950)],
           [B, 'old B ' + 'y'.repeat(299950)],
           [C, 'old C ' + 'x'.repeat(299950)]],
  draftVersions: [['main', B, 1000, 'w1'],
                  ['main', C, 2000, 'w1'],
                  ['main', A, 3000, 'w1']] };
localStorage.setItem(key, JSON.stringify(snapshot));
m.initDraftRecovery('beginner');
const saved = m.savePendingSubmittedDraft(
  null, 'pending-1234', 'please answer ' + 'p'.repeat(99986), {}, 'main');
const drafts = m.readRecoverableDrafts();
console.log(JSON.stringify({ saved,
  ids: drafts.map(([id]) => id),
  newest: drafts.find(([id]) => id === A)?.[1]?.slice(0, 12)
    || null }));
""")
    assert result["saved"] is True, result
    assert result["newest"] == "NEWEST typed", result
    assert result["ids"], result  # never none


def test_draft_version_cap_keeps_newest_at_front():
    # Version meta over its 128 cap with the newest row at
    # the FRONT: slicing the last 128 dropped that row, so
    # the read-back size cap read the newest draft as the
    # oldest and evicted exactly those words.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb',
  C = 'cccccccccccc';
const filler = Array.from({length: 140}, (_, i) =>
  ['main', 'filler' + i, 100 + i, 'w1']);
const snapshot = { version: 1,
  drafts: [[A, 'NEWEST typed ' + 'z'.repeat(99000)],
           [B, 'old B ' + 'y'.repeat(450000)],
           [C, 'old C ' + 'x'.repeat(450000)]],
  draftVersions: [['main', A, 9000, 'w1'],
                  ['main', B, 1000, 'w1'],
                  ['main', C, 2000, 'w1'], ...filler] };
localStorage.setItem(key, JSON.stringify(snapshot));
m.initDraftRecovery('beginner');
const drafts = m.readRecoverableDrafts();
console.log(JSON.stringify({
  ids: drafts.map(([id]) => id),
  newest: drafts.find(([id]) => id === A)?.[1]?.slice(0, 12)
    || null }));
""")
    assert result["newest"] == "NEWEST typed", result
    assert result["ids"], result
