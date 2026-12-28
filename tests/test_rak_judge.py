"""Round AK independent judge: stranger spellings of merged seams.

Reproduced on the merged RAK tree (lanes A-F) before fixing:
- Dynamic tools / browser / computer labels in fresh spellings
  ran unasked (promote/unban user, rotate password, export
  users, open/unfreeze account, unlock card, expel/admit
  student, vaccinate, transplant, partition disk, snapshot VM,
  migrate database, record call, track location, tap phone,
  push code, deprecate package, joined refundcustomer/
  chargecard/paybill/fireemployee/...), while noun views
  refund_policy / post_list / backup_list and the labels
  "Refund policy" / "Invoice list" asked.
- Paste: an API key as a list line ("* key", "1. key"),
  "Your key: ..." or with a closing bracket glued on saved the
  wrapping; a username pasted as "login: name" / "account:
  name" / "handle: @name" refused; a gateway address copied
  from the audio/speech, assistants, threads, vector_stores,
  fine_tuning/jobs, uploads or realtime endpoint docs probed
  a nonsense address.
- Settings search dead-ended on "mfa", "ssh", "wallet" /
  "payment" / "invoice" / "subscription", "data saver",
  "contacts", "cron" / "automation", "export data" /
  "import data", "firewall" and "factory reset".
- Approval preview hid a bare ip / script / sql / user value
  behind a long body, and a semicolon-joined urls string
  counted one address.
- MCP accepted card_number/seed/mnemonic/recovery_code query
  keys and PSModulePath/DOCKER_HOST/KUBECONFIG/registry/
  CLASSPATH env hijacks; display kept Aadhaar/PAN shapes,
  "private key:", recovery/backup code values and a ya29.
  token whole.
- Secret-file predicate missed .config/hub, .consul-token,
  .nomad-token, recovery/backup-codes, totp.json,
  .nuget/NuGet.Config, .ethereum/keystore/* and cert9.db.
- Auto: sglang/tgi/exllamav2/aphrodite-engine/coreml/onnx/
  openvino/local local engines were not known-free for
  Thrifty.
- Chats/files/projects lists ignored a misspelt query key
  (?limt=) instead of refusing like their lane-E neighbours;
  files/projects cut silently with no total.

Ordinary reads stay ordinary throughout. Rejected after
probing: paired/PAT approval doors (phone approving is the
intended use), restore telling/night spellings (reader is
bool-only, quarantine matches), create downloads/drafts
(diagrams opBusy, hub exportingArtifact, writing Copy on
every result already guard), SSRF special ranges and robots
spellings beyond lane C (already refuse/match), firebase.json
/ google-services.json (public config, not secret).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_dynamic_fresh_verbs_ask_views_read():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "promote_user", "unban_user", "rotate_password",
            "export_users", "point_dns", "quarantine_device",
            "isolate_host", "open_account", "unfreeze_account",
            "unlock_card", "expel_student", "grade_exam",
            "admit_student", "vaccinate", "quarantine_patient",
            "transplant_organ", "hotfix_production",
            "partition_disk", "snapshot_vm", "migrate_database",
            "rotate_logs", "enable_vpn", "connect_vpn",
            "track_location", "record_call", "tap_phone",
            "push_code", "deprecate_package",
            "refundcustomer", "chargecard", "paybill",
            "fireemployee", "suspendaccount", "approveloan",
            "wipedatabase", "droptable", "disablemfa",
            "impersonateuser", "changedns", "blockip",
            "releasefunds", "voidtransaction", "reportfraud",
            "fileclaim", "expelstudent", "deployproduction",
            "restartserver", "formatdrive", "deletevm",
            "purgelogs", "disablefirewall", "wipephone",
            "recordcall", "forwardemail", "sendnewsletter",
            "schedulemeeting", "transferownership",
            "deleteworkspace", "forcepush"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("refund_policy", "post_list", "backup_list",
                 "flight_list", "booking_history", "card_list",
                 "invoice_list", "employee_list", "user_list",
                 "loan_calculator", "table_list", "token_list",
                 "contact_list", "order_history", "domain_list",
                 "dns_records", "device_list", "payment_history",
                 "claim_list", "contract_list", "student_list",
                 "server_status", "firewall_rules", "call_history",
                 "email_list", "meeting_list", "document_list",
                 "branch_list", "list_orders", "get_balance"):
        assert classify_tool_effect(name, {}) is None, name


def test_browser_computer_fresh_labels_review_views_read():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor

    for name in (
            "Fire employee", "Change DNS", "Release funds",
            "Void transaction", "Lock card", "Expel student",
            "Format drive", "Record call", "Schedule meeting",
            "Rotate password", "Export users", "Open account",
            "Migrate database"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
    for name in ("Refund policy", "Invoice list", "Post list",
                 "Flight list", "Booking history", "Card list",
                 "Employee list", "Loan calculator", "Backup list",
                 "Token list", "Contact list", "Order history",
                 "Domain list", "DNS records", "Device list",
                 "Payment history", "Claim list", "Contract list",
                 "Student list", "Server status", "Firewall rules",
                 "Call history", "Email list", "Meeting list",
                 "Document list", "Branch list", "Next", "Search"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name


def test_paste_fresh_traps():
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean
    from backend.schemas import clean_username_paste

    key = "sk-" + "a1b2c3d4e5f6g7h8"
    for shape in ("* {k}", "1. {k}", "Your key: {k}", "{k})",
                  "env: OPENAI_API_KEY={k}"):
        assert clean(shape.format(k=key)) == key, shape
    assert clean(f"the answer is {key} today") != key
    for shape in ("login: beginner", "login id: beginner",
                  "account: beginner", "handle: @beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste("loginx") == "loginx"
    for endpoint in ("audio/speech", "assistants", "threads",
                     "vector_stores", "fine_tuning/jobs",
                     "uploads", "realtime"):
        assert gw(f"https://api.example.com/v1/{endpoint}") == \
            "https://api.example.com/v1", endpoint


def test_settings_search_fresh_dead_ends():
    page = (_ROOT / "mainfiles/frontend/js/features/settings/"
            "settings_page.js").read_text(encoding="utf-8")
    for term in ("mfa", "ssh", "wallet payment invoice subscription",
                 "data saver", "contacts", "cron automation",
                 "export data import data", "firewall",
                 "factory reset"):
        assert term in page, term


def test_approval_preview_fresh_destinations():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    long = "x" * 600

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview

    for key, value in (("ip", "203.0.113.9"),
                       ("script", "evil()"),
                       ("sql", "DROP TABLE users"),
                       ("user", "victim")):
        assert value in preview({"body": long, key: value}), key
    shown = preview(
        {"body": long,
         "urls": "https://evil.example/a;https://evil2.example/b"})
    assert "evil.example" in shown and "evil2.example" in shown
    assert "(2)" in shown, shown


def test_mcp_fresh_junk_and_display():
    import pytest

    from backend.mcp.client import MCPClient, MCPToolResult

    for kwargs in (
            {"url": "https://e.com/mcp?card_number=x"},
            {"url": "https://e.com/mcp?seed=x"},
            {"url": "https://e.com/mcp?mnemonic=x"},
            {"url": "https://e.com/mcp?recovery_code=x"},
            {"command": ["srv"], "env": {"PSModulePath": "/tmp"}},
            {"command": ["srv"],
             "env": {"DOCKER_HOST": "tcp://evil:2375"}},
            {"command": ["srv"], "env": {"KUBECONFIG": "/tmp/k"}},
            {"command": ["srv"],
             "env": {"npm_config_registry": "https://evil.example"}},
            {"command": ["srv"],
             "env": {"PIP_INDEX_URL": "https://evil.example"}},
            {"command": ["srv"], "env": {"CLASSPATH": "/tmp"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], env={"HOME": "/tmp"})
    # Split spellings: fixture text, not live secrets (PoC).
    ya = "ya29." + "a" * 30
    for text, secret in (
            ("aadhaar 1234 5678 9012 end", "1234 5678 9012"),
            ("pan ABCDE1234F end", "ABCDE1234F"),
            ("private key: abcdef end", "abcdef"),
            ("recovery code: ABCD-EFGH end", "ABCD-EFGH"),
            ("backup code: 12345678 end", "12345678"),
            (f"token {ya} end", ya)):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "recovery guide for beginners",
                 "backup schedule for spring"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (".config/hub", ".consul-token", ".nomad-token",
                 "recovery-codes.txt", "backup-codes.txt",
                 "totp.json", ".nuget/NuGet.Config",
                 ".ethereum/keystore/UTC--2026-01-01",
                 "cert9.db"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "firebase.json",
                 "google-services.json", "wallet-guide.md",
                 "recovery-guide.md", "backup-guide.md",
                 "known_hosts", "src/main.py"):
        assert not is_secret_file_path(path), path


def test_auto_local_engines_known_free():
    from backend.auto_routing import candidate_cost_usd

    for provider in ("sglang", "tgi", "text-generation-inference",
                     "exllamav2", "aphrodite-engine", "coreml",
                     "onnx", "openvino", "local", "localhost"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    # A cloud twin of a local engine is not known-free.
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "sglang-cloud"}) is None
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "openai"}) is None


def test_lists_refuse_misspelt_keys_and_state_totals(
        tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import (
        Base, get_engine, reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rak_judge.db")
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
    client = TestClient(create_app(), raise_server_exceptions=False)
    resp = client.post("/api/auth/register", json={
        "username": "rak_judge_user", "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}

    for url in ("/api/chats?limt=1", "/api/files?limt=1",
                "/api/projects?limt=1"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.text)
    # Ordinary reads stay ordinary, and dict lists state totals.
    assert client.get("/api/chats", headers=h).status_code == 200
    files = client.get("/api/files", headers=h).json()
    assert files["total"] == 0 and files["files"] == []
    projects = client.get("/api/projects", headers=h).json()
    assert projects["total"] == 0 and projects["projects"] == []
