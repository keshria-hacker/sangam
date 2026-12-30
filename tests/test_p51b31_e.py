"""P51B31-E: PayPal payment-execute and billing-agreement
create/execute POSTs were allow-tier beside b30 subscription/
refund (probed live). Ask now; reads stay allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_paypal_execute_agreement_ask():
    for cmd in (
            "curl -X POST https://api.paypal.com/v1/payments/"
            "payment/PAY-9/execute -d @x",
            "curl -d @x https://api-m.paypal.com/v1/payments/"
            "billing-agreements",
            "curl -X POST https://api.paypal.com/v1/payments/"
            "billing-agreements/9/agreement-execute -d @x",
            "curl -d @x https://api.paypal.com/v1/payments/"
            "billing-agreements/9/agreement-execute"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v1/payments/"
                "billing-agreements/9",
                "curl https://api.paypal.com/v1/payments/payment/9",
                "git status"):
        assert tier(cmd) == "allow", cmd
