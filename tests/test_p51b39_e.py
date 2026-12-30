"""P51B39-E: PayPal payments/payment and agreement-tokens POSTs
were allow-tier (probed). Ask; reads allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
def test_paypal_payment_agreement_ask():
    for cmd in ("curl -X POST https://api.paypal.com/v1/payments/payment -d @x",
                "curl -d @x https://api-m.paypal.com/v1/billing-agreements/agreement-tokens",
                "curl -X POST https://api.paypal.com/v1/billing-agreements/agreement-tokens -d @x"):
        assert tier(cmd)=="ask",cmd
def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v1/payments/payment/9",
                "curl https://api.paypal.com/v1/billing-agreements/I-9",
                "git status"):
        assert tier(cmd)=="allow",cmd
