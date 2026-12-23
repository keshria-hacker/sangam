"""P51B50-E: Stripe source/review/value-item/config/settings/
treasury-reversal/inbound/outbound-payment POSTs were allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
EPS=("sources","reviews","radar/value_list_items",
     "payment_method_configurations","tax/settings",
     "terminal/configurations","treasury/credit_reversals",
     "treasury/debit_reversals","treasury/inbound_transfers",
     "treasury/outbound_payments")
def test_stripe_creates_ask():
    for ep in EPS:
        assert tier(f"curl -X POST https://api.stripe.com/v1/{ep} -d @x")=="ask",ep
        assert tier(f"curl -d @x https://api.stripe.com/v1/{ep}")=="ask",ep
def test_reads_stay_allowed():
    for cmd in ("curl https://api.stripe.com/v1/sources",
                "curl https://api.stripe.com/v1/tax/settings","git status"):
        assert tier(cmd)=="allow",cmd
