"""RAZ-B: beginner journeys, fresh variants beyond RAY-B/judge.

Reproduced first on 560c9320e:
- Editorial half-bracket / double-parenthesis / white
  tortoise / turned-comma wrapping (⸢value⸣ / ⸤value⸥ /
  ⸨value⸩ / ⟬value⟭ / ❛value❜, copied from edited
  documents and note apps) still refused or saved as part
  of the value on every beginner surface (login username,
  forgot/reset code, setup/provider key, gateway address,
  folder, one-time code, pair code), page mirrors and
  whole-label forms included.
- Plain labels a beginner copies were not known labels:
  "portal/website/app/chat username:", "member/profile
  login:", "online id:", "account holder name:" (login),
  "latest/active/working/live code:", "latest/active
  pin:", "single-use code/pin:" (reset), "platform/
  website/online/digital/portal/account/user/member/
  customer token:" (key), "platform/portal/website/online
  address/endpoint/url:" + "app endpoint:" (gateway),
  "upload(s)/received/sent/important/recent/saved/secret/
  hidden folder:" (folder, page mirror too), "verify/
  call/voice/screen/secure pin:", "call/voice/screen/
  secure code:", "call/voice/secure otp:" (one-time),
  "join/lan pin/code/otp:", "add/new device code/pin:",
  "paired pin/code:" (pair).
- Draft never lost: duplicate version/tombstone rows for
  one draft (two tabs wrote the same scope) read back with
  the LAST row winning, so an older duplicate listed after
  the newest made the newest draft count as old and evict
  first, and a sent draft's tombstone read as older than
  the draft, letting a stale tab resurrect it. Duplicate
  rows also ate the 128-row cap, pushing a unique draft's
  only version row out.
- Settings search dead-ended on flight status, train
  ticket booking, death/degree certificate, police
  verification, consumer court, grievance, insurance
  claim, health/life/vehicle insurance, epf balance, pf
  withdrawal, uan, esic, gratuity, fd/rd calculator,
  first aid, snake/dog bite, mobile/laptop/fridge/tv
  repair, ro service, inverter, solar panel, laundry,
  dry cleaning, pest control, deep cleaning, cobbler,
  key maker.
- Show/Hide on touch (390px): only mousedown remembered
  whether the box was focused, so a tap on Show with the
  caret at position 0 read as never-focused and jumped
  the caret to the end; and the Caps Lock note only
  appeared after a key press, so the first capital was
  already typed before the warning showed — clicking
  into the box can read the state before typing.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences
still refuse on the cleaned value, a relative folder name
is never widened, cleaning runs before caps, the draft
caps keep the newest rows (duplicates collapse to their
newest), no secret is stored in a draft or shown back,
every password box keeps the shared Show/Hide + Caps
Lock helper.

Rejected with reasons: "bank pin:" / "upi pin:" stay out
(names the money PIN, not the login code); "wifi code:"
stays out of pair labels (the router/WPS code, not the
Sangam pairing code); "surname:" stays out of login
labels (the family name, not the login name, like
father/shop name in RAY judge); "computer folder:" stays
refused from RAW-B.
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
# RAZ-B fresh wraps: editorial top/bottom half brackets,
# double parentheses, white tortoise shell, turned comma.
WRAPS = [("⸢", "⸣"), ("⸤", "⸥"), ("⸨", "⸩"),
         ("⟬", "⟭"), ("❛", "❜")]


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
    assert clean_username_paste("⸢username: beginner⸣") == "beginner"
    assert _clean_reset_code("⸤reset code: " + CODE + "⸥") == CODE
    for shape in ("portal username: beginner",
                  "website username: beginner",
                  "app username: beginner",
                  "chat username: beginner",
                  "member login: beginner",
                  "profile login: beginner",
                  "online id: beginner",
                  "account holder name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the portal is beginner today") != "beginner"
    assert clean_username_paste("surname: beginner") != "beginner"
    for shape in ("latest code: " + CODE,
                  "active code: " + CODE,
                  "working code: " + CODE,
                  "live code: " + CODE,
                  "latest pin: " + CODE,
                  "active pin: " + CODE,
                  "single-use code: " + CODE,
                  "single use pin: " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    assert _clean_reset_code("latest code: wrong") == "wrong"
    # Page mirrors: fresh wraps + the new labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"portal|website", r"account\s+holder\s+name",
                   "⸢", "⟬"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in (r"latest|active|working|live", r"single[-\s]use", "⸢", "⟬"):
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
    for shape in ("platform token: " + KEY,
                  "website token: " + KEY,
                  "online token: " + KEY,
                  "digital token: " + KEY,
                  "portal token: " + KEY,
                  "account token: " + KEY,
                  "user token: " + KEY,
                  "member token: " + KEY,
                  "customer token: " + KEY,
                  "⸨api key: " + KEY + "⸩"):
        assert clean(shape) == KEY, shape
    assert clean("the answer is " + KEY + " today") != KEY
    assert clean("private key: " + KEY) != KEY

    for shape in ("platform address: " + ADDR,
                  "platform endpoint: " + ADDR,
                  "platform url: " + ADDR,
                  "portal address: " + ADDR,
                  "portal endpoint: " + ADDR,
                  "portal url: " + ADDR,
                  "website address: " + ADDR,
                  "website endpoint: " + ADDR,
                  "online address: " + ADDR,
                  "online endpoint: " + ADDR,
                  "online url: " + ADDR,
                  "app endpoint: " + ADDR,
                  "⟬gateway: " + ADDR + "⟭"):
        assert gw(shape) == ADDR, shape
    for bad in ("platform address: ftp://api.example.com/v1",
                "⸢ftp://api.example.com/v1⸣"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for shape in ("upload folder: /home/me/docs",
                  "uploads folder: /home/me/docs",
                  "received folder: /home/me/docs",
                  "sent folder: /home/me/docs",
                  "important folder: /home/me/docs",
                  "recent folder: /home/me/docs",
                  "saved folder: /home/me/docs",
                  "secret folder: /home/me/docs",
                  "hidden folder: /home/me/docs",
                  "❛folder: /home/me/docs❜",
                  "⸢upload folder: /home/me/docs⸣"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # A relative name is never widened; whole-computer labels
    # stay refused as themselves.
    assert clean_folder_path_input("upload folder: docs") == \
        "upload folder: docs"
    assert clean_folder_path_input(
        "computer folder: /home/me/docs") != "/home/me/docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"uploads?\s+folder", r"received\s+folder",
                   r"hidden\s+folder", "⸢"):
        assert marker in page_clean, marker
    assert "⟬" in FOLDER_JS  # RAZ wraps beside QUOTE_PAIRS


def test_one_time_and_pair_fresh_wraps_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(
            opener + "123456" + closer) == "123456", opener
        assert clean_pair_code(
            opener + "123456" + closer) == "123456", opener
    assert clean_pasted_code("⸢mobile pin: 123456⸣") == "123456"
    assert clean_pair_code("⸤pair pin: 123456⸥") == "123456"
    for shape in ("verify pin: 123456",
                  "call pin: 123456",
                  "voice pin: 123456",
                  "screen pin: 123456",
                  "secure pin: 123456",
                  "call code: 123456",
                  "voice code: 123456",
                  "screen code: 123456",
                  "secure code: 123456",
                  "call otp: 123456",
                  "voice otp: 123456",
                  "secure otp: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    for shape in ("join pin: 123456",
                  "join code: 123456",
                  "join otp: 123456",
                  "lan pin: 123456",
                  "lan code: 123456",
                  "lan otp: 123456",
                  "add device code: 123456",
                  "add device pin: 123456",
                  "new device code: 123456",
                  "new device pin: 123456",
                  "paired pin: 123456",
                  "paired code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("verify pin: 123457") == "123457"
    assert clean_pair_code("join pin: 123457") == "123457"
    # A money PIN label is never a login-code label, and the
    # router wifi code is not the Sangam pairing code.
    assert clean_pasted_code("bank pin: 123456") != "123456"
    assert clean_pasted_code("upi pin: 123456") != "123456"
    assert clean_pair_code("wifi code: 123456") != "123456"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    name = "b" * 64
    ok = AuthCredentialsIn(
        username="⸢portal username: " + name + "⸣",
        password="correct horse battery")
    assert ok.username == name
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="⸤platform token: " + key + "⸥").api_key == key
    try:
        ProviderKeyIn(api_key="⸢" + "k" * 501 + "⸣")
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    for terms in ("flight status train ticket booking",
                  "death certificate degree certificate "
                  "police verification consumer court grievance",
                  "insurance claim health insurance "
                  "life insurance vehicle insurance",
                  "epf balance pf withdrawal uan esic "
                  "gratuity fd calculator rd calculator",
                  "first aid snake bite dog bite",
                  "mobile repair laptop repair fridge repair "
                  "tv repair ro service inverter solar panel",
                  "laundry dry cleaning pest control "
                  "deep cleaning cobbler key maker"):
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
    # RAW-B caret + RAX-B direction/scroll/caps-note restore
    # + RAY-B never-tapped caret at end.
    assert "selectionStart" in TOGGLE_JS
    assert "setSelectionRange" in TOGGLE_JS
    assert "selectionDirection" in TOGGLE_JS
    assert "scrollLeft" in TOGGLE_JS
    assert "capsOn" in TOGGLE_JS
    assert "boxWasFocused" in TOGGLE_JS
    for box in ("authPassword", "authConfirmPassword",
                "authResetPassword", "authResetConfirm"):
        assert box in AUTH_JS, box


def _node(script: str) -> dict:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_show_hide_touch_caret_and_caps_before_typing():
    # Touch tap on Show (no mousedown) with caret at 0
    # jumped the caret to the end; Caps Lock warned only
    # after the first capital was already typed.
    result = _node("""
const listeners = new Map();
function el(tag) {
  return { tag, children: [], dataset: {}, className: '',
    textContent: '', type: '', value: '', hidden: true,
    classList: { toggle(name, force) {
        if (name === 'hidden') this.owner.hidden = Boolean(force);
      }, add() {}, remove() {} },
    setAttribute() {},
    append(...kids) { this.children.push(...kids); },
    after() {}, replaceWith() {},
    addEventListener(name, fn) {
      if (!listeners.has(this)) listeners.set(this, {});
      listeners.get(this)[name] = fn;
    } };
}
globalThis.document = { activeElement: null,
  createElement: (tag) => { const e = el(tag);
    e.classList.owner = e; return e; } };
const m = await import(
  './mainfiles/frontend/js/shared/password_toggle.js');
function scenario(focused) {
  listeners.clear();
  const input = el('input'); input.classList.owner = input;
  input.type = 'password'; input.value = 'secret123';
  input.selectionStart = 0; input.selectionEnd = 0;
  input.selectionDirection = 'none'; input.scrollLeft = 0;
  let range = null;
  input.focus = () => { document.activeElement = input; };
  input.setSelectionRange = (s, e, d) => { range = [s, e, d || null]; };
  document.activeElement = focused ? input : el('body');
  m.addPasswordShowHide(input);
  const btn = [...listeners.keys()].find((k) => k !== input
    && listeners.get(k).click);
  // Touch: pointerdown fires, mousedown may not.
  listeners.get(btn).pointerdown?.({});
  listeners.get(btn).click();
  return { type: input.type, range };
}
const focused = scenario(true);
const never = scenario(false);
console.log(JSON.stringify({ focused, never }));
""")
    assert result["focused"]["type"] == "text", result
    # Caret at 0 was real (box focused, touch tap): kept.
    assert result["focused"]["range"] == [0, 0, "none"], result
    # Never focused: caret at the end (RAY-B).
    assert result["never"]["range"] == [9, 9, None], result


def test_caps_note_shows_on_click_before_typing():
    result = _node("""
const listeners = new Map();
const created = [];
function el(tag) {
  const e = { tag, children: [], dataset: {}, className: '',
    textContent: '', type: '', value: '', hidden: true,
    classList: { toggle(name, force) {
        if (name === 'hidden') e.hidden = Boolean(force);
      }, add() {}, remove() {} },
    setAttribute() {},
    append(...kids) { e.children.push(...kids); },
    after() {}, replaceWith() {},
    addEventListener(name, fn) {
      if (!listeners.has(e)) listeners.set(e, {});
      listeners.get(e)[name] = fn;
    } };
  return e;
}
globalThis.document = { activeElement: null,
  createElement: (tag) => { const e = el(tag);
    created.push(e); return e; } };
const m = await import(
  './mainfiles/frontend/js/shared/password_toggle.js');
const input = el('input');
input.type = 'password'; input.value = '';
input.focus = () => { document.activeElement = input; };
m.addPasswordShowHide(input);
const note = created.find((e) => e.tag === 'p');
const before = note.hidden;
listeners.get(input).click?.(
  { getModifierState: (k) => k === 'CapsLock' });
const shownOnClick = note.hidden;
listeners.get(input).click?.(
  { getModifierState: () => false });
console.log(JSON.stringify(
  { before, shownOnClick, afterOff: note.hidden }));
""")
    assert result == {"before": True, "shownOnClick": False,
                      "afterOff": True}, result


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


def test_draft_duplicate_version_rows_keep_newest():
    # Duplicate version rows for the newest draft, older
    # duplicate listed last: last-row-wins read its age as
    # 50, so the over-cap read-back evicted the newest
    # words first. Duplicates also ate the 128 cap.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa';
const drafts = [[A, 'NEWEST typed words']];
const draftVersions = [['main', A, 99999, 'w1']];
for (let i = 0; i < 32; i += 1) {
  const id = String(i).padStart(12, '0');
  drafts.push([id, 'old ' + i]);
  draftVersions.push(['main', id, 100 + i, 'w1']);
}
draftVersions.push(['main', A, 50, 'w2']);
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts, draftVersions }));
m.initDraftRecovery('beginner');
const read = m.readRecoverableDrafts();
console.log(JSON.stringify({ count: read.length,
  newestKept: read.some(([id]) => id === A),
  oldestKept: read.some(([, t]) => t === 'old 0') }));
""")
    assert result["count"] == 32, result
    assert result["newestKept"] is True, result
    assert result["oldestKept"] is False, result


def test_draft_cap_duplicates_do_not_push_out_unique():
    # 130 duplicate rows for one workspace draft ate the
    # 128 cap on the next save and pushed another draft's
    # only version row out (its draft then counted age 0).
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb';
const draftVersions = [['ws:chat-workspace-1:' + B, B, 1500, 'w1']];
for (let i = 0; i < 130; i += 1) {
  draftVersions.push(
    ['ws:chat-workspace-1:' + A, A, 2000 + i, 'w1']);
}
draftVersions.push(['main', B, 300, 'w1']);
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [[B, 'main words']],
    workspaces: [['chat-workspace-1', A, [[A, 'ws words']]],
      ['chat-workspace-1', B, [[B, 'unique words']]]],
    draftVersions }));
m.initDraftRecovery('beginner');
const saved = m.saveRecoverableDrafts([[B, 'main words']]);
const stored = JSON.parse(localStorage.getItem(key));
console.log(JSON.stringify({ saved,
  uniqueKept: (stored.draftVersions || [])
    .some(([, , t]) => t === 1500),
  versionCount: (stored.draftVersions || []).length }));
""")
    assert result["saved"] is True, result
    assert result["uniqueKept"] is True, result
    assert result["versionCount"] <= 128, result


def test_draft_duplicate_tombstone_rows_keep_newest():
    # Duplicate tombstone rows, older listed last: the sent
    # draft's tombstone read as older than the draft, so a
    # stale tab's unchanged copy was kept (resurrected).
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb';
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [[A, 'sent words'], [B, 'kept words']],
    draftVersions: [['main', A, 100, 'w1'],
      ['main', B, 200, 'w1']],
    draftTombstones: [['main', A, 99999, 'w2'],
      ['main', A, 50, 'w1']] }));
m.initDraftRecovery('beginner');
const saved = m.saveRecoverableDrafts(
  [[A, 'sent words'], [B, 'kept words']]);
const stored = JSON.parse(localStorage.getItem(key));
console.log(JSON.stringify({ saved,
  drafts: (stored.drafts || []).map(([id]) => id) }));
""")
    assert result["saved"] is True, result
    assert result["drafts"] == ["bbbbbbbbbbbb"], result
