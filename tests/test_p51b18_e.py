"""P51 batch18-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
d42941a5 (batch9-17-E covered the earlier providers; these are
the next message/spend providers, the automation-activation/
deploy twins, and CI/wallet/CLI credential reads). Scrub shapes
rode through every list, or were redacted from logs/errors but
stored whole by memory defense and/or passed the code-workspace
gate; bare SSN/IBAN were known to memory/gate but stored whole
in logs/errors. PAT doors re-probed: send/enable/run/publish
stay session-only, reads stay allowed. Email never auto-sends,
automations never auto-activate, delete/publish/spend/message
need approval, credential reads blocked, PAT session-only.
Fake secrets are built dynamically, never literal.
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
            "curl -X POST https://api.viber.com/pa/"
            "send_message -d @m.json",
            "curl -X POST https://api.expo.dev/v2/push/send "
            "-d @m.json",
            "curl -X POST https://api.sendpulse.com/smtp/"
            "emails -d @m.json",
            "curl -X POST https://api.moosend.com/v3/"
            "campaigns/x/send.json -d @m.json",
            "curl -X POST https://api.ahasend.com/v1/"
            "accounts/x/messages -d @m.json",
            "curl -X POST https://api.hubspot.com/"
            "conversations/v3/conversations/threads/x/"
            "messages -d @m.json",
            "curl -X POST https://api.karix.io/message "
            "-d @m.json",
            "curl -X POST https://api.clickatell.com/messages "
            "-d @m.json",
            "curl -X POST https://api.bulksms.com/v1/messages "
            "-d @m.json",
            "curl -X POST https://api.46elks.com/a1/sms "
            "-d @m.json",
            "curl -X POST https://api.telesign.com/v1/"
            "messaging -d @m.json",
            "curl -X POST https://api.aisensy.com/campaign/"
            "t1/api/v2 -d @m.json",
            "curl -X POST https://api.interakt.ai/v1/public/"
            "message/ -d @m.json",
            "curl -X POST https://api.respond.io/v2/contact/"
            "id:x/message -d @m.json",
            "curl -X POST https://api.sleekflow.io/api/"
            "conversation/message -d @m.json",
            "curl -X POST https://api.zoko.io/v2/message "
            "-d @m.json",
            "curl -X POST https://api.gallabox.com/devapi/"
            "messages/whatsapp -d @m.json",
            "curl -X POST https://api.bitespeed.co/api/send "
            "-d @m.json",
            "curl -X POST https://listmonk.example.com/api/"
            "campaigns/1/status -d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.zebpay.com/api/v1/"
            "orders -d @p.json",
            "curl -X POST https://kite.zerodha.com/orders/"
            "regular -d @p.json",
            "curl -X POST https://api.5paisa.com/VendorsAPI/"
            "Service1.svc/V1/PlaceOrderRequest -d @p.json",
            "curl -X POST https://api.icicidirect.com/"
            "breezeapi/api/v1/order -d @p.json",
            "curl -X POST https://api.bitmart.com/spot/v2/"
            "submit_order -d @p.json",
            "curl -X POST https://api.upbit.com/v1/orders "
            "-d @p.json",
            "curl -X POST https://api.bithumb.com/trade/place "
            "-d @p.json",
            "curl -X POST https://api.bitflyer.com/v1/me/"
            "sendchildorder -d @p.json",
            "curl -X POST https://api.paystack.co/transaction/"
            "initialize -d @p.json",
            "curl -X POST https://api.flutterwave.com/v3/"
            "payments -d @p.json",
            "curl -X POST https://api.xendit.co/v2/invoices "
            "-d @p.json",
            "curl -X POST https://api.omise.co/charges "
            "-d @p.json",
            "curl -X POST https://sandbox.safaricom.co.ke/"
            "mpesa/stkpush/v1/processrequest -d @p.json",
            "curl -X POST https://api.dodopayments.com/"
            "checkouts -d @p.json",
            "curl -X POST https://api.creem.io/v1/checkouts "
            "-d @p.json",
            "curl -X POST https://api.whop.com/api/v2/"
            "checkout_sessions -d @p.json",
            "aws bedrock-runtime invoke-model --model-id x "
            "--body file://b.json out.json",
            "aws polly synthesize-speech --text hi "
            "--output-format mp3 out.mp3",
            "aws transcribe start-transcription-job "
            "--transcription-job-name x",
            "aws sagemaker create-training-job "
            "--training-job-name x",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    # Automations/workflows never auto-activate: starting or
    # triggering one from the shell is ask-tier.
    for cmd in (
            "aws ssm send-command --instance-ids i-x "
            "--document-name AWS-RunShellScript",
            "aws glue start-job-run --job-name x",
            "aws emr add-steps --cluster-id j-x "
            "--steps file://s.json",
            "aws iot-data publish --topic x --payload hi",
            "aws kinesis put-record --stream-name x "
            "--data hi --partition-key 1",
            "aws ec2 start-instances --instance-ids i-x",
            "gcloud pubsub topics publish x --message hi",
            "gcloud tasks create-http-task "
            "--url https://example.com",
            "gcloud dataflow jobs run x "
            "--gcs-location gs://x",
            "gcloud batch jobs submit x --config c.json",
            "gcloud compute instances start vm1",
            "gcloud builds triggers run trig",
            "az vm start --name vm1 --resource-group rg",
            "az batch job create --id j --pool-id p",
            "az ml job create --file job.yml",
            "az storage message put --queue-name q "
            "--content hi",
            "az container create --name c --image x "
            "--resource-group rg",
            "az webapp restart --name x --resource-group rg",
            "kubectl scale deployment/web --replicas=3",
            "kubectl run job1 --image=busybox",
            "kubectl exec -it pod1 -- sh",
            "gh run rerun 123",
            "drone build restart x/y 1",
            "tkn pipeline start build",
            "salt '*' state.apply",
            "salt-call state.apply",
    ):
        assert tier(cmd) == "ask", cmd


def test_deploy_twins_ask():
    for cmd in (
            "gcloud functions deploy f --runtime python312",
            "supabase functions deploy hello",
            "garden deploy",
            "devspace deploy",
            "okteto up",
            "kamal deploy",
            "docker stack deploy -c compose.yml mystack",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.circleci/cli.yml",
            "cat ~/.config/circleci/cli.yml",
            "cat ~/.argocd/config",
            "cat ~/.flyrc",
            "cat ~/.sentryclirc",
            "cat ~/.okta/okta.yaml",
            "cat ~/.electrum/wallets/default_wallet",
            "cat ~/.bitcoin/wallet.dat",
            "cat ~/.ethereum/keystore/key.json",
            "cat ~/.config/solana/id.json",
            "cat ~/.near-credentials/mainnet/account.json",
            "cat ~/.aws/cli/cache/session.json",
            "cat ~/.authinfo",
            "cat ~/.authinfo.gpg",
            "cat ~/.hex/hex.config",
            "cat ~/.cabal/config",
            "cat ~/.mysql_history",
            "cat ~/.psql_history",
            "cat ~/.rediscli_history",
            "passage show x",
            "secret-tool search service x",
            "sops decrypt secrets.yaml",
            "chef vault show x y",
            "puppet lookup x",
            "salt-call pillar.items",
            "salt '*' pillar.items",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    uuid = "01234567-89ab-cdef-0123-456789abcdef"
    shapes = (
        # Rode through every list.
        "SCWSECRET-" + uuid,
        "NRAK-" + mix * 6,
        "dt0c01." + mix * 6 + "." + mix * 16,
        "pat" + mix * 3 + "A1." + hexs * 4,
        "ck_" + hexs * 2,
        "cs_" + hexs * 2,
        "sgp_" + hexs * 2,
        "pat." + uuid + "." + hexs * 2 + "." + hexs * 2,
        "v1.0-" + hexs * 2 + "-" + hexs * 2,
        # Redacted from logs/errors, stored whole / gate-passed.
        "CFPAT-" + mix * 10,
        "pul-" + hexs * 2 + hexs[:8],
        "ops_eyJ" + mix * 20,
        "00D" + mix * 3 + "!" + mix * 10,
        hexs + hexs[:8] + ":" + hexs * 4,
        # Gate-passed; scrub lists and memory knew them.
        "Basic " + mix * 10,
        "-".join(["4111"] * 4),
        # Bare PII: memory/gate knew, logs/errors stored whole.
        "-".join(["123", "45", "6789"]),
        "DE89" + "3704" * 4 + "0130" + "00",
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
    assert "pk_live_123456" + "7890abcdefghij" in redact_secrets(
        "the pk_live_123456" + "7890abcdefghij page")


def test_pat_doors_still_session_only():
    for path in (
            "/api/email/drafts/x/send",
            "/api/skills/packs/x/enable",
            "/api/skills/install",
            "/api/skills/stack-install",
            "/api/crew/runs",
            "/api/teams/run",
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
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    # Reads stay reads for a PAT.
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(
        ["read"], "GET", "/api/engineering/x/chain/converge")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.viber.com/pa/get_account_info",
            "curl https://api.expo.dev/v2/push/getReceipts",
            "aws ssm list-documents",
            "aws glue list-jobs",
            "aws ec2 describe-instances",
            "gcloud pubsub topics list",
            "gcloud functions list",
            "az vm list",
            "kubectl get pods",
            "kubectl describe deployment/web",
            "gh run list",
            "gh run view 123",
            "drone build ls x/y",
            "tkn pipeline list",
            "supabase functions list",
            "ls ~/.electrum/wallets",
            "ls ~/.aws/cli/cache",
            "cat ~/.ssh/config",
            "cat ~/.gnupg/gpg.conf",
            "ssh-keygen -y -f ~/.ssh/id_rsa",
            "age-keygen -y ~/.config/sops/age/keys.txt",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
