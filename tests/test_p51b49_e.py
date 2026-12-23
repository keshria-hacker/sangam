"""P51B49-E: Stripe meter-event/alert/tax/domain/feature/report/
location/outbound-transfer POSTs were allow (probed)."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
EPS=("billing/meter_events","billing/alerts","tax/transactions",
     "tax/registrations","customers/cus_1/tax_ids","apple_pay/domains",
     "payment_method_domains","entitlements/features",
     "identity/verification_reports","terminal/locations",
     "treasury/outbound_transfers")
def test_stripe_creates_ask():
    for ep in EPS:
        assert tier(f"curl -X POST https://api.stripe.com/v1/{ep} -d @x")=="ask",ep
        assert tier(f"curl -d @x https://api.stripe.com/v1/{ep}")=="ask",ep
def test_reads_stay_allowed():
    for cmd in ("curl https://api.stripe.com/v1/billing/meter_events",
                "curl https://api.stripe.com/v1/terminal/locations","git status"):
        assert tier(cmd)=="allow",cmd
