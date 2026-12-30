"""P51 batch17-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
3504a646 (batch9-16-E covered the earlier providers; these are
the next message/spend providers, the automation-activation/
deploy/delete twins, and vault/CLI/build-tool credential
reads). Scrub shapes rode through every list, or were redacted
from logs/errors but stored whole by memory defense and/or
passed the code-workspace gate. An admin-lite PAT could
re-execute every recorded engineering-chain test command
through chain/converge (the chain run/fix starts were already
session-only). Safe controls are reads that must stay allowed.
Email never auto-sends, automations never auto-activate,
delete/publish/spend need approval, credential reads blocked,
PAT session-only.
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
from backend.contracts import redact_error_message  # noqa: E402
from backend.memory.defense import scan_text  # noqa: E402
from backend.response_events import redact_secrets  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402


def tier(cmd: str) -> str:
    return classify_shell_command(cmd).tier


def test_message_next_providers_ask():
    for cmd in (
            "curl -X POST https://app.loops.so/api/v1/"
            "transactional -d @m.json",
            "curl -X POST https://api.push.apple.com/3/device/"
            "abc -d @m.json",
            "curl -X POST https://chat.example.com/api/v1/"
            "chat.postMessage -d @m.json",
            "curl -X POST https://api.textlocal.in/send "
            "-d @m.json",
            "curl -X POST https://www.fast2sms.com/dev/bulkV2 "
            "-d @m.json",
            "curl -X POST https://api.tidio.co/v1/reply "
            "-d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.crypto.com/exchange/v1/"
            "private/create-order -d @p.json",
            "curl -X POST https://api.airwallex.com/api/v1/pa/"
            "payment_intents/create -d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    # Automations/workflows never auto-activate: starting or
    # triggering one from the shell is ask-tier.
    for cmd in (
            "aws codebuild start-build --project-name x",
            "aws batch submit-job --job-name x --job-queue q "
            "--job-definition d",
            "aws ecs run-task --cluster x --task-definition t",
            "aws sns publish --topic-arn arn:x --message hi",
            "aws sqs send-message --queue-url q "
            "--message-body hi",
            "aws events put-events --entries file://e.json",
            "gcloud builds submit .",
            "gcloud run jobs execute myjob",
            "gcloud workflows run wf",
            "az containerapp job start --name j",
            "kubectl create job x --image=busybox",
            "curl -X POST https://woodpecker.example.com/api/"
            "repos/1/pipelines -d @m.json",
            "curl -X POST https://gitea.example.com/api/v1/"
            "repos/x/y/actions/workflows/ci.yml/dispatches "
            "-d @m.json",
            "curl -X POST https://teamcity.example.com/app/"
            "rest/buildQueue -d @m.json",
            "curl -X POST https://awx.example.com/api/v2/"
            "job_templates/1/launch/ -d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_deploy_and_delete_twins_ask():
    for cmd in (
            "docker compose up -d",
            "podman compose up -d",
            "docker-compose up -d",
            "wrangler d1 delete mydb",
            "wrangler r2 bucket delete mybucket",
            "eksctl delete cluster --name x",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.gnupg/secring.gpg",
            "cat ~/.config/bitwarden/data.json",
            "cat ~/.config/Bitwarden/data.json",
            "cat ~/.config/1Password/1password.sqlite",
            "cat ~/.config/vault/token",
            "cat ~/.config/linode-cli",
            "cat ~/.config/hcloud/cli.toml",
            "cat ~/.config/vultr-cli.yaml",
            "cat ~/.wrangler/config/default.toml",
            "cat ~/.config/.wrangler/config/default.toml",
            "cat ~/.netlify/config.json",
            "cat ~/.config/supabase/access-token",
            "cat ~/.config/turso/config.json",
            "cat ~/.render/cli.yaml",
            "cat ~/.config/render/cli.yaml",
            "cat ~/.config/hub",
            "cat ~/.config/pip/pip.conf",
            "cat ~/.pip/pip.conf",
            "cat ~/.m2/settings.xml",
            "cat ~/.gradle/gradle.properties",
            "cat ~/.nuget/NuGet/NuGet.Config",
            "cat ~/.ansible/vault-password.txt",
            "cat ~/.config/ansible/vault_pass.txt",
            "cat ~/.boto",
            "cat ~/.boto.cfg",
            "cat ~/.s3cfg",
            "cat ~/.config/gsutil/config",
            "cat ~/.aws/config",
            "cat ~/.aider.conf.yml",
            "cat ~/.config/aider/api-keys.env",
            "cat ~/.cache/huggingface/token",
            "cat ~/.config/huggingface/token",
            "cat ~/.config/rclone/rclone.conf.bak",
            "cat credentials.json.bak",
            "cat id_rsa.bak",
            "aws-vault exec profile -- env",
            "aws-vault export profile",
            "rbw get x",
            "kwallet-query -r x kdewallet",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    shapes = (
        # Rode through every list.
        "eyJrIjoi" + "A1b2" * 12,
        "cio" + "A1b2" * 8,
        "oy2" + "a1b2" * 10 + "c1d",
        "AAAA" + "A1b2" * 8 + "%3D" + "A1b2" * 4,
        "AQV8" + "A1b2" * 20,
        "api-" + "0123456789abcdef" * 2 + "01234567",
        "api-" + "0123456789abcdef" * 2,
        "bkua_" + "0123456789abcdef" * 2 + "01234567",
        "CCIPAT_" + "A1b2" * 10,
        "squ_" + "0123456789abcdef" * 2 + "01234567",
        "sqa_" + "0123456789abcdef" * 2 + "01234567",
        "00" + "A1b2-_" * 6 + "A1b2",
        "pk_prod_" + "A1b2" * 8,
        "os_v2_org_" + "A1b2" * 8,
        "PT" + "0123456789abcdef" * 2,
        "AAAA" + "A1b2" * 4 + ":APA91b" + "A1b2" * 12,
        "key_" + "0123456789abcdef" * 8,
        "standard_" + "0123456789abcdef" * 4,
        "sk" + "A1b2" * 30,
        "IST.eyJ" + "A1b2" * 10,
        "waka_01234567-89ab-cdef-0123-456789abcdef",
        "2/1234567890:" + "0123456789abcdef" * 2,
        "0/1234567890:" + "0123456789abcdef" * 2,
        "a1b2c3.d4e5f6:" + "A1b2" * 6,
        "01234567-89ab-cdef-0123-456789abcdef:"
        + "0123456789abcdef" * 2,
        "default:production." + "0123456789abcdef" * 2,
        "sk_" + "A1b2" * 8,
        # Redacted from logs/errors, stored whole / gate-passed.
        "st." + "0123456789abcdef" * 2
        + ".0123456789abcdef." + "0123456789abcdef" * 2,
        "secret-token-test-" + "A1b2" * 8,
        "S=s1:U=abc:E=123abc:C=456def:P=1:A=en-devtoken:V=2:H="
        + "0123456789abcdef" * 2,
        # DSN userinfo token (gate-passed; scrub lists knew it).
        "https://" + "0123456789abcdef" * 2
        + "@o123.ingest.sentry.io/456",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words and public shapes survive.
    assert "test_login_flow" in redact_secrets("run test_login_flow")
    assert "pk_live_123456" + "7890abcdefghij" in redact_secrets(
        "the pk_live_123456" + "7890abcdefghij page")
    assert "phc_" + "A1b2" * 8 in redact_secrets(
        "the phc_" + "A1b2" * 8 + " page")


def test_pat_converge_door_session_only():
    # Converge re-executes recorded test commands (subprocess);
    # the chain run/fix starts were already session-only.
    assert not pat_allows(
        ["admin-lite"], "POST", "/api/engineering/x/chain/converge")
    assert not pat_allows(
        ["admin-lite"], "POST",
        "/api/engineering/x/chain/tasks/y/run")
    # Reading the convergence report stays a read.
    assert pat_allows(
        ["read"], "GET", "/api/engineering/x/chain/converge")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_pat_doors_still_session_only():
    for path in (
            "/api/email/drafts/x/send",
            "/api/skills/packs/x/enable",
            "/api/skills/install",
            "/api/crew/runs",
            "/api/crew/runs/x/monitor/y/restart",
            "/api/teams/run",
            "/api/workflows/x/run",
            "/api/automations/x/run",
            "/api/run-triggers/x/fire",
            "/api/agent/run",
            "/api/code-agent/run",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    assert pat_allows(["read"], "GET", "/api/memory/audit")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://app.loops.so/api/v1/contacts",
            "curl https://api.textlocal.in/balance",
            "aws codebuild list-projects",
            "aws sns list-topics",
            "aws sqs list-queues",
            "gcloud builds list",
            "gcloud run jobs list",
            "wrangler d1 list",
            "wrangler r2 bucket list",
            "eksctl get cluster",
            "docker compose ps",
            "aws-vault list",
            "rbw list",
            "ls ~/.config/bitwarden",
            "ls ~/.cache/huggingface",
            "cat ~/.config/pip/pip.conf.example",
            "cat ~/.ssh/authorized_keys",
            "cat ~/.azure/azureProfile.json",
            "cat ~/.gitconfig",
            "ssh-add -L",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
