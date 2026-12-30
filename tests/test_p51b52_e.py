"""P51B52-E: Stripe confirmation/payment-record/attempt/
credit-summary/portal-session POSTs ask (probed allow before).
Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_stripe_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for ep in ("v1/confirmation_tokens","v1/payment_records",
               "v1/payment_attempts",
               "v1/billing/credit_balance_summary",
               "v1/billing/portal/sessions"):
        assert c(f"curl https://api.stripe.com/{ep} -d x=1").tier=="ask",ep
        assert c(f"curl -d x=1 https://api.stripe.com/{ep}").tier=="ask",ep
        assert c(f"curl https://api.stripe.com/{ep}").tier=="allow",ep
