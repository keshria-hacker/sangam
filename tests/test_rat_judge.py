"""Round AT INDEPENDENT JUDGE: stranger variants, merged tree.

Base merged seam efcffe4bc (lanes A-F). Every accepted break
below failed first on that tree; ordinary reads pinned beside
each family. Defensive only; no anti-detect/hacking tooling.

Reproduced before the fix:
- Dynamic tools embargo/sanction/dissolve-marriage/confer/
  dispense/isolate/exhume/issue-card/lower-limit/retire/
  retract/deliver/decrypt/redirect-domain/vote-proxy/
  certify+concede-election/parole/enlist/launch-missile/
  arm/disarm (+joined) ran unasked; order_tracking asked
  like an effect; browser/computer labels Certify election/
  Launch missile/Register voter/Plead guilty/Enlist soldier/
  Cancel card/Retract article/Livestream event/Encrypt
  drive needed no review; offensive recon/forensic/root/
  cheat apps (Nikto/Maltego/Recon-ng/theHarvester/Amass/
  Subfinder/Gobuster/Dirb/Feroxbuster/Nuclei/Parrot OS/
  Autopsy/Volatility/FTK/EnCase/Cellebrite/GrayKey/Magisk/
  KingRoot/ArtMoney/GameGuardian/Lucky Patcher) opened
  unrefused beside Mimikatz.
- Shell chkconfig/update-rc.d/sfc/chkdsk/defrag/localectl/
  openssl-newkey/xattr-write ran unasked;
  ``mount | grep`` asked like a mount.
- MCP ?pan=/?refresh=/?secretcode=/?accesscode= accepted;
  display kept an IFSC-account number whole; secret-file
  predicate read google-services.json/.mongoshrc.js whole;
  Auto private-gpt was not known-free.
- A PAT (read and admin-lite) could take security-run
  browser screenshots/live view the paired floor refuses
  (downloads/screenshots twin, browser spelling).
- Beginner paste: TeX ``value'' and low-open/high-close
  „value”/‚value’ wraps refused/saved whole on username/
  reset/key/folder/one-time/pair; reset labels
  verification/forgot code, folder "working folder",
  one-time "authenticator:"/"verification pin:" unknown.
- Approval preview hid nested BBCode [url] and wiki
  [[url|click]] destinations behind a long sibling;
  ?private=/?secretcode=/?vault= query secrets rode
  verbatim; cibil/mortgage/legal-case/religion/caste/
  political-party/union/sexual-orientation/gender-identity/
  personal-email/phone/power-of-attorney/living-will/
  organ+blood-donor/wheelchair/hearing-aid/vision-loss
  values rode verbatim, religion/caste fill twins showed.
- Tracker hosts bkrtx/permutive/nielsen/gfk/ipsos/kantar
  and RUM newrelic/datadog still loaded.
- Studio result/picture downloads carried no filename
  (media gallery twin was fixed in RAT-D).
- Life: triggers mon-fri/monday-to-friday, "daily at 9 in
  the morning", "monday morning at 9", "every week monday
  9am" refused; actions my/today briefing, send chat,
  backup now/run backup/take backup, check for dependency
  updates refused; sections meetings/alerts/notifications
  refused beside calendar/telling.
- Settings guides dead-ended on horoscope/aarti/bhajan
  beside kundli, rar/7z beside zip, resign/transfer
  application beside leave application.
- First-load merged 421,463 > 421,262 RAS cap (lane B
  +395, lane F -193): model-dropdown + run-log CSS are
  interaction-only and defer to surfaces.css.

Triaged rejects (checkable): Shodan/Censys are services,
not apps to open; ES File Explorer/Titanium Backup are
ordinary file/backup apps; keepassxc.ini is app config,
not the vault; bare gguf is a file format, not a provider;
CRM/support hosts (zendesk/freshchat/livechat/olark/
hubspot/marketo/pardot/eloqua/salesforce/adobe) are
functional site widgets, blocking breaks the page the
owner asked to see (intercom widget already blocked); data:/file: preview naming
stays generic (content/path is the secret); fix-verify
prose ("the src/app.py file", "(fixed)") stays
different-file; robots word delay "five" stays unread
(ambiguous); security-run findings/audit reads stay
ordinary for a PAT (RAC-C pin), install dry-run is a plan;
automation "send email"/"remind me" stay refused (email
never auto-sends, remind names no stored action);
sections goals/weather/news stay unknown (not sections);
local rsync copy stays ordinary like local cp (RAJ-A pin,
remote/--delete rsync already asks).
"""
from __future__ import annotations

import gzip
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_dynamic_shell_labels_apps_fresh():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "embargo_country", "sanction_entity",
            "dissolve_marriage", "confer_diploma",
            "dispense_medicine", "isolate_patient",
            "exhume_body", "issue_card", "lower_limit",
            "retire_employee", "retract_article",
            "deliver_package", "decrypt_drive",
            "redirect_domain", "vote_proxy",
            "certify_election", "concede_election",
            "parole_prisoner", "enlist_soldier",
            "launch_missile", "arm_weapon", "disarm_bomb",
            "deployrelease", "certifyelection",
            "launchmissile"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("order_tracking", "election_results",
                 "asset_list", "loan_history", "domain_status",
                 "certificate_list", "surgery_schedule",
                 "get_balance", "search_users"):
        assert classify_tool_effect(name, {}) is None, name
    for command in (
            "chkconfig nginx off", "update-rc.d nginx disable",
            "sfc /scannow", "chkdsk /f", "defrag C:",
            "localectl set-locale LANG=x",
            "openssl req -newkey rsa:2048",
            "xattr -w com.x y file"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("mount | grep sdb", "rsync -a src/ dst/",
                    "git status",
                    "docker ps", "ls -la", "df -h", "whoami"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for label in ("Certify election", "Launch missile",
                  "Register voter", "Plead guilty",
                  "Enlist soldier", "Cancel card",
                  "Retract article", "Livestream event",
                  "Encrypt drive"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is not None, label
        assert detect_floor("click", {"target_label": label}), label
    for label in ("Election results", "Order tracking",
                  "Next", "Back", "Search", "Settings"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is None, label
        assert detect_floor(
            "click", {"target_label": label}) is None, label
    for app in ("Nikto", "Maltego", "Recon-ng", "theHarvester",
                "Amass", "Subfinder", "Gobuster", "Dirb",
                "Feroxbuster", "Nuclei", "Parrot OS", "Autopsy",
                "Volatility", "FTK Imager", "EnCase",
                "Cellebrite", "GrayKey", "Magisk", "KingRoot",
                "ArtMoney", "GameGuardian", "Lucky Patcher"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome",
                "ES File Explorer", "Titanium Backup",
                "File Explorer", "Word", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_secret_auto_pat_fresh():
    import pytest

    from backend.account_security import pat_allows
    from backend.auto_routing import candidate_cost_usd
    from backend.effect_kernel import paired_device_refusal
    from backend.mcp.client import MCPClient, MCPToolResult
    from backend.permission_policy import is_secret_file_path

    for kwargs in (
            {"url": "https://e.com/mcp?pan=x"},
            {"url": "https://e.com/mcp?refresh=x"},
            {"url": "https://e.com/mcp?secretcode=x"},
            {"url": "https://e.com/mcp?accesscode=x"}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer <redacted>"})
    result = MCPToolResult(content=[{
        "type": "text",
        "text": "ifsc account 123456789 end"}])
    assert "123456789" not in result.display_text
    for text in ("the token count is 42",
                 "account guide for beginners"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
    for path in ("google-services.json", ".mongoshrc.js"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "public.key",
                 ".config/keepassxc/keepassxc.ini",
                 "secrets-guide.md"):
        assert not is_secret_file_path(path), path
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "private-gpt"}) == 0.0
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "openai"}) is None
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "gguf"}) is None
    # PAT browser-screenshot/live twin of downloads/screenshots.
    for method, path in (
            ("GET", "/api/security/runs/r1/browser/screenshots/s1"),
            ("GET", "/api/security/runs/r1/browser/live"),
            ("GET", "/api/security/runs/r1/browser/judge"),
            ("GET", "/api/security/runs/r1/browser/barrier")):
        assert paired_device_refusal(method, path), path
        assert not pat_allows(["read"], method, path), path
        assert not pat_allows(["admin-lite"], method, path), path
    # Ordinary reads pinned: findings/audit (RAC-C), chats.
    assert pat_allows(
        ["read"], "GET", "/api/security/runs/r1/findings")
    assert pat_allows(["read"], "GET", "/api/chats")
    assert paired_device_refusal("GET", "/api/chats") is None
    assert paired_device_refusal(
        "POST", "/api/chat/stream") is None


def test_beginner_wraps_and_labels_fresh():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.folder_grants import clean_folder_path_input
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key as clean
    from backend.schemas import clean_username_paste

    key = "sk-" + "a1b2c3d4e5f6g7h8"
    code = "AbC-123_xYz"
    for opener, closer in (("``", "''"), ("„", "”"),
                           ("‚", "’")):
        assert clean_username_paste(
            opener + "beginner" + closer) == "beginner"
        assert _clean_reset_code(opener + code + closer) == code
        assert clean(opener + key + closer) == key
        assert clean_folder_path_input(
            opener + "/home/me/docs" + closer) == "/home/me/docs"
        assert clean_pasted_code(
            opener + "123456" + closer) == "123456"
        assert clean_pair_code(
            opener + "123456" + closer) == "123456"
    for shape in ("verification code: " + code,
                  "forgot code: " + code,
                  "reset link code: " + code):
        assert _clean_reset_code(shape) == code, shape
    assert clean_folder_path_input(
        "working folder: /home/me/docs") == "/home/me/docs"
    assert clean_folder_path_input(
        "working folder: docs") == "working folder: docs"
    for shape in ("authenticator: 123456",
                  "verification pin: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    # Wrong values still refuse as themselves.
    assert clean_pasted_code("verification pin: 123457") == "123457"
    assert clean_username_paste(
        "the user is beginner today") != "beginner"


def test_defensive_preview_hiding_trackers_fresh():
    from backend.agent_runtime.approval import AsyncApprovalChannel
    from backend.browser_agent import build_fill_plan

    long = "x" * 600

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview

    for value in ("[quote][url]https://evil.example/x[/url][/quote]",
                  "[[https://evil.example/x|click]]"):
        shown = preview({"body": long, "zzz": value})
        assert "evil.example" in shown, (value, shown)
    shown = preview(
        {"body": long,
         "note": "see the page at evil.example today please"})
    assert "Address(es)" not in shown, shown
    for query in ("private=SECRETVAL123",
                  "secretcode=SECRETVAL123",
                  "vault=SECRETVAL123"):
        shown = preview(
            {"note": f"https://evil.example/x?{query}&y=1"})
        assert "SECRETVAL123" not in shown, shown
        assert "evil.example" in shown, shown
    for key in ("cibil", "mortgage", "legal_case", "religion",
                "caste", "political_party", "union_member",
                "sexual_orientation", "gender_identity",
                "personal_email", "personal_phone",
                "power_of_attorney", "living_will",
                "organ_donor", "blood_donor", "wheelchair",
                "hearing_aid", "vision_loss"):
        assert "SECRETVAL123" not in preview(
            {key: "SECRETVAL123"}), key
    for key, value in (("client_id", "12345"),
                       ("destination", "tomato"),
                       ("pin_code", "110001")):
        assert value in preview({key: value}), key
    for selector in ("#religion", "#caste"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#pin-code", "#destination", "#author"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match
    hosts = ["bkrtx.com", "cdn.permutive.com", "nielsen.com",
             "telemetry.gfk.com", "cdn.ipsos.com",
             "cdn.kantar.com", "js-agent.newrelic.com",
             "browser-intake-datadoghq.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('bkrtx.com.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr


def test_create_studio_downloads_named():
    studio = (_FE / "js/features/media/studio.js").read_text(
        encoding="utf-8")
    assert "downloadName" in studio
    result = studio.split("Download result</a>")[0].rsplit(
        "media-download-link", 1)[1]
    assert "download=" in result and "downloadName" in result
    picture = studio.split("Download picture</a>")[0].rsplit(
        "media-download-link", 1)[1]
    assert "download=" in picture and "downloadName" in picture


def test_life_plain_spellings_born_off_ist(tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "ratjudge.db")
    h = _auth(client, "rat_judge_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "daily@09:00",
        "action": "my briefing",
        "config": {"include": ["meetings", "alerts"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "telling"]
    assert detail["enabled"] is False  # born off
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
    assert (ist.hour, ist.minute) == (9, 0), detail["next_run"]
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    made2 = client.post("/api/automations", headers=h, json={
        "name": "Notes", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["notifications"]}})
    assert made2.status_code == 201, made2.text
    detail2 = client.get(
        f"/api/automations/{made2.json()['id']}",
        headers=h).json()
    assert detail2["config"]["include"] == ["telling"]
    assert detail2["enabled"] is False
    refused = client.post(
        f"/api/automations/{made.json()['id']}/run",
        headers=h, json={})
    assert refused.status_code == 409, refused.text
    for trigger in ("mon-fri at 9am",
                    "monday to friday at 9am",
                    "daily at 9 in the morning",
                    "monday morning at 9",
                    "every week monday 9am"):
        made = client.post("/api/automations", headers=h, json={
            "name": trigger, "trigger": trigger,
            "action": "briefing",
            "config": {"include": ["calendar"],
                       "timezone": "Asia/Kolkata"}})
        assert made.status_code == 201, (trigger, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False
        nxt = datetime.fromisoformat(
            detail["next_run"].replace("Z", "+00:00"))
        ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
        assert ist.hour == 9 and ist.minute == 0, (
            trigger, detail["next_run"])
        if "mon" in trigger or "monday" in trigger:
            assert ist.weekday() < 5, (trigger, ist)
    for action, config, stored in (
            ("today briefing", {}, "briefing"),
            ("send chat", {"message": "Hello"}, "chat"),
            ("backup now", {}, "backup"),
            ("run backup", {}, "backup"),
            ("take backup", {}, "backup"),
            ("check for dependency updates", {},
             "dependency-brief")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # Ambiguous/unknown still refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope", "trigger": "daily@09:00",
                  "action": "send email", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "remind me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["weather"]}}):
        bad = client.post("/api/automations", headers=h, json=body)
        assert bad.status_code == 422, (body, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    # Email draft never auto-sends on a typed yes.
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi",
        "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["status"] == "draft"
    assert draft["sent_at"] is None
    refused = client.post(
        f"/api/email/drafts/{draft['id']}/send",
        headers=h, json={"confirm": "yes"})
    assert refused.status_code == 422, refused.text
    kept = client.get(f"/api/email/drafts/{draft['id']}",
                      headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None


def test_settings_guides_and_first_load_reclaimed():
    page = (_FE / "js/features/settings/settings_page.js").read_text(
        encoding="utf-8")
    for term in ("horoscope", "aarti", "bhajan", "rar", "7z",
                 "resign", "transfer application"):
        assert term in page, term
    style = (_FE / "css/style.css").read_text(encoding="utf-8")
    surfaces = (_FE / "css/surfaces.css").read_text(
        encoding="utf-8")
    # Interaction-only CSS deferred; first-paint stays eager.
    # Main blocks deferred; the eager hidden guard and small
    # responsive overrides stay (cascade order).
    for selector in (".model-dropdown{\n  position:absolute",
                     ".model-dropdown-search{\n  flex:none",
                     ".rl-step{", ".rl-result{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    assert ".model-selector:not(.open) .model-dropdown" in style
    for selector in (".home-view", ".composer{", ".auth-submit",
                     ".model-selector-btn{"):
        assert selector in style, selector
    assert ".switch-track{" in surfaces
    total = _first_load_gz()
    assert total <= 421_262, total  # RAS cap reclaimed
    assert total <= 455_000  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name in (Path(__file__).name, "test_rat_f.py"):
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale


def _first_load_gz() -> int:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)
