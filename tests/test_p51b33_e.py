"""P51B33-E: PayPal dispute accept-claim/make-offer and vault
payment/setup-token create POSTs were allow-tier beside b32
capture (probed live). Ask now; reads stay allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier = lambda c: classify_shell_command(c).tier  # noqa: E731


def test_paypal_dispute_vault_ask():
    for cmd in (
            "curl -X POST https://api.paypal.com/v1/customer/"
            "disputes/9/accept-claim -d @x",
            "curl -d @x https://api-m.paypal.com/v1/customer/"
            "disputes/9/make-offer",
            "curl -X POST https://api.paypal.com/v2/vault/"
            "payment-tokens -d @x",
            "curl -d @x https://api.paypal.com/v2/vault/"
            "setup-tokens"):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v1/customer/"
                "disputes/9",
                "curl https://api.paypal.com/v2/vault/"
                "payment-tokens/9",
                "git status"):
        assert tier(cmd) == "allow", cmd
