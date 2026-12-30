"""P51B32-E: PayPal authorization capture/void/reauthorize and
sale-refund POSTs were allow-tier beside b31 execute (probed
live). Ask now; reads stay allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_paypal_authorization_sale_ask():
    for cmd in (
            "curl -X POST https://api.paypal.com/v2/payments/"
            "authorizations/9/capture -d @x",
            "curl -d @x https://api-m.paypal.com/v2/payments/"
            "authorizations/9/void",
            "curl -X POST https://api.paypal.com/v2/payments/"
            "authorizations/9/reauthorize -d @x",
            "curl -d @x https://api.paypal.com/v1/payments/"
            "authorization/9/capture",
            "curl -X POST https://api.paypal.com/v1/payments/"
            "sale/9/refund -d @x"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v2/payments/"
                "authorizations/9",
                "curl https://api.paypal.com/v1/payments/sale/9",
                "git status"):
        assert tier(cmd) == "allow", cmd
