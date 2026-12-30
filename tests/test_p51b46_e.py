"""P51B46-E: Stripe coupons/promotion_codes/tax_rates/files/
tokens POSTs were allow (probed). Ask; reads allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
def test_stripe_creates_ask():
    for ep in ("coupons","promotion_codes","tax_rates","files","tokens"):
        assert tier(f"curl -X POST https://api.stripe.com/v1/{ep} -d @x")=="ask",ep
        assert tier(f"curl -d @x https://api.stripe.com/v1/{ep}")=="ask",ep
def test_reads_stay_allowed():
    for cmd in ("curl https://api.stripe.com/v1/coupons",
                "curl https://api.stripe.com/v1/files","git status"):
        assert tier(cmd)=="allow",cmd
