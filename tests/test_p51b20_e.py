"""P51 batch20-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
96863e7a (batch9-19-E covered the earlier providers; these are
the next message/spend providers, the automation-activation/
deploy twins, and history/wallet/validator credential reads).
Scrub shapes rode through every list, or were stored whole by
memory defense / passed the code gate. PAT route audit re-run
(1360 /api routes against pat_allows, handlers read for every
tempting candidate): one new PAT door — POST /skills/verify
recomputes lockfile hashes for every locked skill, the GET
/skills/lock scan under a mutation spelling; notebook
deep-research is create-only, workflow/trigger webhooks are
token/HMAC public routes (not PAT), voice/ask is read-only
tools, code-agent/lsp is bounded contained scans, pane act
records only, eval-blind/score-offline score supplied outputs
with no model, memory sweep is owner-chat, dry-run by default
and defense-scanned. Send/enable/run/publish doors stay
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
            "curl -X POST https://api.elasticemail.com/v2/"
            "email/send -d @m.json",
            "curl -X POST https://api.textmagic.com/api/v2/"
            "messages -d @m.json",
            "curl -X POST https://api.smsglobal.com/v2/sms "
            "-d @m.json",
            "curl -X POST https://platform.ringcentral.com/"
            "restapi/v1.0/account/~/extension/~/sms "
            "-d @m.json",
            "curl -X POST https://webexapis.com/v1/messages "
            "-d @m.json",
            "curl -X POST https://graph.microsoft.com/v1.0/"
            "teams/t/channels/c/messages -d @m.json",
            "curl -X POST https://example.com/_matrix/client/"
            "v3/rooms/r/send/m.room.message/txn -d @m.json",
            "curl -X POST https://chat.example.com/api/v4/"
            "posts -d @m.json",
            "curl -X POST https://example.zendesk.com/api/v2/"
            "tickets/x/comments -d @m.json",
            "curl -X POST https://api.aircall.io/v1/calls "
            "-d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.tradier.com/v1/"
            "accounts/x/orders -d @p.json",
            "curl -X POST https://api.replicate.com/v1/"
            "predictions -d @p.json",
            "curl -X POST https://api.elevenlabs.io/v1/"
            "text-to-speech/voice -d @p.json",
            "curl -X POST https://api.deepgram.com/v1/listen "
            "-d @a.json",
            "curl -X POST https://api.assemblyai.com/v2/"
            "transcript -d @p.json",
            "oci compute instance launch --compartment-id x "
            "--shape VM.Standard.E4.Flex",
            "scw instance server create type=DEV1-S "
            "image=ubuntu_jammy",
            "upcloud server create --hostname web "
            "--zone de-fra1 --plan 1xCPU-1GB",
            "neonctl projects create --name app",
            "turso db create app",
            "supabase projects create app --org-id x",
            "pscale database create app",
            "atlas clusters create app --tier M10",
            "aiven service create app --service-type pg "
            "--plan hobbyist",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    # Automations/workflows never auto-activate: starting or
    # triggering one from the shell is ask-tier.
    for cmd in (
            "launchctl kickstart -k gui/501/com.example.job",
            "supervisorctl start worker",
            "supervisorctl restart worker",
            "pm2 start app.js",
            "pm2 restart all",
            "docker start web",
            "podman start web",
            "docker restart web",
            "fly -t ci trigger-job -j pipeline/job",
            "aws athena start-query-execution "
            "--query-string 'select 1'",
            "bq query --use_legacy_sql=false 'select 1'",
            "az logic workflow run --resource-group rg "
            "--name flow",
    ):
        assert tier(cmd) == "ask", cmd


def test_deploy_twins_ask():
    for cmd in (
            "cf push app",
            "oc start-build app",
            "swa deploy ./dist --env production",
            "dokku ps:rebuild app",
            "caprover deploy",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.config/aiven/aiven-credentials.json",
            "cat ~/.config/borg/keys/repo",
            "cat ~/.Rhistory",
            "cat ~/.local/share/nvim/shada/main.shada",
            "cat ~/.config/powershell/PSReadLine/"
            "ConsoleHost_history.txt",
            "cat ~/.aptos/config.yaml",
            "cat ~/.gaia/config/priv_validator_key.json",
            "cat ~/.tendermint/config/"
            "priv_validator_key.json",
            "cat ~/.config/Atomic/atomic.conf.json",
            "cat ~/.sparrow/wallets/wallet.mv.db",
            "cat ~/.wasabi/client/Wallets/Wallet.json",
            "aws kms decrypt --ciphertext-blob fileb://x",
            "gcloud kms decrypt --key k --keyring r "
            "--location global --ciphertext-file x "
            "--plaintext-file -",
            "az keyvault secret download --vault-name v "
            "--name s --file -",
            "oci vault secret get-secret-bundle "
            "--secret-id x",
            "ibmcloud secrets-manager secret-get --id x",
            "scw secret version access secret-id=x "
            "revision=1",
            "gcloud config config-helper",
            "databricks auth token",
            "rage -d secrets.age",
            "keybase decrypt -i secret.asc",
            "helm get values app",
            "vercel env pull .env",
            "heroku config",
            "heroku config:get API_KEY",
            "netlify env:get API_KEY",
            "railway variables",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    shapes = (
        # Rode through every list.
        "A21AA" + mix * 12,
        "APP_USR-" + mix * 10 + "-12345678",
        "mercury_sandbox_" + hexs * 2,
        "glc_eyJ" + mix * 12,
        "fm1_" + mix * 12,
        "fm2_" + mix * 12,
        "xsmtpsib-" + hexs * 4 + "-" + mix * 8,
        "amzn1.oa2-cs.v1." + hexs * 4,
        "amzn.mws.123e4567-e89b-12d3-a456-426614174000",
        "Atza|" + mix * 20,
        "Atzr|" + mix * 20,
        "xaat-123e4567-e89b-12d3-a456-426614174000",
        "tpuf_" + mix * 12,
        "pnu_" + mix * 12,
        "FLWSECK-" + hexs * 2,
        "FLWSECK_TEST-" + hexs * 2,
        "sk_" + hexs * 2,
        # Stored whole by memory defense / passed the gate.
        "cal_live_" + hexs * 2,
        "rpa_" + mix * 12,
        "wandb_v1_" + mix * 12,
        "tr_prod_" + mix * 12,
        "tr_dev_" + mix * 12,
        "sk.eyJ" + mix * 12 + "." + mix * 8,
        mix * 4 + ".atlasv1." + mix * 8,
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
    assert pat_allows(["read"], "GET", "/api/skills/x/checks")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.elasticemail.com/v2/account",
            "curl https://api.textmagic.com/api/v2/user",
            "curl https://webexapis.com/v1/people/me",
            "curl https://api.replicate.com/v1/models",
            "curl https://api.elevenlabs.io/v1/voices",
            "curl https://api.deepgram.com/v1/projects",
            "curl https://api.tradier.com/v1/user/profile",
            "aws athena list-query-executions",
            "bq ls",
            "az logic workflow list",
            "launchctl list",
            "supervisorctl status",
            "pm2 list",
            "docker ps -a",
            "podman ps",
            "fly -t ci jobs -p pipeline",
            "cf apps",
            "oc get builds",
            "dokku ps:report app",
            "oci compute instance list --compartment-id x",
            "scw instance server list",
            "upcloud server list",
            "neonctl projects list",
            "turso db list",
            "supabase projects list",
            "pscale database list",
            "atlas clusters list",
            "aiven service list",
            "ls ~/.config/aiven",
            "ls ~/.aptos",
            "ls ~/.gaia/config",
            "aws kms list-keys",
            "gcloud kms keys list --keyring r "
            "--location global",
            "vercel env ls",
            "railway status",
            "fly secrets list",
            "supabase secrets list",
            "cat ~/.ssh/config",
            "cat ~/.gnupg/gpg.conf",
            "ssh-add -l",
            "gpg --list-keys",
            "kubectl get secrets",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
