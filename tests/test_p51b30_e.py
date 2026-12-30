"""P51B30-E: PayPal billing subscription/plan and capture
refund POSTs were allow-tier beside b29 payout/invoice
(probed live). Ask now; reads stay allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_paypal_subscription_plan_refund_ask():
    for cmd in (
            "curl -X POST https://api.paypal.com/v1/billing/"
            "subscriptions -d @x",
            "curl -d @x https://api-m.paypal.com/v1/billing/plans",
            "curl -X POST https://api.paypal.com/v2/payments/"
            "captures/9/refund -d @x",
            "curl -d @x https://api.paypal.com/v2/payments/"
            "captures/9/refund"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v1/billing/"
                "subscriptions",
                "curl https://api.paypal.com/v1/billing/plans",
                "git status"):
        assert tier(cmd) == "allow", cmd
