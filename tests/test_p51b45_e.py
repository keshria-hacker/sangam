"""P51B45-E: Stripe customers/products/accounts/webhook/
setup_intents/billing_portal POSTs were allow (probed). Ask;
reads allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
def test_stripe_creates_ask():
    for ep in ("customers","products","prices","accounts",
               "webhook_endpoints","setup_intents",
               "billing_portal/sessions"):
        assert tier(f"curl -X POST https://api.stripe.com/v1/{ep} -d @x")=="ask",ep
        assert tier(f"curl -d @x https://api.stripe.com/v1/{ep}")=="ask",ep
def test_reads_stay_allowed():
    for cmd in ("curl https://api.stripe.com/v1/customers",
                "curl https://api.stripe.com/v1/products","git status"):
        assert tier(cmd)=="allow",cmd
