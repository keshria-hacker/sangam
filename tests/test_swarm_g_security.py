"""SWARM-G security/safety depth (base 7e9753a6).

Probes first: every ask/block case below was allow-tier at
base. Message APIs never auto-send, metered spend and
automation activation need approval, credential reads are
blocked, secret scrub agrees across all four lists, and PAT
doors (email send, approval/budget/notification authority)
stay session-only while reads/ordinary writes stay ordinary.
Fake secrets are built dynamically.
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


def test_message_twins_ask():
    for cmd in (
            "curl -X POST https://api.magicbell.com/notifications"
            " -d @m.json",
            "curl -X POST https://api.doubletick.io/whatsapp/"
            "message/template -d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_twins_ask():
    for cmd in (
            "curl -X POST https://api.moonshot.ai/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://open.bigmodel.cn/api/paas/v4/"
            "chat/completions -d @p.json",
            "curl -X POST https://api.minimax.io/v1/text/"
            "chatcompletion_v2 -d @p.json",
            "curl -X POST https://dashscope.aliyuncs.com/"
            "compatible-mode/v1/chat/completions -d @p.json",
            "curl -X POST https://api.siliconflow.com/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.studio.nebius.com/v1/"
            "chat/completions -d @p.json",
            "curl -X POST https://model-abc.api.baseten.co/"
            "production/predict -d @p.json",
            "curl -X POST https://fal.run/fal-ai/flux/dev"
            " -d @p.json",
            "curl -X POST https://api.pika.art/generate"
            " -d @p.json",
            "curl -X POST https://api.sunoapi.org/api/v1/"
            "generate -d @p.json",
            "curl -X POST https://asr.api.speechmatics.com/v2/"
            "jobs -d @p.json",
            "curl -X POST https://api.stepfun.com/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://qianfan.baidubce.com/v2/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.lambdalabs.com/v1/chat/"
            "completions -d @p.json",
            "curl -X POST https://api.sarvam.ai/text-to-speech"
            " -d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_twins_ask():
    for cmd in (
            "curl -X POST https://api.trigger.dev/api/v1/tasks/"
            "my-task/trigger -d @p.json",
            "curl -X POST https://inn.gs/e/abc123 -d @p.json",
            "curl -X POST https://api.activepieces.com/api/v1/"
            "webhooks/abc -d @p.json",
            "mage run my_pipeline",
            "luigi --module tasks MyTask",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_twins_blocked():
    for cmd in (
            "cat ~/.sbt_history",
            "cat ~/.ghci_history",
            "cat ~/.ocaml_history",
            "cat ~/.utop_history",
            "cat ~/.guile_history",
            "cat ~/.sbcl_history",
            "cat ~/.clj_history",
            "cat ~/.amm_history",
            "cat ~/.kotlin_history",
            "cat ~/.dbshell",
            "cat ~/.mongo_history",
            "cat ~/.ipython/profile_default/history.sqlite",
            "cat ~/.bitwarden/data.json",
            "cat ~/.local/share/Bitwarden/data.json",
            "cat ~/.local/share/jupyter/runtime/kernel-abc.json",
            "cat ~/.jupyter/jupyter_server_config.py",
            "cat ~/.config/sgpt/.sgptrc",
            "cat ~/.llm/keys.json",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    hexs = "0123456789abcdef"
    mix = "A1b2"
    shapes = (
        "signkey-prod-" + hexs * 4,          # Inngest
        hexs * 2 + "." + mix * 4,            # Zhipu id.secret
        "eyJ" + mix * 8 + "." + mix * 8 + "." + mix * 8,  # JWT
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words and dates survive.
    assert "signkey rotation" in redact_secrets("signkey rotation ok")
    assert "2026-12-20" in redact_secrets("on 2026-12-20 ok")


def test_pat_doors_still_session_only():
    for method, path in (
            ("POST", "/api/email/drafts/x/send"),
            ("PUT", "/api/permissions/tools/shell"),
            ("PUT", "/api/budgets"),
            ("PUT", "/api/notifications/gotify"),
            ("POST", "/api/notifications/gotify/test"),
            ("PUT", "/api/notifications/channels/telegram"),
            ("PUT", "/api/connectors/x/permissions"),
            ("PUT", "/api/mcp-servers/x"),
            ("POST", "/api/run-budgets/x/reset"),
            ("PUT", "/api/night/settings"),
            ("POST", "/api/workflows/x/run"),
            ("POST", "/api/automations/x/run"),
            ("POST", "/api/agent/run"),
    ):
        assert not pat_allows(["admin-lite"], method, path), path
    assert pat_allows(["read"], "GET", "/api/permissions/tools")
    assert pat_allows(["read"], "GET", "/api/budgets")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["notify"], "POST", "/api/notify")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.magicbell.com/notifications",
            "curl https://api.moonshot.ai/v1/models",
            "curl https://api.siliconflow.com/v1/models",
            "curl https://api.stepfun.com/v1/models",
            "curl https://api.lambdalabs.com/v1/models",
            "curl https://api.sarvam.ai/models",
            "mage list",
            "luigi --help",
            "ls ~/.local/share/jupyter/runtime",
            "ls ~/.bitwarden",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
