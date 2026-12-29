"""Round AN independent judge — fresh variants beyond lanes A-F.

Breaks reproduced before fixing (local/mock only):
- Dynamic tools: evacuate/demolish/repossess/impound/layoff,
  tip waiter, bet/gamble, reset branch, start/end stream,
  mute chat, reschedule flight, warranty claim, file complaint
  and sign petition ran unasked; status views of two-token acts
  (renew_passport_status, deport_person_status, ...) asked
  although they only read.
- Shell/code: helm delete, vercel remove, netlify sites:delete,
  vultr/hcloud delete, gpg --delete-keys; write_text /
  writeFileSync / open(...,'w').write and bare smtp.sendmail
  ran unasked.
- Browser/computer labels Demolish building / Return item /
  Sign petition / Agree and continue needed no review;
  remote/spyware apps (ScreenConnect, BeyondTrust, Kaseya,
  Jump Desktop, Remmina, VNC Connect, MeshCentral, Moonlight,
  AirDroid, Scrcpy, Spyrix, Hoverwatch, KidsGuard, FamiSafe,
  Keylogger) opened unrefused.
- Approval preview hid a markdown-link and a <url|label>
  destination; fill plan showed national-insurance and UPI id;
  robots CrawlDelay camel spelling dropped; tracker hosts
  drift/crisp/tawk/intercomcdn/zdassets/heap/pinterest/
  linkedin still loaded.
- MCP: dob query key, VIRTUAL_ENV/JAVA_HOME/MAVEN_OPTS/
  GRADLE_OPTS/RUSTFLAGS/CFLAGS/PERL5LIB/RUBYLIB env, and
  dob/routing/sort/swift/maiden/security-answer display.
  Secret-file predicate read identity/financial/medical
  documents and backup/database files whole.
- A PAT read config-audit, archive-review and the abstention/
  improvement ledgers, and deleted an eval case; a paired
  phone deleted an eval case. Restore revived auto web
  search, pixel-RAG, voice auto-speak and voice auto-send.
- Beginner paste: reset-code hyphen label, quote/arrow list
  shapes, ID:/My username is, My API key is / Access key,
  API endpoint/Host gateway, Location folder, <code>/PIN:/
  Passcode:/trailing comma codes refused exact values.
  Settings search dead-ended on focus/reading mode, eye
  comfort, cursor size, transparency, ringtone, power saver,
  storage/file permission, blocklist/allowlist, dictionary,
  stopwatch.
- Design-guide export edited while fetching said a plain
  "downloaded"; email category PERSONAL silently emptied
  (life kind already reads any case); surfaces.css sub-44
  coarse targets beat the eager 44px floors (sheet tab,
  outline item, poster layer, slide thumb, calendar more).

Rejected after probing, with reason: fix-verify wraps and
batch canonical spellings already match/dedupe; SSRF special
registries (192.31.196/192.175.48) are public anycast;
memory/audit PAT read is pinned ordinary; automation create
by PAT stays a disabled draft (fix13 pin); webSearchEnabled
is default-on opt-out, not an opt-in consent to quarantine;
offset timezone for a recurring schedule is DST-ambiguous
(calendar one-off offsets still read); folder name case is
server-exact (INBOX != inbox), only the category enum
normalises; Qustodio/Bark/Net Nanny/Covenant Eyes are
family-safety apps, not spyware; disabled primary text at
.75 keeps AA; "calculator"-class words are not settings.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


# --- dynamic floor + status views ------------------------------------

def test_dynamic_fresh_verbs_and_status_views():
    from backend.effect_kernel import classify_tool_effect

    for name in (
            "evacuate_building", "demolish_building",
            "repossess_car", "impound_vehicle", "layoff_staff",
            "tip_waiter", "bet_money", "gamble_money",
            "reset_branch", "start_stream", "end_stream",
            "mute_chat", "reschedule_flight", "warranty_claim",
            "file_complaint", "sign_petition"):
        assert classify_tool_effect(name, {}) is not None, name
    # A status view only reads, even of a two-token act.
    for name in (
            "renew_passport_status", "deport_person_status",
            "garnish_wages_status", "levy_tax_status",
            "seize_asset_status", "expel_student_status",
            "fire_employee_status", "promote_employee_status",
            "issue_passport_status", "file_tax_return_status",
            "schedule_appointment_status", "passport_status",
            "payment_history"):
        assert classify_tool_effect(name, {}) is None, name
    # The acts themselves still ask.
    for name in ("renew_passport", "deport_person",
                 "issue_passport", "delete_history",
                 "cancel_subscription"):
        assert classify_tool_effect(name, {}) is not None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "helm delete rel", "vercel remove proj",
            "netlify sites:delete", "vultr-cli instance delete 1",
            "hcloud server delete 1", "gpg --delete-keys bob"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("helm list", "vercel list", "gpg --list-keys"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "pathlib.Path('x').write_text('y')",
            "Path('x').write_bytes(b'y')",
            "fs.writeFileSync('x','y')",
            "fs.appendFileSync('x','y')",
            "open('x','w').write('y')",
            "open('x','a').write('y')",
            "smtp.sendmail(a,b,msg)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete", "write"), code
    for code in ("open('x').read()", "Path('x').read_text()",
                 "fs.readFileSync('x')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


def test_browser_computer_fresh_labels_and_apps():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in ("Demolish building", "Return item",
                 "Sign petition", "Agree and continue",
                 "Evacuate building", "Lay off staff",
                 "Reschedule flight", "Mute chat"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
    for name in ("Demolition guide", "Return policy",
                 "Petition list", "Continue reading", "Next"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name
    for app in ("ScreenConnect", "BeyondTrust", "Bomgar",
                "Kaseya", "NinjaOne", "Atera", "Jump Desktop",
                "Remmina", "VNC Connect", "TigerVNC", "x11vnc",
                "DWService", "MeshCentral", "Moonlight",
                "AirDroid", "Scrcpy", "Vysor", "Spyrix",
                "Hoverwatch", "KidsGuard", "FamiSafe",
                "Keylogger"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "Qustodio", "Bark"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- defensive preview / fill / robots / tracker ---------------------

def test_preview_markdown_and_slack_destinations_visible():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    long = "x" * 600
    for value in ("[click](https://evil.example/x)",
                  "<https://evil.example/x|click>"):
        preview = AsyncApprovalChannel().defer(
            "run", "send_thing",
            {"body": long, "zzz": value}).args_preview
        assert "evil.example" in preview, value
        assert "Address(es)" in preview, value


def test_fill_national_insurance_and_upi_hidden():
    from backend.browser_agent import build_fill_plan

    for selector in ("#national-insurance", "#upi-id",
                     "#national-insurance-number", "#upi"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#national", "#insurance", "#coupon-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_robots_camel_delay_and_tracker_hosts():
    from backend.crawl_job import robots_crawl_delay

    assert robots_crawl_delay(
        "User-agent: *\nCrawlDelay: 5\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: soon\n") is None
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match
    hosts = ["js.driftt.com", "widget.drift.com",
             "client.crisp.chat", "embed.tawk.to",
             "js.intercomcdn.com", "static.zdassets.com",
             "cdn.heapanalytics.com", "analytics.pinterest.com",
             "s.pinimg.com", "dc.ads.linkedin.com",
             "analytics.reddit.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


# --- MCP / secret files ----------------------------------------------

def test_mcp_fresh_junk_and_display():
    import pytest
    from backend.mcp.client import MCPClient, MCPToolResult

    for kwargs in (
            {"url": "https://e.com/mcp?dob=x"},
            {"url": "https://e.com/mcp?date_of_birth=x"},
            {"command": ["srv"], "env": {"VIRTUAL_ENV": "/tmp"}},
            {"command": ["srv"], "env": {"JAVA_HOME": "/tmp"}},
            {"command": ["srv"], "env": {"MAVEN_OPTS": "x"}},
            {"command": ["srv"], "env": {"GRADLE_OPTS": "x"}},
            {"command": ["srv"], "env": {"RUSTFLAGS": "x"}},
            {"command": ["srv"], "env": {"CFLAGS": "x"}},
            {"command": ["srv"], "env": {"PERL5LIB": "/tmp"}},
            {"command": ["srv"], "env": {"RUBYLIB": "/tmp"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], env={"HOME": "/tmp"})
    for text, secret in (
            ("dob: 2000-01-01 end", "2000-01-01"),
            ("date of birth: 2000-01-01 end", "2000-01-01"),
            ("routing number: 021000021 end", "021000021"),
            ("sort code: 12-34-56 end", "12-34-56"),
            ("swift: DEUTDEFF end", "DEUTDEFF"),
            ("mother maiden name: Smith end", "Smith"),
            ("security answer: blue end", "blue")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("swift delivery guide", "routing guide",
                 "birthday party ideas"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_secret_identity_financial_medical_files():
    from backend.permission_policy import is_secret_file_path

    for path in ("aadhaar.txt", "pan-card.pdf", "passport.pdf",
                 "driving-licence.pdf", "bank-statement.pdf",
                 "salary-slip.pdf", "tax-return.pdf",
                 "medical-record.pdf", "prescription.pdf",
                 "insurance-policy.pdf", "will.pdf", "deed.pdf",
                 "id-card.png", "voter-id.pdf", "ration-card.pdf",
                 "birth-certificate.pdf",
                 "marriage-certificate.pdf", "marksheet.pdf",
                 "backup.zip", "database.sqlite"):
        assert is_secret_file_path(path), path
    for path in ("resume.pdf", "photo.jpg", "notes.txt",
                 "degree.pdf", "contract.pdf", "config.json"):
        assert not is_secret_file_path(path), path


# --- PAT / paired / restore ------------------------------------------

def test_pat_paired_fresh_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("GET", "/api/config-audit"),
            ("GET", "/api/privacy/archive-review"),
            ("GET", "/api/ledgers/abstention/decisions"),
            ("GET", "/api/ledgers/abstention/calibration"),
            ("GET", "/api/ledgers/improvement/proposals"),
            ("DELETE", "/api/eval-suites/1/cases/1")):
        assert not pat_allows(["admin-lite"], method, path), path
        assert not pat_allows(["read"], method, path), path
    assert paired_device_refusal(
        "DELETE", "/api/eval-suites/1/cases/1")
    # Ordinary reads/creates beside them stay ordinary.
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(["read"], "GET", "/api/chats")
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "GET", "/api/eval-suites/1/cases/1") is None


def test_restore_quarantines_optin_switches(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "restore.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "autoWebSearchEnabled": True,
        "pixelRagEnabled": True,
        "voiceAutoSpeak": True,
        "voiceAutoSend": True,
        "webSearchEnabled": True,
    }
    conn.execute("INSERT INTO user_preferences VALUES (?, ?)",
                 ("u1", json.dumps(blob)))
    conn.commit()
    conn.close()
    counts = quarantine_authority_db(db)
    conn = sqlite3.connect(db)
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences").fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert not stored["autoWebSearchEnabled"]
    assert not stored["pixelRagEnabled"]
    assert not stored["voiceAutoSpeak"]
    assert not stored["voiceAutoSend"]
    # Default-on opt-out stays as the owner left it.
    assert stored["webSearchEnabled"] is True
    assert counts.get("auto_web_search_off") == 1
    assert counts.get("pixel_rag_off") == 1
    assert counts.get("voice_auto_speak_off") == 1
    assert counts.get("voice_auto_send_off") == 1


# --- beginner paste / settings search --------------------------------

def test_beginner_paste_fresh_shapes():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key as clean
    from backend.schemas import clean_username_paste

    code = "AbC-123_xYz"
    for shape in ("reset-code: {c}", "➜ {c}", "> {c}"):
        assert _clean_reset_code(shape.format(c=code)) == code, shape
    for shape in ("ID: beginner", "My username is beginner",
                  "> beginner", "**beginner**"):
        assert clean_username_paste(shape) == "beginner", shape
    key = "sk-" + "a1b2c3d4e5f6g7h8"
    for shape in ("My API key is {k}", "Access key: {k}",
                  "> {k}"):
        assert clean(shape.format(k=key)) == key, shape
    assert clean(f"the answer is {key} today") != key
    for shape in ("API endpoint: http://localhost:8080/v1",
                  "Host: http://localhost:8080/v1"):
        assert gw(shape) == "http://localhost:8080/v1", shape
    assert clean_folder_path_input(
        "Location: /home/me/docs") == "/home/me/docs"
    assert clean_folder_path_input(
        "> /home/me/docs") == "/home/me/docs"
    assert clean_folder_path_input("- docs") == "- docs"
    for shape in ("<123456>", "PIN: 123456",
                  "Passcode: 123456", "123456,", "> 123456"):
        assert clean_pasted_code(shape) == "123456", shape
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pasted_code("PIN: 123457") == "123457"


def test_settings_search_fresh_beginner_words():
    page = _read("js/features/settings/settings_page.js")
    for terms in ("focus mode reading mode",
                  "eye comfort blue light",
                  "cursor size pointer size",
                  "transparency transparent blur",
                  "ringtone notification sound",
                  "power saver battery saver",
                  "storage permission file permission",
                  "blocklist allowlist blocked sites",
                  "dictionary spell check",
                  "stopwatch world clock"):
        assert terms in page, terms


# --- create stale / email category / a11y ----------------------------

def test_design_guide_export_names_edits_while_fetching():
    design = _read("js/features/design/design-studio.js")
    block = design.split(
        "guideExport.querySelectorAll('[data-ds-export]').forEach"
    )[1].split("const refreshBtn")[0]
    # The guide words at press time are snapshotted and compared
    # after the fetch, so edits meanwhile are named earlier.
    assert "exportedGuideText" in block
    assert "earlier" in block.split("downloadBlob")[1]


def _client(tmp_path, monkeypatch, name="ranj.db"):
    import backend.calendar_events  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="ranj_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_email_category_case_reads_like_life_kind(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    async def _uid():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return await db.scalar(select(User.id).where(
                User.username == "ranj_user"))

    uid = asyncio.run(_uid())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.email_inbox import EmailAccount, EmailMessageRow

        async with AsyncSessionLocal() as db:
            acct = EmailAccount(
                user_id=uid, email_address="me@example.com",
                imap_host="imap.example.com", password_encrypted=b"")
            db.add(acct)
            await db.flush()
            db.add(EmailMessageRow(
                user_id=uid, account_id=acct.id, folder="INBOX",
                uid=1, subject="Hello", sender="a@example.com",
                seen=False, flagged=False,
                date_at=datetime(2026, 12, 1, 9, 0),
                body_text="hi", triage_category="personal"))
            await db.commit()

    asyncio.run(_seed())
    for query in ("category=PERSONAL", "category=%20Personal%20",
                  "folder=INBOX"):
        listed = client.get(f"/api/email/messages?{query}",
                            headers=h)
        assert listed.status_code == 200, (query, listed.text)
        assert listed.json()["total"] == 1, query
    assert datetime.now(UTC)


def test_surfaces_coarse_targets_keep_44px():
    surfaces = _read("css/surfaces.css")
    block = surfaces[surfaces.rindex("RAN judge"):]
    assert "@media (pointer:coarse)" in block
    for selector in (".sheet-tab", ".create-doc-outline-item",
                     ".poster-layer-btn", ".slide-thumb-move button",
                     ".calendar-more", ".calendar-chip",
                     ".create-ed-bar .btn-sm", ".sheet-formula"):
        assert selector in block, selector
    assert "min-height:44px" in block
