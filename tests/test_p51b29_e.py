"""P51B29-E: PayPal payouts/invoicing POSTs were allow-tier
beside b28 PayPal checkout orders (probed live). Ask now;
reads stay allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_paypal_payout_invoice_ask():
    for cmd in (
            "curl -X POST https://api.paypal.com/v1/payments/"
            "payouts -d @x",
            "curl -d @x https://api-m.paypal.com/v1/payments/"
            "payouts",
            "curl -X POST https://api.paypal.com/v2/invoicing/"
            "invoices -d @x",
            "curl -d @x https://api.paypal.com/v2/invoicing/"
            "invoices/9/send"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v1/payments/payouts",
                "curl https://api.paypal.com/v2/invoicing/invoices",
                "git status"):
        assert tier(cmd) == "allow", cmd
