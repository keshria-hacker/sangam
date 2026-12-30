"""P51B53-E: Stripe credit-balance/invoice-item/template/
credit-note/session/key/attempt/capability/person/file-link/
balance-settings POSTs ask (probed allow before). Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_stripe_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for ep in ("v1/billing/credit_balance_transactions",
               "v1/invoiceitems","v1/invoice_rendering_templates",
               "v1/credit_notes","v1/customer_sessions",
               "v1/ephemeral_keys","v1/setup_attempts",
               "v1/accounts/acct_1/capabilities",
               "v1/accounts/acct_1/persons","v1/file_links",
               "v1/balance_settings"):
        assert c(f"curl https://api.stripe.com/{ep} -d x=1").tier=="ask",ep
        assert c(f"curl -d x=1 https://api.stripe.com/{ep}").tier=="ask",ep
        assert c(f"curl https://api.stripe.com/{ep}").tier=="allow",ep
