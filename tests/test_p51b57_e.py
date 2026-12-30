"""P51B57-E: Linear/Jira/Trello/Asana/ClickUp/Airtable
create POSTs ask (probed allow before). Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.linear.app/graphql",
              "https://your.atlassian.net/rest/api/3/issue",
              "https://api.trello.com/1/cards",
              "https://app.asana.com/api/1.0/tasks",
              "https://api.clickup.com/api/v2/list/1/task",
              "https://api.airtable.com/v0/base/table"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
