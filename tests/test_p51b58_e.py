"""P51B58-E: Monday/Todoist/HubSpot/Zendesk/Pipedrive/
Smartsheet/Wrike create POSTs ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.monday.com/v2",
              "https://api.todoist.com/rest/v2/tasks",
              "https://api.hubapi.com/crm/v3/objects/contacts",
              "https://your.zendesk.com/api/v2/tickets",
              "https://api.pipedrive.com/v1/deals",
              "https://api.smartsheet.com/2.0/sheets/1/rows",
              "https://www.wrike.com/api/v4/tasks"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
