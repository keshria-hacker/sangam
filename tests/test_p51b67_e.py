"""P51B67-E: Keap/ActiveCampaign/Drip/HelpScout/Front/Missive
POSTs ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_crm_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.infusionsoft.com/crm/rest/v1/contacts",
              "https://acct.api-us1.com/api/3/contacts",
              "https://api.getdrip.com/v2/123/subscribers",
              "https://api.helpscout.net/v2/customers",
              "https://api.frontapp.com/contacts",
              "https://api.missiveapp.com/v1/drafts"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
