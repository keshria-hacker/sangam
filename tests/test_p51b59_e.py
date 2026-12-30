"""P51B59-E: Salesforce/Zoho/Freshdesk/Intercom/HelpScout/
Basecamp/Teamwork/Crisp/Drift/Freshsales POSTs ask (probed
allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://your.my.salesforce.com/services/data/v60.0/sobjects/Account",
              "https://www.zohoapis.com/crm/v6/Leads",
              "https://your.freshdesk.com/api/v2/tickets",
              "https://api.intercom.io/conversations",
              "https://your.helpscout.net/v2/conversations",
              "https://3.basecampapi.com/1/projects.json",
              "https://your.teamwork.com/tasks.json",
              "https://api.crisp.chat/v1/website/1/conversation",
              "https://api.drift.com/conversations",
              "https://your.freshsales.io/api/leads"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
