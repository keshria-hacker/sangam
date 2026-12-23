"""P51B51-E: Stripe meter-event/association/payment-page POSTs
ask (probed allow before). Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_stripe_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for ep in ("v1/billing/meter_event_adjustments",
               "v1/billing/meter_event_session",
               "v1/tax/associations","v1/payment_pages"):
        assert c(f"curl https://api.stripe.com/{ep} -d x=1").tier=="ask",ep
        assert c(f"curl -d x=1 https://api.stripe.com/{ep}").tier=="ask",ep
        assert c(f"curl https://api.stripe.com/{ep}").tier=="allow",ep
