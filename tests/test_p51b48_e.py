"""P51B48-E: Stripe shipping/tax/credit/entitlement/secret/
climate/forwarding/sigma/reporting/test-clock POSTs were allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
EPS=("shipping_rates","tax/calculations","billing/credit_grants",
     "entitlements/active_entitlements","apps/secrets","climate/orders",
     "forwarding/requests","sigma/scheduled_query_runs",
     "reporting/report_runs","test_helpers/test_clocks")
def test_stripe_creates_ask():
    for ep in EPS:
        assert tier(f"curl -X POST https://api.stripe.com/v1/{ep} -d @x")=="ask",ep
        assert tier(f"curl -d @x https://api.stripe.com/v1/{ep}")=="ask",ep
def test_reads_stay_allowed():
    for cmd in ("curl https://api.stripe.com/v1/shipping_rates",
                "curl https://api.stripe.com/v1/apps/secrets","git status"):
        assert tier(cmd)=="allow",cmd
