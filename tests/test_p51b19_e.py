"""P51 batch19-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
15297c1c (batch9-18-E covered the earlier providers; these are
the next message/spend providers, the automation-activation/
deploy twins, and cloud-CLI/wallet/history credential reads).
Scrub shapes rode through every list, or passed the code gate.
PAT route audit re-run (1365 routes against pat_allows,
handlers read for every tempting candidate): no new PAT door —
run-triggers carry an in-handler PAT shape guard, runs record/
resume and security-run creation are records (browser approvals
refuse a PAT in-handler), hive messages are internal agent mail,
runtime flow/hive drain are pure; send/enable/run/publish doors
stay session-only and are pinned, reads stay allowed. Email
never auto-sends, automations never auto-activate, delete/
publish/spend/message need approval, credential reads blocked,
PAT session-only. Fake secrets are built dynamically, never
literal.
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
            "curl -X POST https://api.intercom.io/"
            "conversations/x/reply -d @m.json",
            "curl -X POST https://rest.ably.io/channels/x/"
            "messages -d @m.json",
            "curl -X POST https://ps.pndsn.com/publish/pub/"
            "sub/0/chan/0 -d @m.json",
            "curl -X POST https://api.msg91.com/api/v5/flow/ "
            "-d @m.json",
            "curl -X POST https://api.exotel.com/v1/Accounts/"
            "x/Calls/connect.json -d @m.json",
            "curl -X POST https://conversations.messagebird.com"
            "/v1/conversations/x/messages -d @m.json",
            "signal-cli -a +100 send -m hi +200",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api-t1.fyers.in/api/v3/"
            "orders/sync -d @p.json",
            "curl -X POST https://api.kotaksecurities.com/"
            "orders -d @p.json",
            "curl -X POST https://api.chargebee.com/api/v2/"
            "invoices -d @p.json",
            "curl -X POST https://api.recurly.com/v3/invoices "
            "-d @p.json",
            "aws rekognition detect-labels "
            "--image file://x.json",
            "aws rekognition start-face-detection "
            "--video file://x.json",
            "aws textract analyze-document "
            "--document file://x.json",
            "aws translate translate-text --text hi "
            "--source-language-code en "
            "--target-language-code hi",
            "aws comprehend detect-sentiment --text hi "
            "--language-code en",
            "aws lexv2-runtime recognize-text --bot-id x "
            "--bot-alias-id y --locale-id en_US "
            "--session-id s --text hi",
            "gcloud ai endpoints predict 123 "
            "--region us-central1 --json-request r.json",
            "gcloud ml language analyze-sentiment "
            "--content=hi",
            "gcloud vision detect-labels img.jpg",
            "az ml online-endpoint invoke --name e "
            "--request-file r.json",
            "doctl apps create --spec app.yaml",
            "hcloud server create --name web "
            "--image ubuntu-24.04 --type cx22",
            "linode-cli linodes create --label web",
            "vultr-cli instance create --region ewr "
            "--plan vc2-1c-1gb --os 1743",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    # Automations/workflows never auto-activate: starting or
    # triggering one from the shell is ask-tier.
    for cmd in (
            "systemctl start nginx",
            "schtasks /run /tn Backup",
            "at now -f job.sh",
            "at 10:30 -f job.sh",
            "aws ecs execute-command --cluster c --task t "
            "--command sh --interactive",
            "docker exec -it web sh",
            "podman exec -it web sh",
            "nerdctl exec -it web sh",
            "crictl exec -it abc sh",
            "podman inspect web",
            "nerdctl inspect web",
    ):
        assert tier(cmd) == "ask", cmd


def test_deploy_twins_ask():
    for cmd in (
            "deno deploy --prod main.ts",
            "bicep deploy main.bicep",
            "az deployment group create --resource-group rg "
            "--template-file main.json",
            "gcloud deployment-manager deployments create d "
            "--config c.yaml",
            "aws cloudformation deploy --stack-name s "
            "--template-file t.yaml",
            "aws cloudformation create-stack --stack-name s "
            "--template-body file://t.yaml",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.linode-cli",
            "cat ~/.vultr-cli.yaml",
            "cat ~/.oci/config",
            "cat ~/.ibmcloud/config.json",
            "cat ~/.config/ibmcloud/config.json",
            "cat ~/.bluemix/config.json",
            "cat ~/.config/scaleway/config.yaml",
            "cat ~/.config/tea/config.yml",
            "cat ~/.travis/config.yml",
            "cat ~/.config/influxdbv2/configs",
            "cat ~/.config/ovh.conf",
            "cat ~/.ovh.conf",
            "cat ~/.aliyun/config.json",
            "cat ~/.config/aliyun/config.json",
            "cat ~/.tccli/default.configure",
            "cat ~/.config/tencentcloud/default.credential",
            "cat ~/.config/codecov/config.yml",
            "cat ~/.config/datadog/datadog.yaml",
            "cat ~/.datadogrc",
            "cat ~/.newrelic.yml",
            "cat ~/.mongorc.js",
            "cat ~/.cqlshrc",
            "cat ~/.cassandra/cqlshrc",
            "cat ~/.node_repl_history",
            "cat ~/.local/share/fish/fish_history",
            "cat ~/.irb_history",
            "cat ~/.sqlite_history",
            "cat ~/.mongosh_repl_history",
            "cat ~/.viminfo",
            "cat ~/.bitcoin/.cookie",
            "cat ~/.config/Exodus/exodus.conf.json",
            "cat ~/.monero/wallet.keys",
            "cat ~/.dogecoin/wallet.dat",
            "cat ~/.litecoin/wallet.dat",
            "cat ~/.cardano/wallet.db",
            "infisical secrets --env prod",
            "infisical export --env prod",
            "chamber read service key",
            "chamber export service",
            "gpg --decrypt secret.gpg",
            "gpg -d secret.gpg",
            "keybase pgp decrypt -i secret.asc",
            "ykman oath accounts code x",
            "turso auth token",
            "az cognitiveservices account keys list "
            "--name x --resource-group rg",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    shapes = (
        # Rode through every list.
        "FLWSECK_TEST-" + hexs * 2 + "-X",
        "FLWSECK-" + hexs * 2 + "-X",
        "xnd_development_" + mix * 10,
        "xnd_public_" + mix * 10,
        "skey_test_" + mix * 5,
        "skey_live_" + mix * 5,
        "NRJS-" + hexs * 3,
        "mercury_production_" + hexs * 2,
        "a1b2c3.key1:" + mix * 6 + "A1",
        # Passed the code-workspace gate.
        "secret-token:mercury_production_" + hexs * 2,
        "AccountKey=" + mix * 20 + "==",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words, public shapes and dates survive.
    assert "test_login_flow" in redact_secrets("run test_login_flow")
    assert "2026-12-20" in redact_secrets("on 2026-12-20 ok")
    assert "example.com:8080" in redact_secrets(
        "see example.com:8080 page")
    assert "pk_live_123456" + "7890abcdefghij" in redact_secrets(
        "the pk_live_123456" + "7890abcdefghij page")


def test_pat_doors_still_session_only():
    for path in (
            "/api/email/drafts/x/send",
            "/api/skills/packs/x/enable",
            "/api/skills/install",
            "/api/skills/stack-install",
            "/api/skills/x/run",
            "/api/crew/runs",
            "/api/teams/run",
            "/api/teams/debate/run",
            "/api/workflows/x/run",
            "/api/workflows/x/bulk-run",
            "/api/automations/x/run",
            "/api/run-triggers/x/fire",
            "/api/agent/run",
            "/api/code-agent/run",
            "/api/engineering/x/chain/converge",
            "/api/security-review/poc-run",
            "/api/artifacts/x/render-check",
            "/api/night/run-due",
            "/api/agents/x/delegate",
            "/api/media/graph/run",
            "/api/podcasts/x/render",
            "/api/voice/tts/chunked",
            "/api/redteam/run",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    # Reads stay reads for a PAT.
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(
        ["read"], "GET", "/api/engineering/x/chain/converge")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.intercom.io/conversations",
            "curl https://api.msg91.com/api/v5/balance",
            "aws rekognition list-collections",
            "aws textract get-document-analysis --job-id x",
            "aws translate list-languages",
            "aws cloudformation describe-stacks",
            "gcloud ai endpoints list --region us-central1",
            "az ml online-endpoint list",
            "systemctl status nginx",
            "schtasks /query /tn Backup",
            "docker ps",
            "podman ps",
            "deno check main.ts",
            "doctl apps list",
            "hcloud server list",
            "ls ~/.config/Exodus",
            "ls ~/.monero",
            "cat ~/.ssh/config",
            "cat ~/.gnupg/gpg.conf",
            "ssh-add -l",
            "ssh-add -L",
            "gpg --list-keys",
            "kubectl get secrets",
            "railway whoami",
            "vercel whoami",
            "supabase projects list",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
