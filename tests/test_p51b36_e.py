"""P51B36-E: PayPal catalog-product create / OpenID token POSTs
were allow-tier beside b35 webhook (probed live). Ask; reads allow."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
from backend.run_guardrails import classify_shell_command  # noqa: E402

tier=lambda c: classify_shell_command(c).tier  # noqa: E731
def test_paypal_catalog_token_ask():
    for cmd in ("curl -X POST https://api.paypal.com/v1/catalogs/products -d @x",
                "curl -d @x https://api-m.paypal.com/v1/catalogs/products",
                "curl -X POST https://api.paypal.com/v1/identity/openidconnect/tokenservice -d @x",
                "curl -d @x https://api.paypal.com/v1/identity/openidconnect/tokenservice"):
        assert tier(cmd)=="ask",cmd
def test_reads_stay_allowed():
    for cmd in ("curl https://api.paypal.com/v1/catalogs/products/9",
                "curl https://api.paypal.com/v1/identity/openidconnect/userinfo",
                "git status"):
        assert tier(cmd)=="allow",cmd
