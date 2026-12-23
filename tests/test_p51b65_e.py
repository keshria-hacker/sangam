"""P51B65-E: Intercom/Mailchimp/ConvertKit/Klaviyo/Brevo POSTs
ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_audience_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.intercom.io/contacts",
              "https://us1.api.mailchimp.com/3.0/lists/x/members",
              "https://api.convertkit.com/v3/forms/x/subscribe",
              "https://a.klaviyo.com/api/profiles",
              "https://api.brevo.com/v3/contacts"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
