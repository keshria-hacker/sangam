"""RAY-B: beginner journeys, fresh variants beyond RAX-B/judge.

Reproduced first on fcdc41a42:
- Ornament/white/quill wrapping (❰value❱ / ❴value❵ /
  ⦃value⦄ / ⦅value⦆ / ⁅value⁆, copied from note apps and
  decorated documents) still refused or saved as part of
  the value on every beginner surface (login username,
  forgot/reset code, setup/provider key, gateway address,
  folder, one-time code, pair code), page mirrors and
  whole-label forms included.
- Plain labels a beginner copies were not known labels:
  "author/writer/patient/vendor/seller/manager/short/
  given/nick name:" (login), "temp code:" / "fresh code:"
  (reset), "chat/bot/agent/llm/gateway/server/cloud
  token:" (key), "agent/bot/cloud/remote address/
  endpoint/url:" (gateway), "audio/notes/book(s)/exam/
  family/file folder:" (folder, page mirror too),
  "mobile/phone/access/entry/account pin:" (one-time),
  "pair pin:" / "sync pin:" / "sync code:" (pair).
- Draft never lost: the write-side version/tombstone caps
  sliced the last 128 rows, so a newest-at-front workspace
  version (or tombstone) was dropped on the next save —
  its draft then counted as age 0 and evicted first, or a
  sent draft could be resurrected by a stale tab. The
  read-back cap already kept the newest (RAW-B); the
  write paths did not.
- Settings search dead-ended on train timing, broadband/
  dth recharge, carpenter, ipl score, english speaking,
  essay writing, bus/metro timing, weather/news today,
  shubh muhurat, labour card, e shram.
- Show/Hide at 390px: in compact density the box reserved
  only 57px for the 64px Show/Hide button, so the last
  characters of a password/key hid under the button; and
  tapping Show before ever tapping the box put the caret
  at position 0, so the next typed characters prepended
  and mangled the secret's order.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences
still refuse on the cleaned value, a relative folder name
is never widened, cleaning runs before caps, the draft
caps keep the newest rows wherever they sit, no secret is
stored in a draft or shown back, every password box keeps
the shared Show/Hide + Caps Lock helper.

Rejected with reasons: "bank pin:" / "upi pin:" stay out
(names the money PIN, not the login code); "computer
folder:" stays refused from RAW-B.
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
# RAY-B fresh wraps: heavy angle ornament, curly ornament,
# white curly, white parenthesis, square bracket with quill.
WRAPS = [("❰", "❱"), ("❴", "❵"), ("⦃", "⦄"),
         ("⦅", "⦆"), ("⁅", "⁆")]


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


AUTH_JS = _read("features/auth/auth.js")
FOLDER_JS = _read("features/settings/folder_grants.js")
SETTINGS_PAGE = _read("features/settings/settings_page.js")
TOGGLE_JS = _read("shared/password_toggle.js")
STYLE_CSS = (_ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")


def test_username_and_reset_fresh_wraps_labels():
    from backend.auth import _clean_reset_code
    from backend.schemas import clean_username_paste

    for opener, closer in WRAPS:
        assert clean_username_paste(
            opener + "beginner" + closer) == "beginner", opener
        assert _clean_reset_code(opener + CODE + closer) == CODE, opener
    assert clean_username_paste("❰username: beginner❱") == "beginner"
    assert _clean_reset_code("❴reset code: " + CODE + "❵") == CODE
    for shape in ("author name: beginner",
                  "writer name: beginner",
                  "patient name: beginner",
                  "vendor name: beginner",
                  "seller name: beginner",
                  "manager name: beginner",
                  "short name: beginner",
                  "given name: beginner",
                  "nick name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the author is beginner today") != "beginner"
    for shape in ("temp code: " + CODE,
                  "fresh code: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("temp code: wrong") == "wrong"
    # Page mirrors: fresh wraps + the new labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"(?:author|writer", r"nick)\s+name", "❰", "⦃"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in (r"temp\s+code", r"fresh\s+code", "❰", "⦃"):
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
    for shape in ("chat token: " + KEY,
                  "bot token: " + KEY,
                  "agent token: " + KEY,
                  "llm token: " + KEY,
                  "gateway token: " + KEY,
                  "server token: " + KEY,
                  "cloud token: " + KEY,
                  "❰api key: " + KEY + "❱"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY
    assert clean("private key: " + KEY) != KEY

    for shape in ("agent address: " + ADDR,
                  "agent endpoint: " + ADDR,
                  "agent url: " + ADDR,
                  "bot address: " + ADDR,
                  "bot endpoint: " + ADDR,
                  "cloud address: " + ADDR,
                  "cloud endpoint: " + ADDR,
                  "cloud url: " + ADDR,
                  "remote address: " + ADDR,
                  "remote endpoint: " + ADDR,
                  "❴gateway: " + ADDR + "❵"):
        assert gw(shape) == ADDR, shape
    for bad in ("agent address: ftp://api.example.com/v1",
                "❰ftp://api.example.com/v1❱"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for shape in ("audio folder: /home/me/docs",
                  "notes folder: /home/me/docs",
                  "book folder: /home/me/docs",
                  "books folder: /home/me/docs",
                  "exam folder: /home/me/docs",
                  "family folder: /home/me/docs",
                  "file folder: /home/me/docs",
                  "❰folder: /home/me/docs❱",
                  "❴audio folder: /home/me/docs❵"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened; whole-computer labels
    # stay refused as themselves.
    assert clean_folder_path_input("audio folder: docs") == \
        "audio folder: docs"
    assert clean_folder_path_input(
        "computer folder: /home/me/docs") != "/home/me/docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"audio\s+folder", r"exam\s+folder",
                   r"family\s+folder", "❰"):
        assert marker in page_clean, marker
    assert "❴" in FOLDER_JS  # RAY wraps beside QUOTE_PAIRS


def test_one_time_and_pair_fresh_wraps_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(
            opener + "123456" + closer) == "123456", opener
        assert clean_pair_code(
            opener + "123456" + closer) == "123456", opener
    assert clean_pasted_code("❰mobile pin: 123456❱") == "123456"
    assert clean_pair_code("❴pair pin: 123456❵") == "123456"
    for shape in ("mobile pin: 123456",
                  "phone pin: 123456",
                  "access pin: 123456",
                  "entry pin: 123456",
                  "account pin: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("pair pin: 123456",
                  "sync pin: 123456",
                  "sync code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("mobile pin: 123457") == "123457"
    assert clean_pair_code("pair pin: 123457") == "123457"
    # A money PIN label is never a login-code label.
    assert clean_pasted_code("bank pin: 123456") != "123456"
    assert clean_pasted_code("upi pin: 123456") != "123456"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    name = "b" * 64
    ok = AuthCredentialsIn(
        username="❰author name: " + name + "❱",
        password="correct horse battery")
    assert ok.username == name
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="❴chat token: " + key + "❵").api_key == key
    try:
        ProviderKeyIn(api_key="❰" + "k" * 501 + "❱")
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    for terms in ("train timing", "broadband recharge",
                  "dth recharge", "carpenter", "ipl score",
                  "english speaking", "essay writing",
                  "bus timing", "metro timing",
                  "weather today", "news today",
                  "shubh muhurat", "labour card", "e shram"):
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
    # RAY-B 390px: compact density reserved 57px for the
    # 64px toggle — the secret's last characters hid under
    # Show/Hide. The reserve never drops below the button.
    wrap_rule = STYLE_CSS.split(".auth-pw-wrap>input{")[1].split("}")[0]
    assert "padding-right:var(--password-clearance)" in wrap_rule
    clearance = STYLE_CSS.split("--password-clearance:")[1].split(";")[0]
    assert "max(" in clearance and "72px" in clearance


def _node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_show_hide_caret_when_box_never_tapped():
    # Tapping Show first (390px) put the caret at 0; typing
    # then prepended and mangled the secret. Never-focused
    # means caret at the end; a real selection is kept.
    result = _node("""
const listeners = new Map();
function el(tag) {
  return { tag, children: [], dataset: {}, className: '',
    textContent: '', type: '', value: '',
    classList: { toggle() {}, add() {}, remove() {} },
    setAttribute() {}, append(...kids) { this.children.push(...kids); },
    after() {}, replaceWith() {},
    addEventListener(name, fn) {
      if (!listeners.has(this)) listeners.set(this, {});
      listeners.get(this)[name] = fn;
    } };
}
globalThis.document = { activeElement: null,
  createElement: (tag) => el(tag) };
const m = await import(
  './mainfiles/frontend/js/shared/password_toggle.js');
function scenario(focused) {
  listeners.clear();
  const input = el('input');
  input.type = 'password'; input.value = 'secret123';
  input.selectionStart = focused ? 2 : 0;
  input.selectionEnd = focused ? 5 : 0;
  input.selectionDirection = focused ? 'backward' : 'none';
  input.scrollLeft = 0;
  let range = null;
  input.focus = () => { document.activeElement = input; };
  input.setSelectionRange = (s, e, d) => { range = [s, e, d || null]; };
  document.activeElement = focused ? input : el('body');
  m.addPasswordShowHide(input);
  const wrap = null;
  // The button is the wrap's second child; find it via the
  // listeners registry (only button + input register).
  const btn = [...listeners.keys()].find((k) => k !== input
    && listeners.get(k).click);
  listeners.get(btn).mousedown?.({ preventDefault() {} });
  listeners.get(btn).click();
  return { type: input.type, range };
}
console.log(JSON.stringify({
  never: scenario(false), focused: scenario(true) }));
""")
    assert result["never"]["type"] == "text", result
    assert result["never"]["range"] == [9, 9, None], result
    assert result["focused"]["range"] == [2, 5, "backward"], result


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


def test_draft_version_cap_keeps_newest_at_front():
    # Write-side slice(-128) dropped a newest-at-front
    # workspace version on the next main save; its draft
    # then counted as age 0 and evicted first.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb';
const workspaces = [['chat-workspace-1', A,
  [[A, 'NEWEST typed words']]]];
const draftVersions = [['ws:chat-workspace-1:' + A, A, 99999, 'w1']];
for (let i = 0; i < 63; i += 1) {
  const id = String(i).padStart(12, '0');
  workspaces.push(['chat-workspace-1', id, [[id, 'old ' + i]]]);
  draftVersions.push(
    ['ws:chat-workspace-1:' + id, id, 100 + i, 'w1'],
    ['ws:chat-workspace-1:' + id, id, 200 + i, 'w1']);
}
draftVersions.push(['main', B, 300, 'w1']);
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [[B, 'main words']],
    workspaces, draftVersions }));
m.initDraftRecovery('beginner');
const saved = m.saveRecoverableDrafts(
  [[B, 'main words'], ['cccccccccccc', 'typed now']]);
const stored = JSON.parse(localStorage.getItem(key));
console.log(JSON.stringify({ saved,
  newestKept: (stored.draftVersions || [])
    .some(([, , t]) => t === 99999),
  versionCount: (stored.draftVersions || []).length,
  drafts: m.readWorkspaceDrafts('chat-workspace-1', A) }));
""")
    assert result["saved"] is True, result
    assert result["newestKept"] is True, result
    assert result["versionCount"] <= 128, result
    assert result["drafts"] == [["aaaaaaaaaaaa",
                                  "NEWEST typed words"]], result


def test_draft_tombstone_cap_keeps_newest_at_front():
    # Same slice on tombstones: dropping the newest
    # tombstone lets a stale tab resurrect sent words.
    result = _node(_DRAFT_PRELUDE + """
const B = 'bbbbbbbbbbbb';
const draftTombstones = [['ws:chat-workspace-1:aaaaaaaaaaaa',
  'aaaaaaaaaaaa', 99999, 'w1']];
for (let i = 0; i < 127; i += 1) {
  const id = String(i).padStart(12, '0');
  draftTombstones.push(
    ['ws:chat-workspace-1:' + id, id, 100 + i, 'w1']);
}
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [[B, 'main words']],
    draftVersions: [['main', B, 300, 'w1']],
    draftTombstones }));
m.initDraftRecovery('beginner');
const saved = m.saveRecoverableDrafts([]);
const stored = JSON.parse(localStorage.getItem(key));
console.log(JSON.stringify({ saved,
  newestKept: (stored.draftTombstones || [])
    .some(([, , t]) => t === 99999),
  tombstoneCount: (stored.draftTombstones || []).length }));
""")
    assert result["saved"] is True, result
    assert result["newestKept"] is True, result
    assert result["tombstoneCount"] <= 128, result
