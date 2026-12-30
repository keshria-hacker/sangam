"""P51 batch22-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
1731978d (batch9-21-E covered the earlier providers; these are
the next message providers, the big metered model APIs
themselves, the service-start/CI automation twins, and
history/WireGuard/token-file credential reads). Scrub shapes
rode through every list, or passed a redactor / the code gate.
PAT route audit re-run (tempting mutation routes against
pat_allows, handlers read for every candidate): no new PAT
door — background-turn tools, engineering subagent stage,
workflow/agent import guards are in-handler, notebook saved
transform and image generate are single calls, visual
benchmark/image compare process supplied data, trained-models/
train is a 422 refusal. Send/enable/run/publish doors stay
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
            "curl -X POST https://api.clicksend.com/v3/sms/send "
            "-d @m.json",
            "curl -X POST https://api.smsapi.com/sms.do -d @m.json",
            "curl -X POST https://api.bird.com/workspaces/w/"
            "channels/c/messages -d @m.json",
            "curl -X POST https://api.mailtrap.io/api/send/123 "
            "-d @m.json",
            "curl -X POST https://api.pushover.net/1/messages.json "
            "-d @m.json",
            "curl -X POST https://api.pushbullet.com/v2/pushes "
            "-d @m.json",
            "curl -X POST https://ntfy.sh/topic -d hello",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_metered_model_apis_ask():
    for cmd in (
            "curl -X POST https://api.openai.com/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.openai.com/v1/responses "
            "-d @p.json",
            "curl -X POST https://api.openai.com/v1/embeddings "
            "-d @p.json",
            "curl -X POST https://api.anthropic.com/v1/messages "
            "-d @p.json",
            "curl -X POST https://generativelanguage.googleapis."
            "com/v1beta/models/g:generateContent -d @p.json",
            "curl -X POST https://api.groq.com/openai/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.x.ai/v1/chat/completions "
            "-d @p.json",
            "curl -X POST https://api.deepseek.com/chat/"
            "completions -d @p.json",
            "curl -X POST https://openrouter.ai/api/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.perplexity.ai/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.cerebras.ai/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.sambanova.ai/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.deepinfra.com/v1/openai/"
            "chat/completions -d @p.json",
            "curl -X POST https://api.novita.ai/v3/openai/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.hyperbolic.xyz/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.ai21.com/studio/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.voyageai.com/v1/embeddings "
            "-d @p.json",
            "curl -X POST https://api.jina.ai/v1/embeddings "
            "-d @p.json",
            "curl -X POST https://api.ideogram.ai/generate "
            "-F prompt=cat",
            "curl -X POST https://cloud.leonardo.ai/api/rest/v1/"
            "generations -d @p.json",
            "curl -X POST https://api.bfl.ai/v1/flux-pro-1.1 "
            "-d @p.json",
            "curl -X POST https://api.play.ht/api/v2/tts -d @p.json",
            "curl -X POST https://api.deepl.com/v2/translate "
            "-d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    # Automations/workflows never auto-activate: starting or
    # triggering one from the shell is ask-tier.
    for cmd in (
            "brew services start redis",
            "brew services restart redis",
            "nssm start worker",
            "nssm restart worker",
            "sc start worker",
            "net start worker",
            "buildkite-agent pipeline upload",
            "buildkite-agent start",
            "az functionapp function invoke --name app "
            "--function-name fn",
            "windmill script run f/script",
            "jenkins-cli build myjob",
            "circleci pipeline trigger --branch main",
            "gitlab-runner run",
    ):
        assert tier(cmd) == "ask", cmd


def test_deploy_twins_ask():
    for cmd in (
            "heroku create myapp",
            "arc deploy",
            "mina deploy",
            "doctl apps update app --spec spec.yaml",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.gdb_history",
            "cat ~/.octave_hist",
            "cat ~/.gnuplot_history",
            "cat /etc/wireguard/wg0.conf",
            "cat ~/.consul-token",
            "cat ~/.nomad-token",
            "cat ~/.boundary-token",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    shapes = (
        # Rode through every list.
        "lsv2_pt_" + mix * 8,
        "lsv2_sk_" + mix * 8,
        "o." + mix * 8,
        "tk_" + mix * 8,
        "NRAL-" + mix * 10,
        "NRAA-" + mix * 10,
        "access-sandbox-" + uuid,
        "access-development-" + uuid,
        "access-production-" + uuid,
        "oa_prod_" + mix * 10,
        "oa_sand_" + mix * 10,
        "db-" + mix * 8,
        # Passed both redactors / the code gate.
        "KEY" + hexs * 3,
        "secret-token:mercury_" + mix * 10,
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
    assert "pk-lf-" + uuid in redact_secrets(
        "the pk-lf-" + uuid + " page")
    assert "pubkey-" + hexs * 2 in redact_secrets(
        "the pubkey-" + hexs * 2 + " page")
    assert "db-backup-guide" in redact_secrets(
        "the db-backup-guide page")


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
    # Reads and ordinary writes stay ordinary for a PAT;
    # notify is a designed PAT scope. Background-turn tools,
    # subagent stage and import guards are in-handler.
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(
        ["admin-lite"], "POST",
        "/api/chats/x/background-turns")
    assert pat_allows(
        ["admin-lite"], "POST",
        "/api/notebooks/x/saved-transforms/y/run")
    assert pat_allows(["notify"], "POST", "/api/notify")
    assert pat_allows(["read"], "GET", "/api/skills/x/checks")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.clicksend.com/v3/account",
            "curl https://api.smsapi.com/profile",
            "curl https://api.bird.com/workspaces/w",
            "curl https://mailtrap.io/api/accounts",
            "curl https://api.pushbullet.com/v2/users/me",
            "curl https://ntfy.sh/topic/json",
            "curl https://api.openai.com/v1/models",
            "curl https://api.anthropic.com/v1/models",
            "curl https://generativelanguage.googleapis.com/"
            "v1beta/models",
            "curl https://api.groq.com/openai/v1/models",
            "curl https://api.x.ai/v1/models",
            "curl https://api.deepseek.com/models",
            "curl https://openrouter.ai/api/v1/models",
            "curl https://api.cerebras.ai/v1/models",
            "curl https://api.deepl.com/v2/usage",
            "brew services list",
            "nssm status worker",
            "sc query worker",
            "az functionapp list",
            "windmill script list",
            "jenkins-cli list-jobs",
            "circleci config validate",
            "gitlab-runner list",
            "heroku apps",
            "doctl apps list",
            "ls /etc/wireguard",
            "cat ~/.wireguard/publickey",
            "cat ~/.lesshst",
            "cat ~/.ssh/config",
            "ssh-add -l",
            "gpg --list-keys",
            "kubectl get secrets",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
