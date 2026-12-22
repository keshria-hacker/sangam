"""P51 batch21-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
b22693dd (batch9-20-E covered the earlier providers; these are
the next message/spend providers, the automation-activation/
deploy twins, and history/keystore/validator credential
reads). Scrub shapes rode through every list, or were stored
whole by memory defense / passed the code gate. PAT route
audit re-run (1332 routes against pat_allows, handlers read
for every tempting candidate): one new PAT door — POST
/engineering/{pid}/chain/bugs/{id}/verify records the
operator verdict that closes a bug as verified and publishes
its artifact, the runs/verify attestation twin; notify is a
designed PAT scope, trained-models/train is a 422 refusal,
security-review/scan scans pasted code, security runs create
pending only (approve session-only, PAT approval flags
refused in-handler), runs resume returns a payload only,
research jobs are create-only, hive drain and trigger-eval
process supplied data, bug/idea records and idea advance are
ordinary chain writes. Send/enable/run/publish doors stay
session-only and are pinned, reads stay allowed. Email never
auto-sends, automations never auto-activate, delete/publish/
spend/message need approval, credential reads blocked, PAT
session-only. Fake secrets are built dynamically, never literal.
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
            "curl -X POST https://api.nexmo.com/v1/messages "
            "-d @m.json",
            "curl -X POST https://voice.bandwidth.com/api/v2/"
            "accounts/a/messages -d @m.json",
            "curl -X POST https://api.dialpad.com/api/v2/call "
            "-d @m.json",
            "curl -X POST https://api.justcall.io/v1/calls "
            "-d @m.json",
            "curl -X POST https://api.sendcloud.net/apiv2/"
            "mail/send -d @m.json",
            "curl -X POST https://api.mailersend.com/v1/sms "
            "-d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://connect.squareupsandbox.com/"
            "v2/payments -d @p.json",
            "curl -X POST https://queue.fal.run/fal-ai/flux/"
            "schnell -d @p.json",
            "curl -X POST https://api.together.xyz/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.fireworks.ai/inference/"
            "v1/chat/completions -d @p.json",
            "curl -X POST https://api.mistral.ai/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.cohere.com/v2/chat "
            "-d @p.json",
            "curl -X POST https://api.cartesia.ai/tts/bytes "
            "-d @p.json",
            "curl -X POST https://api.gladia.io/v2/"
            "transcription -d @p.json",
            "curl -X POST https://api.runwayml.com/v1/"
            "image_to_video -d @p.json",
            "curl -X POST https://api.lumalabs.ai/dream-"
            "machine/v1/generations -d @p.json",
            "curl -X POST https://api.stability.ai/v2beta/"
            "stable-image/generate/core -F prompt=cat",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    # Automations/workflows never auto-activate: starting or
    # triggering one from the shell is ask-tier.
    for cmd in (
            "sv start worker",
            "sv restart worker",
            "monit start worker",
            "monit restart worker",
            "forever start app.js",
            "aws codepipeline start-pipeline-execution "
            "--name p",
            "aws codedeploy create-deployment "
            "--application-name a --deployment-group-name g",
            "aws mwaa trigger-dag --name env --dag-name d",
            "aws ssm start-automation-execution "
            "--document-name AWS-RestartEC2Instance",
            "aws datasync start-task-execution --task-arn arn:x",
            "gcloud composer environments run env "
            "--location us-central1 dags trigger -- d",
            "gcloud dataproc jobs submit pyspark job.py "
            "--cluster=c",
            "az automation runbook start --resource-group rg "
            "--automation-account-name a --runbook-name r",
            "az datafactory pipeline create-run "
            "--resource-group rg --factory-name f --name p",
            "databricks jobs run-now --job-id 123",
    ):
        assert tier(cmd) == "ask", cmd


def test_deploy_twins_ask():
    for cmd in (
            "amplify publish --yes",
            "fly launch --now",
            "render services create --name app "
            "--type web_service",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.config/scw/config.yaml",
            "cat ~/.oci/oci_api_key.pem",
            "cat ~/.tezos-client/secret_keys",
            "cat ~/.mongosh/mongosh_repl_history",
            "cat ~/.julia/logs/repl_history.jl",
            "cat ~/.erlang_history",
            "cat ~/.iex_history",
            "cat ~/.cardano/payment.skey",
            "cat ~/.cardano/stake.skey",
            "cat ~/.algorand/algod.token",
            "cat ~/.polkadot/keystore/key.json",
            "cat ~/.substrate/keystore/key.json",
            "cat ~/.osmosisd/config/priv_validator_key.json",
            "cat ~/.injective/config/priv_validator_key.json",
            "cat ~/.osmosisd/config/node_key.json",
            "oc get secret app -o yaml",
            "oc get secret app -o jsonpath='{.data.password}'",
            "helm secrets decrypt secrets.yaml",
            "helm secrets view secrets.yaml",
            "glab auth token",
            "aliyun kms GetSecretValue --SecretName app",
            "tccli secretsmanager GetSecretValue "
            "--SecretId app",
            "step crypto decrypt secret.txt",
            "openssl pkeyutl -decrypt -inkey key.pem "
            "-in secret.bin",
            "openssl rsautl -decrypt -inkey key.pem "
            "-in secret.bin",
            "openssl enc -d -aes-256-cbc -in secret.enc "
            "-out plain.txt",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    shapes = (
        # Rode through every list.
        "retool_ak_" + mix * 10,
        "st." + hexs * 2 + "." + mix * 8,
        "xapt-" + uuid,
        "api-" + uuid,
        "mob-" + uuid,
        "polar_oat_" + mix * 10,
        "vck_" + mix * 10,
        "AKCp" + mix * 10,
        "md-" + mix * 8,
        "api_org_" + mix * 10,
        "u+" + mix * 6,
        "pdus+" + mix * 8,
        "AAAA" + mix * 10 + "%3D",
        "ABIA" + "1234567890ABCDEF",
        "ACCA" + "1234567890ABCDEF",
        "AGPA" + "1234567890ABCDEF",
        "AIDA" + "1234567890ABCDEF",
        "ANVA" + "1234567890ABCDEF",
        "AROA" + "1234567890ABCDEF",
        "ASCA" + "1234567890ABCDEF",
        # Stored whole by memory defense / passed the gate.
        "pk_" + "1234567890" * 3,
        "mfa." + mix * 20,
        "xoxe-1-" + mix * 10,
        "private_" + mix * 10,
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
    assert "phc_" + mix * 12 in redact_secrets(
        "the phc_" + mix * 12 + " page")
    assert "api-docs" in redact_secrets("the api-docs page")
    assert "md-guide" in redact_secrets("the md-guide page")


def test_pat_doors_still_session_only():
    for path in (
            "/api/email/drafts/x/send",
            "/api/skills/packs/x/enable",
            "/api/skills/install",
            "/api/skills/stack-install",
            "/api/skills/x/run",
            "/api/skills/verify",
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
            "/api/engineering/x/chain/bugs/y/fix",
            "/api/engineering/x/chain/bugs/y/verify",
            "/api/runs/x/verify",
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
    # Reads and ordinary chain writes stay ordinary for a PAT;
    # notify is a designed PAT scope.
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(
        ["read"], "GET", "/api/engineering/x/chain/bugs")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(
        ["admin-lite"], "POST", "/api/engineering/x/chain/bugs")
    assert pat_allows(
        ["admin-lite"], "POST",
        "/api/engineering/x/chain/ideas/y/advance")
    assert pat_allows(["notify"], "POST", "/api/notify")
    assert pat_allows(["read"], "GET", "/api/skills/x/checks")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.nexmo.com/v2/applications",
            "curl https://voice.bandwidth.com/api/v2/accounts/"
            "a/applications",
            "curl https://api.dialpad.com/api/v2/users/me",
            "curl https://api.justcall.io/v1/users",
            "curl https://api.sendcloud.net/apiv2/userinfo/get",
            "curl https://api.mailersend.com/v1/me",
            "curl https://connect.squareup.com/v2/locations",
            "curl https://queue.fal.run/fal-ai/flux/requests/"
            "x/status",
            "curl https://api.together.xyz/v1/models",
            "curl https://api.fireworks.ai/inference/v1/models",
            "curl https://api.mistral.ai/v1/models",
            "curl https://api.cohere.com/v1/models",
            "curl https://api.cartesia.ai/voices",
            "curl https://api.gladia.io/v2/transcription/x",
            "curl https://api.runwayml.com/v1/organization",
            "curl https://api.lumalabs.ai/dream-machine/v1/"
            "generations/x",
            "curl https://api.stability.ai/v1/user/account",
            "sv status worker",
            "monit status",
            "forever list",
            "aws codepipeline list-pipelines",
            "aws codedeploy list-applications",
            "aws mwaa list-environments",
            "aws ssm list-documents",
            "aws datasync list-tasks",
            "gcloud composer environments list",
            "gcloud dataproc jobs list",
            "az automation runbook list --resource-group rg "
            "--automation-account-name a",
            "az datafactory pipeline list --resource-group rg "
            "--factory-name f",
            "databricks jobs list",
            "amplify status",
            "fly apps list",
            "render services list",
            "ls ~/.config/scw",
            "ls ~/.oci",
            "ls ~/.cardano",
            "cat ~/.tezos-client/public_keys",
            "cat ~/.cardano/payment.vkey",
            "cat ~/.algorand/algod.net",
            "oc get secrets",
            "oc describe secret app",
            "helm secrets list",
            "glab auth status",
            "aliyun kms ListSecrets",
            "step crypto keypair --help",
            "openssl version",
            "openssl x509 -in cert.pem -text -noout",
            "cat ~/.ssh/config",
            "ssh-add -l",
            "gpg --list-keys",
            "kubectl get secrets",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
