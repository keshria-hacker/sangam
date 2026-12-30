"""P51 batch14-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
42b03b9f (batch9-13-E covered the earlier providers; these are
the next message/publish/spend providers, backup-delete and
network-down twins, and credential-store reads). Scrub shapes
rode through every list, or were redacted from logs/errors but
stored whole by memory defense and passed the code-workspace
gate. Safe controls are reads that must stay allowed.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.account_security import pat_allows  # noqa: E402
from backend.code_workspace import _SECRET_PATTERNS  # noqa: E402
from backend.contracts import (  # noqa: E402
    http_error_body,
    redact_error_message,
    validation_error_details,
)
from backend.memory.defense import scan_text  # noqa: E402
from backend.response_events import redact_secrets  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402


def tier(cmd: str) -> str:
    return classify_shell_command(cmd).tier


def test_message_publish_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://control.msg91.com/api/v5/flow/ "
            "-d @m.json",
            "curl -X POST https://api.exotel.com/v1/Accounts/x/"
            "Sms/send -d @m.json",
            "curl -X POST https://api.gupshup.io/wa/api/v1/msg "
            "-d @m.json",
            "curl -X POST https://api.intercom.io/messages "
            "-d @m.json",
            "curl -X POST https://api.buttondown.email/v1/emails "
            "-d @m.json",
            "curl -X POST https://api.beehiiv.com/v2/publications/"
            "x/posts -d @m.json",
            "curl -X POST https://gql.hashnode.com/ "
            "-d 'mutation publishPost'",
            "curl -X POST https://example.ghost.io/ghost/api/"
            "admin/posts/ -d @m.json",
            "curl -X POST https://api.x.com/2/tweets -d @m.json",
            "curl -X POST https://api.klarna.com/payments/v1/"
            "sessions -d @p.json",
            "curl -X POST https://secure.paytm.in/theia/api/v1/"
            "initiateTransaction -d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_backup_delete_and_network_down_twins_ask():
    for cmd in (
            "rclone delete remote:bucket",
            "rclone deletefile remote:x",
            "rclone purge remote:bucket",
            "restic forget latest",
            "restic forget --prune",
            "borg prune --keep-daily 1 repo",
            "borg delete repo::arch",
            "kopia snapshot delete abc",
            "duplicity remove-older-than 30D s3://b",
            "nmcli connection down eth0",
            "networksetup -setairportpower en0 off",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.terraformrc",
            "cat ~/.aws/sso/cache/token.json",
            "cat ~/.local/share/keyrings/login.keyring",
            "keepassxc-cli show db.kdbx entry",
            "keepassxc-cli export db.kdbx",
            "keepassxc-cli clip db.kdbx entry",
            "op document get secret",
            "consul kv get app/key",
            "nomad var get app",
            "etcdctl get /app/key",
            "pulumi config --show-secrets",
            "age -d secrets.age",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    shapes = (
        # Rode through every list.
        "AQE" + "a1" * 40,
        "PK" + "A1" * 9,
        "BSA" + "a1" * 20,
        "os_v2_app_" + "a1" * 20,
        "ser." + "a1" * 20,
        # Redacted from logs/errors, stored whole / gate-passed.
        "64f1a2b3c4d5e6f7a8b9c0d1:" + "0123456789abcdef" * 4,
        "pa-" + "a1" * 20,
        "pscale_tkn_" + "a1" * 20,
        "NRAK-" + "A1" * 11,
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words survive.
    assert "test_login_flow" in redact_secrets("run test_login_flow")


def test_plain_422_scrubs_and_bounds():
    shape = "os_v2_app_" + "a1" * 20
    body = http_error_body(422, f"bad key {shape} " + "x" * 5000)
    assert shape not in str(body)
    assert len(body["detail"]) <= 1001
    details = validation_error_details([
        {"loc": ("body", shape), "msg": f"value {shape} invalid",
         "type": "value_error"}])
    # The handler passes details through http_error_body, which
    # scrubs them; the raw list itself stays bounded/plain.
    wrapped = http_error_body(422, "Request validation failed",
                              details=details)
    assert shape not in str(wrapped)


def test_pat_doors_still_session_only():
    # Approval/send/enable/publish doors re-probed this batch
    # stay shut for a PAT; automation create/update are
    # shape-guarded in their handler (enabled/send refused).
    for path in (
            "/api/agent/approve/x",
            "/api/email/drafts/x/send",
            "/api/automations/x/run",
            "/api/run-triggers/x/fire",
            "/api/backups/run",
            "/api/extensions/x/enable",
            "/api/mcp-servers/x/enable",
            "/api/skills/creator/publish",
            "/api/distribution/pages/x/republish",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://control.msg91.com/api/v5/flow/",
            "curl https://api.klarna.com/payments/v1/sessions",
            "curl https://api.x.com/2/tweets",
            "rclone ls remote:",
            "restic snapshots",
            "borg list repo",
            "nmcli connection show",
            "networksetup -getairportpower en0",
            "ls ~/.aws/sso/cache",
            "keepassxc-cli ls db.kdbx",
            "consul kv list app/",
            "pulumi config",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
