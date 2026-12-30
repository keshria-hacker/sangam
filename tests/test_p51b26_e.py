"""P51B26-E security: PayPal payouts / Brevo transactional SMS /
Kaleyra alerts POSTs were allow-tier beside covered twins.
Ask now; reads stay allow; email/automation gates re-pin."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.account_security import pat_allows  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_payout_sms_alerts_ask():
    for cmd in (
            "curl -X POST https://api-m.paypal.com/v1/payments/"
            "payouts -d @p.json",
            "curl -d @p.json https://api-m.paypal.com/v1/"
            "payments/payouts",
            "curl -X POST https://api.brevo.com/v3/"
            "transactionalSMS/sms -d @m.json",
            "curl -X POST https://api-alerts.kaleyra.com/v4/ "
            "-d @m.json"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api-m.paypal.com/v1/payments/payouts",
            "curl https://api.brevo.com/v3/transactionalSMS/sms",
            "git status", "ls -la"):
        assert tier(cmd) == "allow", cmd


def test_pat_doors_session_only():
    for path in ("/api/email/drafts/x/send", "/api/workflows/x/run",
                 "/api/automations/x/run", "/api/agent/run"):
        assert not pat_allows(["admin-lite"], "POST", path), path
