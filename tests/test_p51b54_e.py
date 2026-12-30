"""P51B54-E: Stripe account-update/OAuth-token POSTs ask
(probed allow before). Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_stripe_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for ep in ("v1/account","oauth/token"):
        assert c(f"curl https://api.stripe.com/{ep} -d x=1").tier=="ask",ep
        assert c(f"curl -d x=1 https://api.stripe.com/{ep}").tier=="ask",ep
        assert c(f"curl https://api.stripe.com/{ep}").tier=="allow",ep
