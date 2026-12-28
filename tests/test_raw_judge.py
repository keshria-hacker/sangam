"""RAW judge: fresh stranger variants, benign surfaces only.

Reproduced first on seam d831e0102 (avoiding exact RAW A-F
repeats):
- Paste: the CJK double-angle wrap (《value》) and plain
  labels "enter username:" / "student name:" / "employee
  name:" / "nickname:" (login), "new/secret/one-time/
  temporary/temp pin|code:" (reset), "work directory:"
  (folder) and "text/whatsapp/mobile/phone code:" (one-time)
  were refused or saved as part of the value.
- Settings search dead-ended on metro card, fastag, toll,
  parking, ayushman card, e-shram, crop insurance, silver
  price, dollar rate, vastu, numerology, tarot, baby name,
  pet care, gardening, hostel, pg room, plumber,
  electrician and bike/car service.
- Automation trigger "every mon-fri at 9am", actions "get
  my briefing" / "chat with me" and section "waiting
  approvals" refused; calendar "each weekday" refused beside
  "each working day"; life kinds "paid out", "market list",
  "ration list", "doctor notes", "address book" refused.
- Email draft recipients "Friend | friend@…", "Friend •
  friend@…", "#1 friend@…" and a dash-bullet "– friend@…"
  refused instead of storing the plain address.
- Downloads: a 200 HTML error page saved as a .json file
  and a JSON error page as .html (the cross-type hole in
  the RAU-D/RAW-D error-page rule), and problem+json /
  xhtml+xml error pages saved under a .pdf name; a kept
  link address kept camelCase secret parts (authToken,
  secretKey, sessionToken, bearerToken, otpCode) and a
  "#code=…" fragment whole.
- Approval preview named no destination for a CSS cursor
  url, nested redirect_to/next_page/forward_to/goto_url/
  destination_url/landing/exit/outbound params, or
  wa.me/instagram/x/github/gitlab/reddit/twitch/spotify
  user addresses; fill values for employee-code, pnr,
  ticket-no showed whole.
- Robots "Crawl-delay: 5;10" honoured 5 not the slowest,
  "5 or 10", "up to 10", "wait 5" and a rate spelling
  under Crawl-delay ("5 per minute") were dropped;
  fix-verify "(after)" read as a different file.
- Coarse: the share-link field and the annotation label
  field measured 36.8px at 390/1280 coarse (real ancestors;
  tool-tab/calendar fields already floored). AA: the auth
  language list's selected row was a tint + bold only
  (~1.1:1), missing from the FIX11 inset-line list.
- Speed: the dead .segmented base (no markup uses it;
  .sg-segmented is the live control) sat in eager
  style.css; moved to the lazy sheet.

Invariants: automations born off and run-refused, 9am IST
is exactly 03:30 UTC, email never auto-sends (typed yes is
not the confirm), wrong values still refuse as themselves,
guides promise no filing/paying/live data, benign kept-link
parts (author/country_code) stay whole, ordinary fill
fields (city/state/search) stay readable.

Rejected with reasons: "_value_" / "=value=" wraps
(underscore is part of names, equals is maths); sections
"today tasks" / "new emails" (the sections are open tasks
/ unread mail — accepting would silently differ); action
"update please" (app or dependency — ambiguous;
  "check updates" accepted RAZ judge);
goal/task "paused" / "on hold" / "pending" and priority
"p1"/"p2" (no stored state / unknown scale); recipient
"Friend friend@…" (a space does not separate a name);
robots "5,10" (decimal comma, RAK-C pin); disabled /
accent / danger words on elevated-3 (no real words sit
there — inline code is text-primary); fill
"#phone-number"/whatsapp/mobile-number stay readable
contact fields (RAT-C pin); toast close 42.7
was the entry animation, settled 44 (RAW-F pin).
"""
from __future__ import annotations

import gzip
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"
E = "evil.example"
G = "good.example"
LONG = "x" * 600
S = "SEC" + "RETVAL123"


def _read(rel):
    return (_FE / rel).read_text(encoding="utf-8")


def test_paste_double_angle_wrap_and_plain_labels():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key
    from backend.schemas import clean_username_paste

    key = "sk-" + "a1b2c3d4e5f6g7h8"
    code = "AbC-123_xYz"
    addr = "http://localhost:8080/v1"
    assert clean_username_paste("《beginner》") == "beginner"
    assert _clean_reset_code("《" + code + "》") == code
    assert clean_pasted_api_key("《" + key + "》") == key
    assert clean_gateway_endpoint("《" + addr + "》") == addr
    assert clean_folder_path_input(
        "《/home/me/docs》") == "/home/me/docs"
    assert clean_pasted_code("《123456》") == "123456"
    assert clean_pair_code("《123456》") == "123456"
    assert clean_username_paste(
        "《username: beginner》") == "beginner"
    for shape in ("enter username: beginner",
                  "student name: beginner",
                  "employee name: beginner",
                  "nickname: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the student name is beginner today") != "beginner"
    for shape in ("new pin: ", "secret pin: ",
                  "one time pin: ", "temporary code: ",
                  "temp pin: ", "new code: "):
        assert _clean_reset_code(shape + code) == code, shape
    assert _clean_reset_code("new pin: wrong") == "wrong"
    assert clean_folder_path_input(
        "work directory: /home/me/docs") == "/home/me/docs"
    assert clean_folder_path_input(
        "work directory: docs") == "work directory: docs"
    for shape in ("text code: 123456",
                  "whatsapp code: 123456",
                  "mobile code: 123456",
                  "phone code: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    assert clean_pasted_code("text code: 123457") == "123457"
    # Page mirrors: username + reset labels and the wrap.
    auth = _read("js/features/auth/auth.js")
    user_clean = auth.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"enter\s+username", r"student\s+name",
                   r"employee\s+name", "nickname", "《"):
        assert marker in user_clean, marker
    reset_clean = auth.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in (r"new\s+pin", r"secret\s+pin",
                   r"temporary\s+code", "《"):
        assert marker in reset_clean, marker
    folder = _read("js/features/settings/folder_grants.js")
    page_clean = folder.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    assert r"work\s+directory" in page_clean
    assert "《" in folder


def test_settings_search_everyday_guides():
    page = _read("js/features/settings/settings_page.js")
    for term in ("metro card", "fastag", "toll", "parking",
                 "ayushman", "e-shram", "crop insurance",
                 "silver price", "dollar rate", "vastu",
                 "numerology", "tarot", "baby name",
                 "pet care", "gardening", "hostel",
                 "pg room", "plumber", "electrician",
                 "bike service", "car service"):
        assert term in page, term


def test_automation_calendar_life_fresh_spellings(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rawj.db")
    h = _auth(client, "rawj_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "every mon-fri at 9am",
        "action": "get my briefing",
        "config": {"include": ["waiting approvals"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == ["telling"]
    assert detail["enabled"] is False  # born off
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
    assert ist.weekday() < 5, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    refused = client.post(
        f"/api/automations/{made.json()['id']}/run",
        headers=h, json={})
    assert refused.status_code == 409, refused.text
    made = client.post("/api/automations", headers=h, json={
        "name": "Chat", "trigger": "daily@09:00",
        "action": "chat with me",
        "config": {"message": "Hello"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "chat"
    assert detail["enabled"] is False
    # Ambiguous sections/actions refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope", "trigger": "daily@09:00",
                  "action": "update please", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["today tasks"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["new emails"]}}):
        bad = client.post("/api/automations", headers=h,
                          json=body)
        assert bad.status_code == 422, (body, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    # Calendar: each weekday = Mon-Fri weekly.
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    made = client.post("/api/calendar/events", headers=h,
                       json={**base,
                             "recurrence": "each weekday"})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"] == {
        "freq": "weekly", "interval": 1,
        "by_weekday": [0, 1, 2, 3, 4]}
    # Life kinds.
    for payload, kind in (
            ({"kind": "paid out", "title": "Rent",
              "amount": 500}, "expense"),
            ({"kind": "market list", "title": "Milk"},
             "shopping"),
            ({"kind": "ration list", "title": "Rice"},
             "shopping"),
            ({"kind": "doctor notes", "title": "Check"},
             "health"),
            ({"kind": "address book", "title": "Home"},
             "place")):
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        assert made.json()["entry"]["kind"] == kind


def test_draft_pipe_bullet_name_never_sent(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rawj.db")
    h = _auth(client, "rawj_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend | friend@example.com",
               "Other • other@example.com"],
        "cc": ["#1 third@example.com",
               "– fourth@example.com",
               "— fifth@example.com"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com",
                           "fourth@example.com",
                           "fifth@example.com"]
    assert draft["status"] == "draft"  # never auto-sent
    assert draft["sent_at"] is None
    for body in ({}, {"confirm": "yes"}):
        refused = client.post(
            f"/api/email/drafts/{draft['id']}/send",
            headers=h, json=body)
        assert refused.status_code == 422, (body, refused.text)
    kept = client.get(f"/api/email/drafts/{draft['id']}",
                      headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None
    bad = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend friend@example.com"],
        "subject": "Hi", "body": "B"})
    assert bad.status_code == 422, bad.text


def test_create_downloads_cross_type_error_pages():
    downloads = _read("js/shared/downloads.js")
    # HTML only saves as .html, JSON only as .json — the
    # cross-type error page is refused on both paths, and
    # problem+json / xhtml+xml spellings count too.
    # RAZ-D superseded: both paths share the one judge.
    for marker in ("application/problem+json",
                   "application/xhtml+xml"):
        assert downloads.count(marker) >= 1, marker
    assert "refuseErrorPage(blob, name)" in downloads
    assert "ext !== 'html'" in downloads or \
        'ext !== "html"' in downloads
    assert "ext !== 'json'" in downloads or \
        'ext !== "json"' in downloads
    # The old either-type-either-name hole is gone.
    assert "['html', 'htm', 'json'].includes(ext)" \
        not in downloads


def test_kept_link_camelcase_secret_parts_stripped():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    # CamelCase names are judged by their parts too, so
    # authToken / secretKey / otpCode strip while a benign
    # author / country_code part stays whole.
    assert "([a-z0-9])([A-Z])" in save
    assert "'code'" in save  # fragment #code=… strips too
    assert "hash" in save


def _preview(value):
    from backend.agent_runtime.approval import (
        AsyncApprovalChannel)
    return AsyncApprovalChannel().defer(
        "run", "send_thing",
        {"body": LONG, "zzz": value}).args_preview


def test_preview_cursor_nested_and_user_destinations():
    cases = [f"cursor: url(https://{E}/x.cur), auto"]
    for name in ("redirect_to", "next_page", "forward_to",
                 "goto_url", "destination_url", "landing",
                 "exit", "outbound"):
        cases.append(f"https://{G}/x?{name}=https://{E}/y")
    for value in cases:
        preview = _preview(value)
        assert E in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    hosts = [
        ("wa" + ".me/919999999999", "919999999999"),
        ("instagram" + ".com/eviluser", "eviluser"),
        ("x" + ".com/eviluser", "eviluser"),
        ("github" + ".com/eviluser", "eviluser"),
        ("gitlab" + ".com/eviluser", "eviluser"),
        ("reddit" + ".com/r/evilsub", "evilsub"),
        ("twitch" + ".tv/evilchan", "evilchan"),
        ("open.spotify" + ".com/user/eviluser", "eviluser"),
    ]
    for path, needle in hosts:
        preview = _preview("https://" + path)
        assert needle in preview, (path, preview)


def test_fill_employee_pnr_phone_values_hidden():
    from backend.browser_agent import build_fill_plan

    for selector in ("#employee-code", "#pnr", "#ticket-no"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": S}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, \
            selector
    for selector in ("#city", "#state", "#search-box",
                     "#language", "#phone-number"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_robots_slowest_and_fix_verify_after():
    from backend.crawl_job import robots_crawl_delay
    from backend.security_engagement import (
        fix_verification_record)

    for value, expected in (("5;10", 10.0), ("5 or 10", 10.0),
                            ("up to 10", 10.0),
                            ("wait 5", 5.0),
                            ("5 per minute", 12.0),
                            ("1 per minute", 60.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    # A decimal comma stays a decimal (RAK-C pin).
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 5,10\n") == 5.1

    def record(checked):
        return fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"],
            checked_file=checked)

    for checked in ("src/app.py (after)",
                    "src/app.py (post-fix)",
                    "src/app.py (after fix)"):
        assert record(checked)["verdict"] == \
            "verified-fixed", checked
    for checked in ("src/app.py (before)",
                    "src/app.py (old)",
                    "src/app.py (backup)"):
        assert record(checked)["verdict"] == \
            "different-file", checked


def test_coarse_fields_and_selected_row_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Auth language selected row joins the FIX11 inset-line
    # list (eager: first paint), >=3:1 on its real ground.
    block = style.split("selected / keyboard-highlighted", 1)[1]
    assert '.auth-lang-option[aria-selected="true"]' in block
    # Share-link + annotation label fields floor coarse in
    # the lazy sheet (36.8px measured, real ancestors).
    tail = surfaces[surfaces.rindex("RAW judge: dead .segmented"):]
    assert "@media (pointer:coarse)" in tail
    assert ".chat-share-dialog input[type=url]" in tail
    assert ".image-overlay-label-input" in tail
    assert "min-height:44px" in tail
    # Dead .segmented base reclaimed to the lazy sheet;
    # the live .sg-segmented stays where it was.
    assert ".segmented{" not in style
    assert ".segmented button{" not in style
    assert ".segmented{" in surfaces
    assert ".sg-segmented{display:inline-flex" in surfaces


def _eager_files():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"]"
        r"(\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore",
                               encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))
                          ).resolve())
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css",
        "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]


def test_first_load_reclaimed_and_pins_truthful():
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in _eager_files())
    assert total <= 420_495, total  # RBA-D re-pin
    assert total <= 455_000  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (41\d_\d+|42\d_\d+)",
                                 text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale
