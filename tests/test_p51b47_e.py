"""P51B47-E: Stripe disputes/payment_methods/radar/meters/
financial/identity/treasury/issuing/terminal POSTs were allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
EPS=("disputes","payment_methods","radar/value_lists","billing/meters",
     "financial_connections/sessions","identity/verification_sessions",
     "treasury/financial_accounts","issuing/cards","terminal/readers")
def test_stripe_creates_ask():
    for ep in EPS:
        assert tier(f"curl -X POST https://api.stripe.com/v1/{ep} -d @x")=="ask",ep
        assert tier(f"curl -d @x https://api.stripe.com/v1/{ep}")=="ask",ep
def test_reads_stay_allowed():
    for cmd in ("curl https://api.stripe.com/v1/disputes",
                "curl https://api.stripe.com/v1/payment_methods","git status"):
        assert tier(cmd)=="allow",cmd
