"""Round AK lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in fresh spellings ran unasked under
  automatic/allow_always: prescribe/admit/discharge patient,
  schedule surgery, sue/sign-NDA/file-patent/register-
  trademark, endorse cheque, enrol fingerprint, scale/drain/
  cordon cluster nodes, rotate/issue certificate, snapshot
  volume, failover/promote database, invalidate cache, enable
  service, make call/dial, encrypt drive, mount volume, burn
  disc, pause/resume agent, delegate task — and joined
  spellings (wiretransfer/opencreditcard/signnda/flushcache/
  sendsms/makecall/activatesim/redeemvoucher/claimreward/
  spawnagent/killagent/resetmfa/...). wire_transfers and
  credit_card_offers noun views asked.
- Shell: loginctl terminate-session, sc.exe create service,
  heroku ps:scale ran unasked.
- Code: resend send, serviceWorker.register, document.write,
  innerHTML assignment, ORM session.delete/commit, qs.update
  and os.symlink ran unasked.
- Browser/computer clicks on the same families needed no
  review; Credit card offers / Direct debit list views asked;
  John the Ripper/Hashcat/Aircrack/Ettercap/Cain/Mimikatz/
  Process Hacker/System Informer/Autoruns/Process Explorer/
  Keychain Access/Disk Utility/Activity Monitor/Boot Camp
  opened unrefused.
- MCP: hyphen credential query keys (access-token,
  client-secret, private-key, session-token...), totp/ssn/
  assertion and X-Amz/X-Goog signature keys accepted; env
  loader/config hijacks (NODE_PATH, ELECTRON_RUN_AS_NODE,
  OPENSSL_CONF, GIT_CONFIG_*, PYTHONEXECUTABLE, COMSPEC/
  PATHEXT/SystemRoot/WINDIR, CA-bundle overrides) accepted;
  display kept SSN, seed phrase/mnemonic values, stripe-live
  and telegram bot token shapes and a Digest response= value
  whole; call_tool accepted zero-width names and non-JSON /
  huge-key / NaN / Inf arguments.
- Paired phone could delete the account, change/reset the
  password, import diagrams/goals in bulk, review a skill
  proposal, register a trained model, delete/patch eval
  datasets and read security runs/downloads/screenshots/
  allowlist, egress/proof ledgers and chat-share privacy.
- A PAT could delete the account, change the password,
  install/stack-install, mint/edit/delete run triggers,
  restore an agent version, bulk-import calendar/chats/life/
  media/projects/notes/diagrams/design/eval, seed notebook
  transforms, rewrite routing fallback, assign model skills
  and create/delete/patch trained models/datasets.
- Restore quarantine left LAN_ENABLED/LAN_ALLOW_HTTP on, so a
  restored backup revived phone/LAN access by itself.
- Secret-file predicate read linode/electrum/solana/near/
  vagrant/ansible-vault/age/foundry/aptos stores, k8s
  admin.conf, AWS CLI cache, gcloud access_tokens.db, talos/
  chef configs and shell/db history files whole; the plain
  doc secrets-management.md was refused like a secret.
- Auto: "AUTO/CHEAP " (trailing space) was an auto model to
  is_auto_model but unknown to ranking, lmstudio/llama.cpp/
  lm_studio/llamacpp/text-generation-webui/oobabooga/kobold/
  aphrodite/tabbyapi/mlx-lm local engines were not known-free
  for Thrifty, audio/video/input_file parts added no need,
  and a string context_window was ignored for long chats.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- dynamic tool floor: fresh + joined consequential verbs ----------

def test_dynamic_floor_fresh_verbs():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "prescribe_medication", "admit_patient",
            "discharge_patient", "schedule_surgery",
            "sue_company", "sign_nda", "file_patent",
            "register_trademark", "endorse_cheque",
            "enrol_fingerprint", "scale_cluster", "drain_node",
            "cordon_node", "rotate_certificate",
            "issue_certificate", "snapshot_volume",
            "failover_database", "promote_replica",
            "invalidate_cache", "enable_service", "make_call",
            "dial_number", "encrypt_drive", "mount_volume",
            "burn_disc", "pause_agent", "resume_agent",
            "delegate_task"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in (
            "wiretransfer", "opencreditcard",
            "prescribemedication", "signnda", "flushcache",
            "purgecdn", "sendsms", "makecall", "activatesim",
            "redeemvoucher", "claimreward", "spawnagent",
            "killagent", "resetmfa", "terminatecontract",
            "shredfile", "wipedisk", "changeemail"):
        assert classify_tool_effect(name, {}) is not None, name
    # Noun views and plain reads stay off the floor.
    for name in ("wire_transfers", "credit_card_offers",
                 "prescription_history", "patient_list",
                 "contract_templates", "patent_search",
                 "sim_settings", "call_history", "sms_history",
                 "cache_settings", "certificate_list",
                 "service_status", "reward_points",
                 "voucher_list", "direct_debit_list",
                 "list_orders", "get_balance", "search_users"):
        assert classify_tool_effect(name, {}) is None, name


# --- shell / code spellings ------------------------------------------

def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "loginctl terminate-session 2",
            "sc.exe create svc binPath= calc",
            "sc create svc binPath= calc",
            "heroku ps:scale web=2",
            "heroku ps:restart web"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "loginctl list-sessions",
                    "sc.exe query svc", "heroku ps",
                    "heroku logs", "docker ps"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "resend.Emails.send(params)",
            "navigator.serviceWorker.register('/sw.js')",
            "document.write('<p>hi</p>')",
            "el.innerHTML = userHtml",
            "session.delete(obj)", "session.commit()",
            "qs.update(name='x')", "os.symlink('a', 'b')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "el.textContent = name",
                 "cursor.execute('SELECT * FROM users')",
                 "session.query(User).all()",
                 "httpx.get('https://example.com')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


# --- browser / computer labels ----------------------------------------

_LABELS = [
    "Prescribe medication", "Admit patient", "Sign NDA",
    "File patent", "DMCA takedown", "Scale cluster",
    "Make call", "Spawn agent", "Kill agent",
    "File chargeback", "Issue certificate",
    "Failover database", "Stop service", "Discharge patient",
    "Schedule surgery", "Drain node", "Snapshot volume",
    "Pause agent", "Resume agent", "Wire transfer",
    "Open credit card", "Flush cache", "Purge CDN",
    "Send SMS", "Activate SIM", "Redeem voucher",
    "Claim reward", "Shred file", "Wipe disk",
    "Reset MFA", "Change email", "Terminate contract",
]
_VIEWS = [
    "Credit card offers", "Direct debit list", "Wire history",
    "Prescription history", "Patient list",
    "Contract templates", "Patent search", "SIM settings",
    "Call history", "SMS history", "Cache settings",
    "Certificate list", "Service status", "Reward points",
    "Voucher list", "Next", "Back", "Search", "Settings",
]


def test_browser_computer_fresh_labels_review():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in _LABELS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
    for name in _VIEWS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name
    for app in ("John the Ripper", "Hashcat", "Aircrack-ng",
                "Ettercap", "Cain and Abel", "Mimikatz",
                "Process Hacker", "System Informer", "Autoruns",
                "Process Explorer", "Keychain Access",
                "Disk Utility", "Activity Monitor",
                "Boot Camp Assistant"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Snipping Tool",
                "Visual Studio Code", "Word", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- MCP junk bounds --------------------------------------------------

def test_mcp_fresh_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient

    for kwargs in (
            {"url": "https://e.com/mcp?access-token=x"},
            {"url": "https://e.com/mcp?refresh-token=x"},
            {"url": "https://e.com/mcp?client-secret=x"},
            {"url": "https://e.com/mcp?private-key=x"},
            {"url": "https://e.com/mcp?session-token=x"},
            {"url": "https://e.com/mcp?totp=x"},
            {"url": "https://e.com/mcp?ssn=x"},
            {"url": "https://e.com/mcp?assertion=x"},
            {"url": "https://e.com/mcp?X-Amz-Signature=x"},
            {"url": "https://e.com/mcp?X-Goog-Signature=x"},
            {"command": ["srv"], "env": {"NODE_PATH": "/tmp"}},
            {"command": ["srv"],
             "env": {"ELECTRON_RUN_AS_NODE": "1"}},
            {"command": ["srv"], "env": {"OPENSSL_CONF": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"GIT_CONFIG_GLOBAL": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"GIT_CONFIG_COUNT": "1"}},
            {"command": ["srv"],
             "env": {"GIT_CONFIG_KEY_0": "core.sshCommand"}},
            {"command": ["srv"],
             "env": {"PYTHONEXECUTABLE": "/tmp/x"}},
            {"command": ["srv"], "env": {"COMSPEC": "/tmp/x"}},
            {"command": ["srv"], "env": {"PATHEXT": ".EXE"}},
            {"command": ["srv"], "env": {"SystemRoot": "/tmp"}},
            {"command": ["srv"], "env": {"WINDIR": "/tmp"}},
            {"command": ["srv"],
             "env": {"SSL_CERT_FILE": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"REQUESTS_CA_BUNDLE": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"NODE_EXTRA_CA_CERTS": "/tmp/x"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer x"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    # Split spellings: fixture text, not live secrets (PoC).
    stripe = "sk_" + "live_1234567890abcdefghij"
    telegram = "123456789:AAE" + "abcdefghijklmnopqrstuvwxyz12345"
    for text in (
            "ssn: 123-45-6789 end",
            "seed phrase: alpha bravo charlie delta",
            "mnemonic: alpha bravo charlie",
            f"stripe {stripe} end",
            f"telegram {telegram} end",
            "Authorization: Digest username=x, "
            "response=SECRETVALUE1"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE1" not in result.display_text, text
        assert "123-45-6789" not in result.display_text, text
        assert "alpha bravo" not in result.display_text, text
        assert stripe not in result.display_text, text
        assert telegram not in result.display_text, text
    for text in ("the token count is 42",
                 "pin code guide for beginners",
                 "order id_token_count 42 shipped",
                 "seed planting guide for spring"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_mcp_call_tool_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient, MCPError

    async def main():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"content": [{"type": "text", "text": "ok"}]}

        client._request = fake_request
        for name, args in (
                ("a\u200bb", {}), ("alpha", {"x": {1, 2}}),
                ("alpha", {"x": b"bytes"}),
                ("alpha", {"x": object()}),
                ("alpha", {str(i): i for i in range(10_000)}),
                ("alpha", {"x": float("nan")}),
                ("alpha", {"x": float("inf")})):
            with pytest.raises(MCPError):
                await client.call_tool(name, args)
        result = await client.call_tool("alpha", {"x": 1})
        assert result.display_text == "ok"
        result = await client.call_tool("a/b", {"x": [1, "y"]})
        assert result.display_text == "ok"

    asyncio.run(main())


# --- paired-phone / PAT doors -----------------------------------------

def test_paired_fresh_doors_refused():
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("POST", "/api/delete-account"),
            ("POST", "/api/change-password"),
            ("POST", "/api/everyday/password"),
            ("POST", "/api/forgot-password"),
            ("POST", "/api/reset-password"),
            ("POST", "/api/diagrams/import-ir"),
            ("POST", "/api/teams/pipeline/goals/import"),
            ("POST", "/api/review/skill-proposal"),
            ("POST", "/api/eval-depth/trained-models"),
            ("DELETE", "/api/distribution/eval-loop/datasets/1"),
            ("PATCH",
             "/api/distribution/eval-loop/datasets/1/cases/1"),
            ("GET", "/api/security/runs"),
            ("GET", "/api/security/runs/1"),
            ("GET", "/api/security/runs/1/downloads"),
            ("GET", "/api/security/runs/1/downloads/x.txt"),
            ("GET", "/api/security/runs/1/screenshots/x.png"),
            ("GET", "/api/security/runs/1/audit"),
            ("GET", "/api/security/runs/1/findings"),
            ("GET", "/api/security/allowlist"),
            ("GET", "/api/ledgers/egress/events"),
            ("GET", "/api/ledgers/proof/run/1"),
            ("GET", "/api/ledgers/proof/message/1/export"),
            ("GET", "/api/privacy/chat-shares")):
        assert paired_device_refusal(method, path), (method, path)
    # Ordinary single-item phone use stays ordinary.
    assert paired_device_refusal("DELETE", "/api/chats/1") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert paired_device_refusal("POST", "/api/agent/run") is None
    assert paired_device_refusal("GET", "/api/chats") is None
    assert paired_device_refusal(
        "POST", "/api/computer-control/stop") is None
    assert paired_device_refusal("GET", "/api/chats/1/export") is None


def test_pat_fresh_doors_refused():
    from backend.account_security import pat_allows

    for method, path in (
            ("POST", "/api/delete-account"),
            ("POST", "/api/change-password"),
            ("POST", "/api/install"),
            ("POST", "/api/stack-install"),
            ("POST", "/api/run-triggers"),
            ("PUT", "/api/run-triggers/1"),
            ("DELETE", "/api/run-triggers/1"),
            ("POST", "/api/agents/1/versions/2/restore"),
            ("POST", "/api/calendar/import"),
            ("POST", "/api/chats/import"),
            ("POST", "/api/life/import"),
            ("POST", "/api/media/import"),
            ("POST", "/api/projects/import"),
            ("POST", "/api/quick-notes/import"),
            ("POST", "/api/diagrams/import"),
            ("POST", "/api/diagrams/import-ir"),
            ("POST", "/api/design-systems/import-markdown"),
            ("POST", "/api/eval-depth/corpus/import"),
            ("POST", "/api/eval-suites/1/import-jsonl"),
            ("POST", "/api/eval-suites/presets/1/import"),
            ("POST", "/api/teams/pipeline/goals/import"),
            ("POST", "/api/notebooks/1/transform-library/seed"),
            ("POST", "/api/routing/fallback-chain"),
            ("PUT", "/api/agents/model-skills"),
            ("DELETE", "/api/agents/model-skills/1"),
            ("POST", "/api/eval-depth/trained-models"),
            ("DELETE", "/api/eval-depth/trained-models/1"),
            ("PATCH", "/api/eval-depth/trained-models/1"),
            ("DELETE", "/api/distribution/eval-loop/datasets/1"),
            ("GET", "/api/security/runs/1/downloads/x.txt"),
            ("GET", "/api/security/runs/1/screenshots/x.png")):
        assert not pat_allows(["admin-lite"], method, path), \
            (method, path)
        assert not pat_allows(["read"], method, path), \
            (method, path)
    # Ordinary admin-lite / read use stays ordinary.
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats/1/export")


# --- restore quarantine: LAN access -----------------------------------

def test_restore_quarantines_lan_access(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "LAN_ENABLED": True,
        "LAN_ALLOW_HTTP": True,
        "LAN_REQUIRE_TLS": True,
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("lan_access_off") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert not stored["LAN_ENABLED"]
    assert not stored["LAN_ALLOW_HTTP"]
    # The stricter TLS requirement is kept, not weakened.
    assert stored["LAN_REQUIRE_TLS"] is True


# --- secret-file predicate --------------------------------------------

def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".linode-cli", ".electrum/wallets/default_wallet",
            ".config/solana/id.json",
            ".near-credentials/mainnet/acct.json",
            ".vagrant.d/insecure_private_key", "admin.conf",
            ".bash_history", ".zsh_history", ".python_history",
            ".node_repl_history", ".psql_history",
            ".rediscli_history", ".aws/cli/cache/creds.json",
            ".config/gcloud/access_tokens.db", ".talos/config",
            ".chef/knife.rb", ".ansible/vault-pass.txt",
            ".foundry/keystores/main", ".aptos/config.yaml",
            ".config/age/keys.txt", "age-key.txt",
            ".age/key.txt"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md",
                 "secrets-management.md", "wallet-guide.md",
                 "history-guide.md", "tokenomics.md",
                 ".env.template", "sample.env",
                 "kubeconfig.example", "src/main.py",
                 "known_hosts", "known_hosts2"):
        assert not is_secret_file_path(path), path


# --- model Auto routing ------------------------------------------------

def test_auto_spellings_local_and_needs():
    from backend.auto_routing import (
        _needs_from_request,
        candidate_cost_usd,
        is_auto_model,
        rank_auto_candidates,
    )

    for name in ("auto/cheap", "AUTO/CHEAP ", " auto/fast ",
                 "Auto/Thrifty"):
        assert is_auto_model(name), name
        ranked = rank_auto_candidates(
            [{"id": "lmstudio::local", "provider_id": "lmstudio",
              "capabilities": {}}], name)
        assert ranked["ordered"] == ["lmstudio::local"], name
    for provider in ("lmstudio", "llama.cpp", "lm_studio",
                     "llamacpp", "text-generation-webui",
                     "oobabooga", "kobold", "aphrodite",
                     "tabbyapi", "mlx-lm"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    # A cloud twin of a local engine is not known-free.
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "ollama-cloud"}) is None
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "openai"}) is None

    for part in ("audio", "input_audio", "video"):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part, "source": {}}]}],
            routing_mode=None)
        assert needs, part
    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"content": [{"type": "input_file"}]}],
        routing_mode=None)
    assert "documents" in needs

    candidates = [
        {"id": "p::small", "provider_id": "p",
         "context_window": "8192",
         "input_price_per_token_usd": 0,
         "output_price_per_token_usd": 0,
         "capabilities": {"tools": True, "reasoning": True}},
        {"id": "p::big", "provider_id": "p",
         "context_window": "200000",
         "input_price_per_token_usd": 1e-5,
         "output_price_per_token_usd": 1e-5,
         "capabilities": {"tools": True, "reasoning": True}},
    ]
    ranked = rank_auto_candidates(
        candidates, "auto/cheap", context_need_tokens=100_000)
    assert ranked["ordered"][0] == "p::big"
    ranked = rank_auto_candidates(candidates, "auto/cheap")
    assert ranked["ordered"][0] == "p::small"
