"""P51B56-E: GitLab/Notion publish POSTs ask (probed allow
before). Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://gitlab.com/api/v4/projects/1/issues",
              "https://gitlab.com/api/v4/projects/1/merge_requests",
              "https://api.notion.com/v1/pages",
              "https://api.notion.com/v1/databases",
              "https://api.notion.com/v1/blocks/abc/children"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
