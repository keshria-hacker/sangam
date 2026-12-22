"""P51B27-E: Stripe payment_links/checkout sessions, Razorpay
payment_links, Cashfree payout transfer and MSG91 email/send
POSTs were allow-tier beside covered twins. Ask now; reads
stay allow; PAT doors session-only re-pin."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.account_security import pat_allows  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_payment_link_payout_email_ask():
    for cmd in (
            "curl -X POST https://api.stripe.com/v1/"
            "payment_links -d x=1",
            "curl -d @x https://api.stripe.com/v1/checkout/"
            "sessions",
            "curl -X POST https://api.razorpay.com/v1/"
            "payment_links -d @x",
            "curl -X POST https://payout-api.cashfree.com/"
            "payout/v1/requestTransfer -d @x",
            "curl -X POST https://api.cashfree.com/payout/v1/"
            "requestTransfer -d @x",
            "curl -X POST https://api.msg91.com/api/v5/email/"
            "send -d @x"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.stripe.com/v1/payment_links",
            "curl https://api.razorpay.com/v1/payment_links",
            "curl https://api.msg91.com/api/v5/email/send",
            "git status", "ls -la"):
        assert tier(cmd) == "allow", cmd


def test_pat_doors_session_only():
    for path in ("/api/email/drafts/x/send", "/api/workflows/x/run",
                 "/api/automations/x/run", "/api/agent/run"):
        assert not pat_allows(["admin-lite"], "POST", path), path
