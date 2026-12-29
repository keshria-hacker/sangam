"""RAX-B: beginner journeys, fresh variants beyond RAW-B/judge.

Reproduced first on 6ba0faec1:
- Tortoise/lenticular/heavy-quote/math-angle/CJK-prime
  wrapping (〔value〕 / 〖value〗 / ❝value❞ / ⟨value⟩ /
  〝value〞, copied from CJK documents and note apps) still
  refused or saved as part of the value on every beginner
  surface (login username, forgot/reset code, setup/provider
  key, gateway address, folder, one-time code, pair code),
  page mirrors and whole-label forms included.
- Plain labels a beginner copies were not known labels:
  "user handle:" / "account login:" / "member username:" /
  "customer/student/employee id:" / "roll number:" /
  "candidate/applicant name:" / "login account:" /
  "profile handle:" / "chat name:" / "display username:"
  (login), "change pin:" / "account recovery pin:" /
  "security pin:" / "verification pin:" / "email/mail/
  inbox code:" (reset), "model token:" / "ai token:" (key),
  "chat url/endpoint/address:" / "inference/provider/llm
  address:" / "ai/server endpoint:" (gateway),
  "photos/photo/image(s)/song(s)/movie(s)/college/school/
  office/study/camera/gallery/whatsapp folder:" (folder,
  page mirror too), "text/whatsapp/mail pin:" (one-time),
  "connection pin:" / "connect otp:" / "qr otp:" (pair).
- Draft never lost: the workspace-scope cap deleted the
  FIRST scopes in the snapshot, so a newest workspace draft
  sitting at the front was dropped whole on read-back while
  older scopes behind it stayed. The write-cap eviction
  also gave pending/
  interrupted entries age 0, so a submitted prompt (its only
  copy) was evicted before much older timestamped drafts,
  and a scope's sole draft could be evicted to none.
- Settings search dead-ended on driving licence, lpg gas,
  loan emi, credit card bill, petrol/diesel price, college
  fees, interview preparation, typing test, weight loss,
  diet plan, temple timing, rashifal, muhurat, emi/sip/age
  calculator, qr code maker, image resize.
- Show/Hide kept the caret (RAW-B) but dropped the
  selection direction and the horizontal scroll of a long
  key, and the Caps Lock note vanished for good when Show
  was clicked (blur hid it, refocus never restored it) —
  capitals then typed silently again.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences still
refuse on the cleaned value, a relative folder name is
never widened, cleaning runs before caps, the draft caps
keep the newest words (never none overall, submitted
words evict only after older drafts), no secret is stored in a draft
or shown back, every password box keeps the shared
Show/Hide + Caps Lock helper.

Rejected with reasons: "bank pin:" / "upi pin:" as
one-time labels (names the money PIN, not the login code —
accepting it teaches pasting a bank PIN into Sangam);
"computer folder:" stays refused from RAW-B.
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
# RAX-B fresh wraps: tortoise, white lenticular, heavy
# quotes, math angle, CJK double prime quote.
WRAPS = [("〔", "〕"), ("〖", "〗"), ("❝", "❞"),
         ("⟨", "⟩"), ("〝", "〞")]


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
    assert clean_username_paste("〔username: beginner〕") == "beginner"
    assert _clean_reset_code("〖reset code: " + CODE + "〗") == CODE
    for shape in ("user handle: beginner",
                  "account login: beginner",
                  "member username: beginner",
                  "customer id: beginner",
                  "student id: beginner",
                  "employee id: beginner",
                  "roll number: beginner",
                  "candidate name: beginner",
                  "applicant name: beginner",
                  "login account: beginner",
                  "profile handle: beginner",
                  "chat name: beginner",
                  "display username: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("change pin: " + CODE,
                  "account recovery pin: " + CODE,
                  "security pin: " + CODE,
                  "verification pin: " + CODE,
                  "email code: " + CODE,
                  "mail code: " + CODE,
                  "inbox code: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("change pin: wrong") == "wrong"
    # Page mirrors: fresh wraps + the new labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"user\s+handle", r"account\s+login",
                   r"member\s+username", "〔", "❝"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in (r"change\s+pin",
                   r"account\s+recovery\s+pin",
                   r"inbox\s+code", "〔", "❝"):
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
    for shape in ("model token: " + KEY,
                  "ai token: " + KEY,
                  "〔api key: " + KEY + "〕"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY
    assert clean("private key: " + KEY) != KEY

    for shape in ("chat url: " + ADDR,
                  "chat endpoint: " + ADDR,
                  "chat address: " + ADDR,
                  "inference address: " + ADDR,
                  "provider address: " + ADDR,
                  "llm address: " + ADDR,
                  "ai endpoint: " + ADDR,
                  "server endpoint: " + ADDR,
                  "〖gateway: " + ADDR + "〗"):
        assert gw(shape) == ADDR, shape
    for bad in ("chat url: ftp://api.example.com/v1",
                "〔ftp://api.example.com/v1〕"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for shape in ("photos folder: /home/me/docs",
                  "photo folder: /home/me/docs",
                  "image folder: /home/me/docs",
                  "images folder: /home/me/docs",
                  "song folder: /home/me/docs",
                  "songs folder: /home/me/docs",
                  "movie folder: /home/me/docs",
                  "movies folder: /home/me/docs",
                  "college folder: /home/me/docs",
                  "school folder: /home/me/docs",
                  "office folder: /home/me/docs",
                  "study folder: /home/me/docs",
                  "camera folder: /home/me/docs",
                  "gallery folder: /home/me/docs",
                  "whatsapp folder: /home/me/docs",
                  "〔folder: /home/me/docs〕",
                  "〖photos folder: /home/me/docs〗"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened; whole-computer labels
    # stay refused as themselves.
    assert clean_folder_path_input("photos folder: docs") == \
        "photos folder: docs"
    assert clean_folder_path_input(
        "computer folder: /home/me/docs") != "/home/me/docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"photos?\s+folder", r"college\s+folder",
                   r"whatsapp\s+folder", "〔"):
        assert marker in page_clean, marker
    assert "❝" in FOLDER_JS  # RAX wraps beside QUOTE_PAIRS


def test_one_time_and_pair_fresh_wraps_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(
            opener + "123456" + closer) == "123456", opener
        assert clean_pair_code(
            opener + "123456" + closer) == "123456", opener
    assert clean_pasted_code("〔text pin: 123456〕") == "123456"
    assert clean_pair_code("〖connection pin: 123456〗") == "123456"
    for shape in ("text pin: 123456",
                  "whatsapp pin: 123456",
                  "mail pin: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("connection pin: 123456",
                  "connect otp: 123456",
                  "qr otp: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("text pin: 123457") == "123457"
    assert clean_pair_code("connection pin: 123457") == "123457"
    # A money PIN label is never a login-code label.
    assert clean_pasted_code("bank pin: 123456") != "123456"
    assert clean_pasted_code("upi pin: 123456") != "123456"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    name = "b" * 64
    ok = AuthCredentialsIn(
        username="〔member username: " + name + "〕",
        password="secret1234")
    assert ok.username == name
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="〖model token: " + key + "〗").api_key == key
    try:
        ProviderKeyIn(api_key="〔" + "k" * 501 + "〕")
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    for terms in ("driving licence", "lpg gas", "loan emi",
                  "credit card bill", "petrol price",
                  "diesel price", "college fees",
                  "interview preparation", "typing test",
                  "weight loss", "diet plan", "temple timing",
                  "rashifal", "muhurat", "emi calculator",
                  "sip calculator", "age calculator",
                  "qr code maker", "image resize"):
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
    # RAW-B caret + RAX-B direction/scroll/caps-note restore.
    assert "selectionStart" in TOGGLE_JS
    assert "setSelectionRange" in TOGGLE_JS
    assert "selectionDirection" in TOGGLE_JS
    assert "scrollLeft" in TOGGLE_JS
    assert "capsOn" in TOGGLE_JS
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
globalThis.localStorage = {_: {}, getItem(k){return this._[k] ?? null},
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


def test_draft_workspace_cap_keeps_newest_at_front():
    # The scope cap deleted the first scopes outright: a
    # newest workspace draft at the front vanished on
    # read-back while older scopes behind it stayed.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa';
const workspaces = [['chat-workspace-1', A,
  [[A, 'NEWEST typed words']]]];
const draftVersions = [['ws:chat-workspace-1:' + A, A, 9000, 'w1']];
for (let i = 0; i < 64; i += 1) {
  const id = String(i).padStart(12, '0');
  workspaces.push(['chat-workspace-1', id, [[id, 'old ' + i]]]);
  draftVersions.push(
    ['ws:chat-workspace-1:' + id, id, 100 + i, 'w1']);
}
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [], workspaces, draftVersions }));
m.initDraftRecovery('beginner');
const drafts = m.readWorkspaceDrafts('chat-workspace-1', A);
console.log(JSON.stringify({
  newest: drafts[0]?.[1] || null, count: drafts.length }));
""")
    assert result["newest"] == "NEWEST typed words", result
    assert result["count"] == 1, result


def test_draft_pending_evicts_after_older_drafts():
    # A submitted pending prompt is its only copy; age 0 made
    # it the first eviction candidate ahead of much older
    # timestamped drafts. Older drafts go first.
    result = _node(_DRAFT_PRELUDE + """
const B = 'bbbbbbbbbbbb', C = 'cccccccccccc';
const snapshot = { version: 1,
  drafts: [[B, 'old B ' + 'y'.repeat(380000)],
           [C, 'old C ' + 'x'.repeat(380000)]],
  draftVersions: [['main', B, 1000, 'w1'],
                  ['main', C, 2000, 'w1']],
  pending: [[null, 'pending-1111', 'submitted one ' + 'p'.repeat(90000), {}, 'main'],
            [null, 'pending-2222', 'submitted two ' + 'q'.repeat(90000), {}, 'main']] };
localStorage.setItem(key, JSON.stringify(snapshot));
m.initDraftRecovery('beginner');
const saved = m.savePendingSubmittedDraft(
  null, 'pending-3333', 'submitted three ' + 'r'.repeat(90000), {}, 'main');
const first = m.readPendingSubmittedDraft(null, 'pending-1111');
const third = m.readPendingSubmittedDraft(null, 'pending-3333');
const drafts = m.readRecoverableDrafts();
console.log(JSON.stringify({ saved,
  first: first?.text?.slice(0, 13) || null,
  third: third?.text?.slice(0, 15) || null,
  ids: drafts.map(([id]) => id) }));
""")
    assert result["saved"] is True, result
    assert result["first"] == "submitted one", result
    assert result["third"] == "submitted three", result
    assert result["ids"], result  # never none


