"""P51B24-E security: Vonage/Nexmo messages/verify/calls
POSTs were allow-tier beside covered rest.nexmo.com/sms.
Ask now; reads stay allow; PAT doors session-only re-pin."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.account_security import pat_allows  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_vonage_message_verify_calls_ask():
    for cmd in (
            "curl -X POST https://api.vonage.com/v1/messages "
            "-d @m.json",
            "curl -d @m.json https://api.vonage.com/v1/messages",
            "curl -X POST https://api.vonage.com/v1/verify "
            "-d @p.json",
            "curl -X POST https://api.vonage.com/v1/calls "
            "-d @p.json",
            "curl -X POST https://api.nexmo.com/v1/calls "
            "-d @p.json",
            "curl -X POST https://api.nexmo.com/v1/messages "
            "-d @m.json"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.vonage.com/v1/messages",
            "curl https://api.vonage.com/v1/calls",
            "curl https://api.vonage.com/v1/verify/abc",
            "curl https://api.nexmo.com/v1/calls",
            "git status", "ls -la"):
        assert tier(cmd) == "allow", cmd


def test_pat_doors_session_only():
    for path in ("/api/email/drafts/x/send", "/api/workflows/x/run",
                 "/api/automations/x/run", "/api/agent/run"):
        assert not pat_allows(["admin-lite"], "POST", path), path
