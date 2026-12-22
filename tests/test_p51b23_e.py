"""P51 batch23-E (final): backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
2c51fa79 (batch9-22-E covered the earlier providers; these are
the last message providers, the cloud model doors, Rev.ai/Murf
speech spend, Kestra automation activation, and the remaining
REPL/DB history + Atuin credential reads). Scrub shapes rode
through every list (Cal cal_live_ passed only the code gate).
PAT doors re-pinned session-only, reads stay allowed. Email
never auto-sends, automations never auto-activate,
delete/publish/spend/message need approval, credential reads
blocked, PAT session-only. Fake secrets built dynamically.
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


def test_message_last_providers_ask():
    for cmd in (
            "curl -X POST https://textbelt.com/text -d @m.json",
            "curl -X POST https://api.messagebird.com/messages "
            "-d @m.json",
            "curl -X POST https://api.sms77.io/api/sms -d @m.json",
            "curl -X POST https://gateway.seven.io/api/sms "
            "-d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_cloud_model_doors_ask():
    for cmd in (
            "curl -X POST https://myres.openai.azure.com/openai/"
            "deployments/gpt/chat/completions -d @p.json",
            "curl -X POST https://myres.openai.azure.com/openai/"
            "v1/responses -d @p.json",
            "curl -X POST https://bedrock-runtime.us-east-1."
            "amazonaws.com/model/anthropic.claude/invoke "
            "-d @p.json",
            "curl -X POST https://bedrock-runtime.eu-west-1."
            "amazonaws.com/model/x/converse -d @p.json",
            "curl -X POST https://us-central1-aiplatform."
            "googleapis.com/v1/projects/p/locations/us/"
            "publishers/google/models/g:generateContent "
            "-d @p.json",
            "curl -X POST https://aiplatform.googleapis.com/v1/"
            "projects/p/locations/us/publishers/google/models/"
            "m:predict -d @p.json",
            "curl -X POST https://api.rev.ai/speechtotext/v1/"
            "jobs -d @p.json",
            "curl -X POST https://api.murf.ai/v1/speech/generate "
            "-d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_kestra_ask():
    assert tier("kestra execution create ns flow") == "ask"


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.mongosh_history",
            "cat ~/.duckdb_history",
            "cat ~/.clickhouse-client-history",
            "cat ~/.pry_history",
            "cat ~/.scala_history",
            "cat ~/.php_history",
            "cat ~/.lua_history",
            "cat ~/.groovy/groovysh.history",
            "cat ~/.config/atuin/key",
            "cat ~/.local/share/atuin/key",
            "cat ~/.local/share/atuin/history.db",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    shapes = (
        uuid + ":fx",                    # DeepL
        "ddp_" + mix * 10,               # Deno
        "pat" + mix * 4 + "." + hexs * 4,  # Airtable
        "PMAK-" + hexs * 3 + "-" + hexs * 4,  # Postman
        "cal_live_" + mix * 10,          # Cal
        "dub_" + mix * 10,               # Dub
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words, plain uuids and dates survive.
    assert uuid in redact_secrets(f"the {uuid} page")
    assert "dub-step" in redact_secrets("the dub-step page")
    assert "pattern-matching" in redact_secrets(
        "the pattern-matching page")
    assert "2026-12-20" in redact_secrets("on 2026-12-20 ok")


def test_pat_doors_still_session_only():
    for path in (
            "/api/email/drafts/x/send",
            "/api/skills/packs/x/enable",
            "/api/skills/install",
            "/api/workflows/x/run",
            "/api/automations/x/run",
            "/api/agent/run",
            "/api/crew/runs",
            "/api/redteam/run",
            "/api/night/run-due",
            "/api/agents/x/delegate",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["notify"], "POST", "/api/notify")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://textbelt.com/status/123",
            "curl https://api.messagebird.com/balance",
            "curl https://api.sms77.io/api/balance",
            "curl https://myres.openai.azure.com/openai/models",
            "curl https://bedrock.us-east-1.amazonaws.com/"
            "foundation-models",
            "curl https://aiplatform.googleapis.com/v1/projects/"
            "p/locations/us/models",
            "curl https://api.rev.ai/speechtotext/v1/jobs/123",
            "curl https://api.murf.ai/v1/speech/voices",
            "kestra execution list ns",
            "kestra flow list ns",
            "ls ~/.local/share/atuin",
            "cat ~/.lesshst",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
