"""P51B44-E: PayPal payments/authorizations and dispute
require-evidence POSTs were allow-tier (probed). Ask; reads allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
def test_paypal_authorizations_evidence_ask():
    for cmd in ("curl -X POST https://api.paypal.com/v2/payments/authorizations/123 -d @x",
                "curl -d @x https://api-m.paypal.com/v1/customer/disputes/123/require-evidence"):
        assert tier(cmd)=="ask",cmd
def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v2/payments/authorizations/123",
                "curl https://api.paypal.com/v1/customer/disputes/123",
                "git status"):
        assert tier(cmd)=="allow",cmd
