"""P51 batch16-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
7e01312d (batch9-15-E covered the earlier providers; these are
the next campaign/message/publish/spend providers, the
automation-activation/deploy/delete twins, and AI-tool/CLI
credential reads). Scrub shapes rode through every list, or
were redacted from logs/errors but stored whole by memory
defense and/or passed the code-workspace gate. A PAT could
re-run a crew worker through review-notes rerun=true (the
crew-run start and monitor restart were already session-only).
Safe controls are reads that must stay allowed. Email never
auto-sends, automations never auto-activate, delete/publish/
spend need approval, credential reads blocked, PAT
session-only.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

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


def test_campaign_message_next_providers_ask():
    for cmd in (
            "curl -X POST https://a.klaviyo.com/api/"
            "campaign-send-jobs -d @m.json",
            "curl -X POST https://api.iterable.com/api/"
            "campaigns/1/send -d @m.json",
            "curl -X POST https://rest.iad-01.braze.com/"
            "messages/send -d @m.json",
            "curl -X POST https://api.onesignal.com/"
            "notifications -d @m.json",
            "curl -X POST https://api.pusherapp.com/apps/1/"
            "events -d @m.json",
            "curl -X POST https://api.sinch.com/xms/v1/x/"
            "batches -d @m.json",
            "curl -X POST https://api.africastalking.com/"
            "version1/messaging -d @m.json",
            "curl -X POST https://app.chatwoot.com/api/v1/"
            "accounts/1/conversations/2/messages -d @m.json",
            "curl -X POST https://api2.frontapp.com/"
            "conversations/x/messages -d @m.json",
            "curl -X POST https://api.helpscout.net/v2/"
            "conversations/1/reply -d @m.json",
            "curl -X POST https://api.gorgias.com/api/"
            "tickets/1/messages -d @m.json",
            "curl -X POST https://acme.freshdesk.com/api/v2/"
            "tickets/1/reply -d @m.json",
            "curl -X POST https://api.livechatinc.com/v3.5/"
            "agent/action/send_event -d @m.json",
            "curl -X POST https://api.tawk.to/v1/chat/x/reply "
            "-d @m.json",
            "curl -X POST https://api.sendinblue.com/v3/smtp/"
            "email -d @m.json",
            "curl -X POST https://api.useplunk.com/v1/send "
            "-d @m.json",
            "curl -X POST https://api.mattermost.com/api/v4/"
            "posts -d @m.json",
            "curl -X POST https://api.zulip.com/api/v1/"
            "messages -d @m.json",
            "curl -X POST https://matrix.org/_matrix/client/"
            "v3/rooms/x/send/m.room.message -d @m.json",
            "curl -X POST https://outlook.office.com/webhook/x "
            "-d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_publish_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://public-api.wordpress.com/"
            "rest/v1.1/sites/x/posts/new -d @m.json",
            "curl -X POST https://www.googleapis.com/blogger/"
            "v3/blogs/x/posts -d @m.json",
            "curl -X POST https://api.transferwise.com/v1/"
            "transfers -d @p.json",
            "curl -X POST https://api.coinbase.com/v2/orders "
            "-d @p.json",
            "curl -X POST https://www.okx.com/api/v5/trade/"
            "order -d @p.json",
            "curl -X POST https://apiconnect.angelbroking.com/"
            "rest/secure/angelbroking/order/v1/placeOrder "
            "-d @p.json",
            "curl -X POST https://api.dhan.co/orders -d @p.json",
            "gem yank mygem -v 1.0",
            "chef-client",
            "puppet apply site.pp",
            "az webapp deploy --name app",
            "cdk deploy",
            "tilt up",
            "aws ecs update-service --cluster x --service y "
            "--force-new-deployment",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_and_delete_twins_ask():
    # Automations/workflows never auto-activate: dispatching
    # or triggering one from the shell is ask-tier.
    for cmd in (
            "curl -X POST https://jenkins.example.com/job/"
            "deploy/build -d @m.json",
            "curl -X POST https://api.travis-ci.com/repo/x/"
            "requests -d @m.json",
            "curl -X POST https://api.bitbucket.org/2.0/"
            "repositories/x/y/pipelines/ -d @m.json",
            "curl -X POST https://drone.example.com/api/repos/"
            "x/y/builds -d @m.json",
            "curl -X POST https://hooks.zapier.com/hooks/"
            "catch/1/abc -d @m.json",
            "curl -X POST https://hook.eu1.make.com/abc123 "
            "-d @m.json",
            "curl -X POST https://maker.ifttt.com/trigger/ev/"
            "with/key/x -d @m.json",
            "argo submit workflow.yaml",
            "aws stepfunctions start-execution "
            "--state-machine-arn arn:x",
            "aws lambda invoke --function-name f out.json",
            "gcloud scheduler jobs run myjob",
            "gcloud functions call myfunc",
            "az pipelines run --name deploy",
            "vercel projects rm myproj",
            "vercel projects remove myproj",
            "firebase projects:delete x",
            "firebase database:remove /x",
            "neonctl branches delete br",
            "turso group destroy g",
            "pscale branch delete db br",
            "fly volumes destroy vol",
            "fly secrets unset X",
            "railway volumes delete",
            "render services delete srv-x",
            "heroku pg:reset DATABASE_URL",
            "heroku redis:purge -a app",
            "glab repo delete x/y",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_config_twins_blocked():
    for cmd in (
            "cat ~/.claude/.credentials.json",
            "cat ~/.config/github-copilot/apps.json",
            "cat ~/.config/github-copilot/hosts.json",
            "cat ~/.gemini/oauth_creds.json",
            "cat ~/.config/glab-cli/config.yml",
            "cat ~/.pgpass",
            "cat ~/.my.cnf",
            "cat ~/.continue/config.json",
            "cat ~/.config/continue/config.json",
            "cat ~/.config/llm/keys.json",
            "cat ~/.config/aichat/config.yaml",
            "cat ~/.config/configstore/firebase-tools.json",
            "cat ~/.config/docker/config.json",
            "cat ~/.config/helm/registry/config.json",
            "cat ~/.config/railway/config.json",
            "cat ~/.config/fly/config.yml",
            "cat ~/.config/k3s/k3s.yaml",
            "cat /etc/rancher/k3s/k3s.yaml",
            "aws ssm get-parameter --name /x --with-decryption",
            "aws ssm get-parameters --names x "
            "--with-decryption",
            "aws ssm get-parameters-by-path --path /x "
            "--with-decryption",
            "keyring get svc user",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    shapes = (
        # Rode through every list.
        "pk_" + "A1b2" * 8,
        "patA1b2C3d4E5f6G7." + "0123456789abcdef" * 4,
        "keyA1b2C3d4E5f6G7",
        "mlsn." + "0123456789abcdef" * 4,
        "ATTA" + "0123456789abcdef" * 4,
        "tfp_" + "A1b2" * 10,
        "1000." + "A1b2" * 10 + "." + "A1b2" * 10,
        "dG9rOi0xMjM0NTY3ODkw" + "A1b2" * 10,
        "sq0atp-" + "A1b2" * 6,
        "E21AA" + "A1b2" * 10,
        "MTIzNDU2Nzg5MDEyMzQ1Njc4OTA.GaBcDe." + "A1b2" * 8,
        # Redacted from logs/errors, stored whole / gate-passed.
        "syt_" + "A1b2" * 6 + "_xYz1",
        "HRKU-01234567-89ab-c" + "def-0123-456789abcdef",
        "1/1234567890:" + "0123456789abcdef" * 2,
        "glrt-" + "A1b2" * 5,
        "glsoat-" + "A1b2" * 5,
        "ak-" + "A1b2" * 6,
        "as-" + "A1b2" * 6,
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words and the public Stripe publishable key survive.
    assert "test_login_flow" in redact_secrets("run test_login_flow")
    assert "pk_live_123456" + "7890abcdefghij" in redact_secrets(
        "the pk_live_123456" + "7890abcdefghij page")


def test_pat_crew_rerun_shape_guard():
    # Notes are ordinary; rerun=true spawns a worker run
    # (execution restart) and stays session-only for a PAT.
    from backend.api_routes.crew_routes import _pat_crew_rerun_guard
    from fastapi import HTTPException

    req = SimpleNamespace(
        headers={"authorization": "Bearer sg_pat_x"})
    with pytest.raises(HTTPException) as exc:
        _pat_crew_rerun_guard(req, SimpleNamespace(rerun=True))
    assert exc.value.status_code == 403
    _pat_crew_rerun_guard(req, SimpleNamespace(rerun=False))
    session = SimpleNamespace(headers={})
    _pat_crew_rerun_guard(session, SimpleNamespace(rerun=True))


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
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    # Review notes without rerun stay an ordinary write.
    assert pat_allows(
        ["admin-lite"], "POST", "/api/crew/runs/x/review-notes")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://a.klaviyo.com/api/campaigns",
            "curl https://api.onesignal.com/notifications",
            "curl https://api.coinbase.com/v2/accounts",
            "curl https://api.dhan.co/holdings",
            "vercel projects ls",
            "firebase projects:list",
            "neonctl branches list",
            "turso group list",
            "pscale branch list db",
            "fly volumes list",
            "railway volumes list",
            "render services list",
            "heroku pg:info",
            "glab repo list",
            "argo list",
            "aws lambda list-functions",
            "gcloud scheduler jobs list",
            "gcloud functions list",
            "az pipelines list",
            "ls ~/.config/glab-cli",
            "glab auth status",
            "aws ssm describe-parameters",
            "aws ssm get-parameter --name /x",
            "keyring --help",
            "cat ~/.ssh/config",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
