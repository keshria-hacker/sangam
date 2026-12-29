"""RBA-B: beginner journeys, fresh variants beyond RAZ-B/judge.

Reproduced first on 00ebb0a37:
- Small/fullwidth paste wraps (﹁value﹂ / ﹃value﹄ /
  ＂value＂ / ＇value＇ / ｀value｀ / ＜value＞ / ﹤value﹥,
  copied from documents and phone keyboards) still refused
  or saved as part of the value on beginner surfaces
  (forgot/reset code, setup/provider key, gateway address,
  folder, one-time code), whole-label forms included;
  username/pair already read them via NFKC and stay pinned.
  A double-brace folder paste ({{/path}}) also refused
  while ((/path)) / [[/path]] / <</path>> cleaned.
- Plain labels a beginner copies were not known labels:
  teacher/staff/library/exam/application/registration/
  enrollment id, application number/no, employee/customer/
  owner/admin/school/college/chosen/preferred/new/
  candidate/applicant/student username, login/registered/
  member/account/user email, display/screen/chat id,
  handle name (login); temporary/temp/one-time/security/
  verification/confirm/email/sms/mobile/phone/whatsapp/
  app/device/authenticator/2fa/mfa/backup/login/sign-in/
  access/entry/auth otp and current/valid/given/sent/
  received/message/text/verify/activation/invite/join pin
  (reset); team/workspace/project/software token (key);
  connection address/endpoint (gateway); public/allowed/
  approved/access/granted/class folder (folder, page
  mirror too); 2fa/device/auth/temporary/temp/one-time/
  backup/recovery/reset otp, device pin/code (one-time);
  tablet/desktop pin/code, second/other device
  code, paired otp, joining pin/code/otp, device pairing
  code, pair device code (pair).
- Draft never lost: duplicate draft rows for one chat ate
  the 32 cap and evicted a unique draft; a duplicate
  workspace-scope row overwrote the first row whole,
  losing its other drafts; duplicate pending rows ate the
  64 cap and duplicate interrupted rows ate the 32 cap,
  each pushing a unique submitted/interrupted prompt out.
- Settings search dead-ended on voter list, aadhaar
  download, pan correction, passport appointment, demat
  account, share trading, kisan credit card, abha card,
  jan aushadhi, blood donation, eye test, tiffin service,
  driver hire, restaurant/table booking, cake order,
  wedding/event planner, tent house, dj booking, barber,
  beauty parlour, home nurse, work from home, part time/
  data entry job, bank exam, ctet, agniveer, ncert, maths
  solution, physics notes, english grammar, computer
  course, homestay, dharamshala, char dham, kedarnath,
  vaishno devi, hajj, umrah, gurudwara, langar, zakat,
  donation, charity, ngo, old age home, maiya samman,
  ladki bahin, subhadra yojana, kanyashree, swasthya
  sathi, lakshmir bhandar.
- Show/Hide: Caps Lock toggled while the box was blurred
  left the note stale on clicking Show (shown when off,
  hidden when on) until the next key press; and keyboard
  activation of Show after tabbing out of the box with
  the caret at 0 jumped the caret to the end, like a
  never-focused box.

Invariants: cleaning only undoes the paste shape — wrong
keys/codes, non-http gateways and arbitrary sentences
still refuse on the cleaned value, a relative folder name
is never widened, cleaning runs before caps, the draft
caps keep unique newest rows (duplicates collapse), no
secret is stored in a draft or shown back, every password
box keeps the shared Show/Hide + Caps Lock helper.

Rejected with reasons: "session token:" stays out of key
labels (a session secret is not the provider key, like
"private key:"); "bank pin:" / "upi pin:" stay out (the
money PIN); "wifi code:" stays out of pair labels (the
router/WPS code); "computer code:" stays out from
RAW-B (names the machine, not the pairing); "school name:" / "account number:" /
"surname:" stay out of login labels (not the login name);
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
# RBA-B fresh wraps: small corner brackets and fullwidth /
# small quote and angle forms from documents/phone keyboards.
WRAPS = [("﹁", "﹂"), ("﹃", "﹄"), ("＂", "＂"),
         ("＇", "＇"), ("｀", "｀"), ("＜", "＞"),
         ("﹤", "﹥")]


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
    assert clean_username_paste("﹁username: beginner﹂") == "beginner"
    assert _clean_reset_code("﹃reset code: " + CODE + "﹄") == CODE
    assert _clean_reset_code("＂reset code: " + CODE + "＂") == CODE
    for label in ("teacher id", "staff id", "library id",
                  "exam id", "application id",
                  "registration id", "enrollment id",
                  "application number", "application no",
                  "employee username", "customer username",
                  "owner username", "admin username",
                  "school username", "college username",
                  "chosen username", "preferred username",
                  "new username", "candidate username",
                  "applicant username", "student username",
                  "login email", "registered email",
                  "member email", "account email",
                  "user email", "display id", "screen id",
                  "chat id", "handle name"):
        assert clean_username_paste(
            label + ": beginner") == "beginner", label
    assert clean_username_paste(
        "the school is beginner today") != "beginner"
    for label in ("school name", "account number", "surname"):
        assert clean_username_paste(
            label + ": beginner") != "beginner", label
    for label in ("temporary otp", "temp otp", "one-time otp",
                  "one time otp", "security otp",
                  "verification otp", "confirm otp",
                  "email otp", "sms otp", "mobile otp",
                  "phone otp", "whatsapp otp", "app otp",
                  "device otp", "authenticator otp", "2fa otp",
                  "mfa otp", "backup otp", "login otp",
                  "sign-in otp", "access otp", "entry otp",
                  "auth otp", "current pin", "valid pin",
                  "given pin", "sent pin", "received pin",
                  "message pin", "text pin", "verify pin",
                  "activation pin", "invite pin", "join pin"):
        assert _clean_reset_code(
            label + ": " + CODE) == CODE, label
    assert _clean_reset_code("temporary otp: wrong") == "wrong"
    assert _clean_reset_code("bank pin: " + CODE) != CODE
    # Page mirrors: fresh wraps + the new labels.
    user_clean = AUTH_JS.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"teacher|staff", r"application",
                   r"registered|member", r"\s+email", "﹁"):
        assert marker in user_clean, marker
    reset_clean = AUTH_JS.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in (r"temporary|temp", r"whatsapp",
                   r"current|valid", "﹁", "＂"):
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
    # Double-brace folder paste, like ((/path)) / [[/path]].
    assert clean_folder_path_input(
        "{{/home/me/docs}}") == "/home/me/docs"
    assert clean_folder_path_input(
        "{/home/me/docs}") == "/home/me/docs"
    for label in ("team token", "workspace token",
                  "project token", "software token"):
        assert clean(label + ": " + KEY) == KEY, label
    assert clean("﹁api key: " + KEY + "﹂") == KEY
    assert clean("the answer is " + KEY + " today") != KEY
    assert clean("private key: " + KEY) != KEY
    assert clean("session token: " + KEY) != KEY

    for label in ("connection address", "connection endpoint"):
        assert gw(label + ": " + ADDR) == ADDR, label
    assert gw("﹃gateway: " + ADDR + "﹄") == ADDR
    for bad in ("connection address: ftp://api.example.com/v1",
                "﹁ftp://api.example.com/v1﹂"):
        try:
            gw(bad)
        except ValueError as exc:
            assert "http://" in str(exc), exc
        else:
            raise AssertionError(f"{bad!r} was accepted")

    for label in ("public folder", "allowed folder",
                  "approved folder", "access folder",
                  "granted folder", "class folder"):
        assert clean_folder_path_input(
            label + ": /home/me/docs") == "/home/me/docs", label
    assert clean_folder_path_input(
        "﹁folder: /home/me/docs﹂") == "/home/me/docs"
    assert clean_folder_path_input(
        "﹁public folder: /home/me/docs﹂") == "/home/me/docs"
    # A relative name is never widened; whole-computer labels
    # stay refused as themselves.
    assert clean_folder_path_input("public folder: docs") == \
        "public folder: docs"
    assert clean_folder_path_input(
        "computer folder: /home/me/docs") != "/home/me/docs"
    page_clean = FOLDER_JS.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    for marker in (r"public\s+folder", r"allowed\s+folder",
                   r"granted\s+folder", "﹁", "['{', '}']"):
        assert marker in page_clean, marker
    assert "﹁" in FOLDER_JS  # RBA wraps beside QUOTE_PAIRS


def test_one_time_and_pair_fresh_wraps_labels():
    from backend.account_security import clean_pasted_code
    from backend.lan_pairing import clean_pair_code

    for opener, closer in WRAPS:
        assert clean_pasted_code(
            opener + "123456" + closer) == "123456", opener
        assert clean_pair_code(
            opener + "123456" + closer) == "123456", opener
    assert clean_pasted_code("﹁mobile pin: 123456﹂") == "123456"
    assert clean_pair_code("﹃pair pin: 123456﹄") == "123456"
    for label in ("2fa otp", "device otp", "auth otp",
                  "temporary otp", "temp otp", "one-time otp",
                  "one time otp", "backup otp", "recovery otp",
                  "reset otp", "device pin", "device code"):
        assert clean_pasted_code(
            label + ": 123456") == "123456", label
    for label in ("tablet code", "tablet pin",
                  "desktop code", "desktop pin",
                  "second device code", "other device code",
                  "paired otp", "joining code", "joining pin",
                  "joining otp", "device pairing code",
                  "pair device code"):
        assert clean_pair_code(
            label + ": 123456") == "123456", label
    assert clean_pasted_code("device otp: 123457") == "123457"
    assert clean_pair_code("tablet code: 123457") == "123457"
    # A money PIN label is never a login-code label, and the
    # router wifi code is not the Sangam pairing code.
    assert clean_pasted_code("bank pin: 123456") != "123456"
    assert clean_pasted_code("upi pin: 123456") != "123456"
    assert clean_pair_code("wifi code: 123456") != "123456"
    assert clean_pair_code("computer code: 123456") != "123456"


def test_cleaning_before_caps():
    from backend.schemas import AuthCredentialsIn, ProviderKeyIn
    from pydantic import ValidationError

    name = "b" * 64
    ok = AuthCredentialsIn(
        username="﹁teacher id: " + name + "﹂",
        password="correct horse battery")
    assert ok.username == name
    key = "k" * 495
    assert ProviderKeyIn(
        api_key="﹁team token: " + key + "﹂").api_key == key
    try:
        ProviderKeyIn(api_key="﹁" + "k" * 501 + "﹂")
    except ValidationError as exc:
        assert "too long" in str(exc), exc
    else:
        raise AssertionError("over-cap cleaned key was accepted")


def test_settings_search_plain_words():
    for terms in ("voter list aadhaar download pan correction "
                  "passport appointment",
                  "demat account share trading kisan credit "
                  "card abha card jan aushadhi blood donation "
                  "eye test",
                  "tiffin service driver hire restaurant "
                  "booking table booking cake order wedding "
                  "planner event planner tent house dj booking "
                  "barber beauty parlour home nurse",
                  "work from home part time job data entry job "
                  "bank exam ctet agniveer ncert maths solution "
                  "physics notes english grammar computer course",
                  "homestay dharamshala char dham kedarnath "
                  "vaishno devi hajj umrah gurudwara langar "
                  "zakat donation charity ngo old age home",
                  "maiya samman ladki bahin subhadra yojana "
                  "kanyashree swasthya sathi lakshmir bhandar"):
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


_TOGGLE_PRELUDE = """
const listeners = new Map();
const created = [];
function el(tag) {
  const e = { tag, children: [], dataset: {}, className: '',
    textContent: '', type: '', value: '', hidden: true,
    classList: { toggle(name, force) {
        if (name === 'hidden') e.hidden = Boolean(force);
      }, add(name) { if (name === 'hidden') e.hidden = true; },
      remove(name) { if (name === 'hidden') e.hidden = false; } },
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
function box() {
  listeners.clear(); created.length = 0;
  const input = el('input');
  input.type = 'password'; input.value = 'secret123';
  input.selectionStart = 0; input.selectionEnd = 0;
  input.selectionDirection = 'none'; input.scrollLeft = 0;
  let range = null;
  input.focus = () => { document.activeElement = input;
    listeners.get(input).focus?.(); };
  input.setSelectionRange = (s, e, d) => {
    range = [s, e, d || null]; };
  m.addPasswordShowHide(input);
  const btn = [...listeners.keys()].find((k) => k !== input
    && listeners.get(k).click);
  const note = created.find((e) => e.tag === 'p');
  return { input, btn, note, range: () => range };
}
"""


def test_show_hide_caps_note_fresh_on_show_click():
    # Caps Lock toggled while blurred: clicking Show read
    # the stale state, so the note showed when Caps was off
    # (and stayed hidden when on) until the next key press.
    result = _node(_TOGGLE_PRELUDE + """
function scenario(capsWhileTyping, capsAtShow) {
  const { input, btn, note } = box();
  document.activeElement = input;
  listeners.get(input).keydown(
    { getModifierState: () => capsWhileTyping });
  listeners.get(input).blur();
  const hiddenAfterBlur = note.hidden;
  // Caps toggled away from the box; Show click can read it.
  const ev = { getModifierState: () => capsAtShow };
  listeners.get(btn).pointerdown?.(ev);
  listeners.get(btn).click(ev);
  return { hiddenAfterBlur, hiddenAfterShow: note.hidden,
    type: input.type };
}
console.log(JSON.stringify({
  turnedOff: scenario(true, false),
  turnedOn: scenario(false, true) }));
""")
    assert result["turnedOff"] == {
        "hiddenAfterBlur": True, "hiddenAfterShow": True,
        "type": "text"}, result
    assert result["turnedOn"] == {
        "hiddenAfterBlur": True, "hiddenAfterShow": False,
        "type": "text"}, result


def test_show_hide_keyboard_caret_at_zero_kept():
    # Tab out of the box (caret at 0) then keyboard-activate
    # Show: no mousedown/pointerdown, caret 0 read as
    # never-focused and jumped to the end.
    result = _node(_TOGGLE_PRELUDE + """
const tabbed = box();
document.activeElement = tabbed.input;
listeners.get(tabbed.input).blur();
document.activeElement = tabbed.btn;
listeners.get(tabbed.btn).click(
  { getModifierState: () => false });
const never = box();
document.activeElement = never.btn;
listeners.get(never.btn).click(
  { getModifierState: () => false });
console.log(JSON.stringify({
  tabbed: tabbed.range(), never: never.range() }));
""")
    assert result["tabbed"] == [0, 0, "none"], result
    # Never focused: caret at the end (RAY-B).
    assert result["never"] == [9, 9, None], result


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


def test_draft_duplicate_rows_do_not_eat_cap():
    # A duplicate row for the newest draft ate the 32 cap,
    # so the oldest unique draft evicted though only 32
    # unique drafts existed.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa';
const drafts = [[A, 'NEWEST typed words']];
const draftVersions = [['main', A, 99999, 'w1']];
for (let i = 0; i < 31; i += 1) {
  const id = String(i).padStart(12, '0');
  drafts.push([id, 'old ' + i]);
  draftVersions.push(['main', id, 100 + i, 'w1']);
}
drafts.push([A, 'NEWEST typed words']);
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts, draftVersions }));
m.initDraftRecovery('beginner');
const read = m.readRecoverableDrafts();
console.log(JSON.stringify({ count: read.length,
  newestOnce: read.filter(([id]) => id === A).length,
  oldestKept: read.some(([, t]) => t === 'old 0') }));
""")
    assert result == {"count": 32, "newestOnce": 1,
                      "oldestKept": True}, result


def test_draft_duplicate_workspace_scope_rows_merge():
    # Two rows for one workspace scope: the second row
    # overwrote the first whole, losing a draft only the
    # first row held.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb';
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [],
    workspaces: [
      ['chat-workspace-1', A,
        [[A, 'ws words'], [B, 'only in first row']]],
      ['chat-workspace-1', A, [[A, 'ws words']]]],
    draftVersions: [
      ['ws:chat-workspace-1:' + A, A, 200, 'w1'],
      ['ws:chat-workspace-1:' + A, B, 100, 'w1']] }));
m.initDraftRecovery('beginner');
const read = m.readWorkspaceDrafts('chat-workspace-1', A);
console.log(JSON.stringify(
  { texts: read.map(([, t]) => t).sort() }));
""")
    assert result["texts"] == [
        "only in first row", "ws words"], result


def test_draft_duplicate_pending_rows_do_not_eat_cap():
    # 64 duplicate pending rows ate the 64 cap on read-back
    # and pushed a unique submitted prompt out.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa';
const pending = [[A, 'unique-pending-1', 'unique words',
  {}, 'main']];
for (let i = 0; i < 64; i += 1) {
  pending.push([A, 'duplicate-pending-1', 'dup words',
    {}, 'main']);
}
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [], pending }));
m.initDraftRecovery('beginner');
const read = m.readPendingSubmittedDraft(
  A, 'unique-pending-1');
console.log(JSON.stringify({ text: read?.text || null }));
""")
    assert result["text"] == "unique words", result


def test_draft_duplicate_interrupted_rows_do_not_eat_cap():
    # 32 duplicate interrupted rows ate the 32 cap on
    # read-back and pushed a unique interrupted reply out.
    result = _node(_DRAFT_PRELUDE + """
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb';
const snap = (word) => ({ prompt: word, partial: 'part',
  modelId: 'm1', baseLength: 1,
  recovery: { content: word }, tabId: null });
const interrupted = [[A, snap('unique words')]];
for (let i = 0; i < 32; i += 1) {
  interrupted.push([B, snap('dup words')]);
}
localStorage.setItem(key, JSON.stringify(
  { version: 1, drafts: [], interrupted }));
m.initDraftRecovery('beginner');
const read = m.readInterruptedReply(A);
console.log(JSON.stringify(
  { prompt: read?.prompt || null }));
""")
    assert result["prompt"] == "unique words", result
