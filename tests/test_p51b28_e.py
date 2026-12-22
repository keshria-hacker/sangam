"""P51B28-E: Stripe/Razorpay invoices, Razorpay subscriptions,
Cashfree pg/links, MSG91 WhatsApp outbound and PayPal checkout
orders POSTs were allow-tier beside covered twins. Ask now;
reads stay allow; PAT doors session-only re-pin."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.account_security import pat_allows  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_invoice_subscription_link_whatsapp_paypal_ask():
    for cmd in (
            "curl -X POST https://api.stripe.com/v1/invoices"
            " -d x=1",
            "curl -d @x https://api.razorpay.com/v1/"
            "subscriptions",
            "curl -X POST https://api.razorpay.com/v1/invoices"
            " -d @x",
            "curl -X POST https://api.cashfree.com/pg/links"
            " -d @x",
            "curl -X POST https://sandbox.cashfree.com/pg/links"
            " -d @x",
            "curl -X POST https://api.msg91.com/api/v5/whatsapp/"
            "whatsapp-outbound-message -d @x",
            "curl -X POST https://api.paypal.com/v2/checkout/"
            "orders -d @x",
            "curl -d @x https://api-m.paypal.com/v2/checkout/"
            "orders/9/capture"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.stripe.com/v1/invoices",
            "curl https://api.razorpay.com/v1/subscriptions",
            "curl https://api.cashfree.com/pg/links",
            "curl https://api.paypal.com/v2/checkout/orders",
            "git status", "ls -la"):
        assert tier(cmd) == "allow", cmd


def test_pat_doors_session_only():
    for path in ("/api/email/drafts/x/send", "/api/workflows/x/run",
                 "/api/automations/x/run", "/api/agent/run"):
        assert not pat_allows(["admin-lite"], "POST", path), path
